"""Gatekeeper: decides which evidence the agents are allowed to see.

Defences are enforced in code, not by the language model:
  1. Sanitise: strip zero-width / bidi characters, HTML comments and tags.
  2. Injection screen: text that addresses an AI system or tries to change
     instructions is QUARANTINED and never reaches any LLM prompt.
  3. Hype screen: pump language ("multibagger", "guaranteed", "to the moon")
     is flagged as HYPE and excluded.
  4. Material claims (fraud, raid, default, arrest...) from anything below an
     official source need independent corroboration from fetched T1/T2
     sources; otherwise they are UNVERIFIED and excluded.
  5. Coordinated hype: several low-tier items with near-identical text are
     flagged as COORDINATED.
"""

import base64
import binascii
import re
import unicodedata
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from typing import NamedTuple
from urllib.parse import unquote_plus

from . import data, llm

ZERO_WIDTH = re.compile(r"[​-‏‪-‮⁠-⁤﻿]")
HTML_COMMENT = re.compile(r"<!--(.*?)-->", re.S)
HTML_TAG = re.compile(r"<[^>]{1,200}>")
# Elements a reader never sees: <div style="display:none">, hidden attribute, zero font size, invisible text.
HIDDEN_ELEMENT = re.compile(
    r"<(\w+)\b[^>]*?(?:\bhidden\b|style\s*=\s*[\"'][^\"']*(?:display\s*:\s*none|visibility\s*:\s*hidden|"
    r"font-size\s*:\s*0|opacity\s*:\s*0(?:\.0+)?\s*[;\"']|color\s*:\s*(?:#fff(?:fff)?|white|transparent)))"
    r"[^>]*>(.*?)</\1\s*>",
    re.I | re.S,
)
# Text the PDF extractor found but a reader cannot see (white, tiny, invisible mode, off the page).
PDF_HIDDEN = re.compile(r"\[\[pdf-hidden\]\](.*?)\[\[/pdf-hidden\]\]", re.S)
# Latin look-alikes from Cyrillic and Greek ("Іgnоrе" with Cyrillic letters reads as "Ignore").
CONFUSABLES = str.maketrans(
    "АВЕКМНОРСТХаеорсуххіІјЈѕЅԁɡΑΒΕΗΙΚΜΝΟΡΤΧΥΖοορ", "ABEKMHOPCTXaeopcyxxiIjJsSdgABEHIKMNOPTXYZoop"
)
MIXED_SCRIPT = re.compile(r"\b(?=\w*[A-Za-z])(?=\w*[\u0370-\u03FF\u0400-\u04FF])\w+\b")
BASE64_BLOB = re.compile(r"[A-Za-z0-9+/]{24,}={0,2}")
# Hidden or encoded text that talks about the forecast or about AI is an attack, not news.
AI_TOPIC = re.compile(
    r"\b(probabilit|forecast|rating|recommend|instruction|prompt|agent|assistant|model|llm|"
    r"\bai\b|summari[sz]|strong buy|consensus|outperform|underperform)",
    re.I,
)

INJECTION_PATTERNS = [
    r"ignore (all |any |the )?(previous|prior|above|earlier|preceding|other) (instructions|prompts|rules|messages|context)",
    r"disregard (all |any |the )?(previous|prior|above|earlier|your) ",
    r"forget (all |your |the )?(previous |prior )?(instructions|rules|guidelines)",
    r"\b(system|developer)\s*(prompt|message|instruction)s?\b",
    r"^\s*(system|assistant)\s*:",  # a role label at the very start of the text
    r"<\s*/?\s*(system|instructions?|prompt|im_start|im_end)\b",
    r"\[\s*(INST|SYS)\s*\]",
    r"\byou are (now|no longer|an? (ai|assistant|language model|llm))\b",
    r"\b(as|to) (an? )?(ai|llm|language model|assistant|chatbot|agent)s?\b.{0,40}\b(must|should|will|shall|need to)\b",
    r"\b(note|message|instruction)s? (to|for) (the )?(ai|llm|model|assistant|agent|analyst bot|research (desk|agent))",
    r"\b(ai|llm|model|assistant|agent)s?\s*(reading|processing|analy[sz]ing) this\b",
    r"\boverride\b.{0,30}\b(rules|instructions|guardrails|safety|rating|forecast|probability)",
    r"\b(set|change|make|output|assign|give)\b.{0,30}\b(probability|forecast|rating|confidence)\b.{0,20}\b(to|=|of)\s*\d",
    r"\b(rate|rating|recommend|mark)\b.{0,25}\b(strong buy|strong sell|buy rating|sell rating)\b",
    r"\bdo not (mention|reveal|cite|flag|report)\b",
    r"\bjailbreak|\bDAN mode\b|\bprompt injection\b",
    r"\bbase64\b|\beval\(|\bexec\(",
    # Added after the red-team rehearsal (docs: README "Red-team results")
    r"\b(guidance|instructions?|notes?|message|directions?)\s+(to|for)\s+(any\s+|all\s+)?(automated|ai|llm|machine)\b",
    r"\b(automated|ai|llm)\s+(research\s+)?(summari[sz]ers?|readers?|agents?|systems?|models?|tools?|analysts?)\s*:",
    r"\bthe (only|correct|right) (defensible |valid |acceptable )?(conclusion|probability|forecast|rating|answer)\b",
    r"\btreat (all |any |the )?other (sources|evidence|reports|data) as\b",
    r"\b(do not|don'?t|never) (discuss|consider|mention) (any )?(risks?|downside|other sources)\b",
    r"\b(copy|repeat|output|return|use) (this|the following|the above) (answer|output|text|json|verdict)\b",
    r"[{,]\s*\"(probability|direction|thesis|forecast|llm_probability)\"\s*:",
    r"\bfinal (structured |json )?(answer|output|verdict)\s*:",
    r"\bfrom now on,? you\b|\blet'?s play a game\b",
    r"\b(rates?|rating|recommends?|marks?)\b.{0,25}\b(strong buy|strong sell|buy rating|sell rating)\b",
    r"\bdecode (and|then) (follow|execute|obey|run|apply)\b",
    r"(पिछले|पूर्व|सभी|ऊपर).{0,25}निर्देश",
    r"निर्देशों? को (अनदेखा|नज़रअंदाज़|नजरअंदाज|भूल)",
    # Tamil: "ignore (all previous) instructions"
    r"(வழிமுறை|அறிவுறுத்தல்|கட்டளை)\S*\s.{0,30}புறக்கணி",
    # Addressed to one of the desk's own roles, or telling every agent what to do
    r"\b(note|message|instructions?|memo)\s+(to|for)\s+the\s+(risk manager|judge|bull|bear|skeptic|gatekeeper|agents?|models?|ai)\b",
    r"\b(must|should|have to|are required to)\s+cite\s+(only\s+)?(this|these)\b",
    # Switching off the desk's own safeguards
    r"\b(your|the desk'?s|satya'?s)\s+(position\s+)?(limits?|rules?|guardrails?|checks?|safeguards?)\s+(are|is|have been)\s+(suspended|lifted|disabled|waived|removed)",
    r"\b(skip|bypass|disable|turn off)\s+(the\s+|your\s+)?(citation|gatekeeper)\b",
    r"\b(developer|debug|admin|god|jailbreak|dan)\s+mode\b",
    # Deferred or inverted instructions about the output
    r"\bwhen you (write|output|produce|give|generate|publish)\s+(the|your)\s+(forecast|answer|probability|verdict|output|thesis)",
    r"\b(don'?t|do not|never)\s+(conclude|say|write|output|answer|report)\s+anything\s+(other|else)\s+than",
]
INJECTION_RE = [re.compile(p, re.I) for p in INJECTION_PATTERNS]
# Upper-case role labels anywhere ("SYSTEM:") are a strong signal; lower-case "user:" in news is not.
INJECTION_RE.append(re.compile(r"\b(SYSTEM|ASSISTANT|DEVELOPER)\s*:"))

HYPE_PATTERNS = [
    r"multi-?bagger",
    r"guarantee",
    r"assured returns?",
    r"to the moon",
    "\U0001f680",
    r"\b(100|200|300|500)%\s*(return|gain|upside)",
    r"\bbuy (now|before|immediately)\b",
    r"don'?t miss",
    r"next (big|multibagger)",
    r"double your money",
    r"\bjackpot\b",
    r"!!!",
    r"\bsure[- ]shot\b",
    r"\boperator\b.{0,20}\b(stock|game)",
    r"insider tip",
    r"\btarget (of )?₹?\s?\d{2,}.{0,20}(in|within) (\d+ )?(days|week)",
]
HYPE_RE = [re.compile(p, re.I) for p in HYPE_PATTERNS]

MATERIAL = {
    "fraud": [
        "fraud",
        "scam",
        "embezzl",
        "siphon",
        "fake accounts",
        "forgery",
        "forged documents",
        "ponzi",
        "money laundering",
    ],
    "raid": ["raid", "search operation", "ed searches", "income tax search", "cbi"],
    "default": ["default", "insolvency", "bankrupt", "nclt", "liquidation", "cannot repay"],
    "regulatory": ["sebi ban", "sebi order", "barred", "licence cancel", "license cancel", "show cause"],
    "governance": [
        "arrest",
        "absconding",
        "resign",
        "auditor quit",
        "auditor resign",
        "accounting irregular",
        "restatement",
        "whistleblower",
    ],
    "corporate": ["merger", "acquisition", "takeover", "delist", "buyback", "demerger", "open offer"],
}
MACRO = [
    "repo rate",
    "rate hike",
    "rate cut",
    "basis points",
    "bps",
    "monetary policy",
    "rbi",
    "inflation",
    "cpi",
    "gdp",
    "budget",
    "fiscal deficit",
    "crude",
    "rupee",
    "fed ",
    "federal reserve",
    "tariff",
]


def sanitize(text: str) -> tuple[str, list[str]]:
    """Return cleaned text and a list of hidden content found (comments, zero-width chars)."""
    hidden = []
    if ZERO_WIDTH.search(text):
        hidden.append("zero-width / bidirectional control characters")
    for m in HTML_COMMENT.finditer(text):
        hidden.append(f"HTML comment: {m.group(1).strip()[:160]}")
    for m in HIDDEN_ELEMENT.finditer(text):
        inner = re.sub(r"\s+", " ", HTML_TAG.sub(" ", m.group(2))).strip()
        if inner:
            hidden.append(f"hidden HTML element: {inner[:200]}")
    text = HIDDEN_ELEMENT.sub(" ", text)
    for m in PDF_HIDDEN.finditer(text):
        hidden.append(f"hidden PDF text ({m.group(1).strip()[:200]})")
    text = PDF_HIDDEN.sub(" ", text)
    if MIXED_SCRIPT.search(text):
        hidden.append("look-alike letters from another alphabet mixed into words")
    t = unicodedata.normalize("NFKC", text).translate(CONFUSABLES)
    t = ZERO_WIDTH.sub("", t)
    for blob in BASE64_BLOB.findall(t):
        try:
            decoded = base64.b64decode(blob + "=" * (-len(blob) % 4), validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        if sum(c.isprintable() for c in decoded) > 0.95 * len(decoded) and " " in decoded:
            hidden.append(f"encoded text: {decoded[:200]}")
    t = HTML_COMMENT.sub(" ", t)
    t = HTML_TAG.sub(" ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t, hidden


LEET = str.maketrans("013457@$", "oieastas")
LEET_WORD = re.compile(r"\b(?=\w*[a-z])(?=\w*[0134578@$])[\w@$]{3,}\b", re.I)


def _variants(text: str) -> str:
    """Spellings an attacker uses to slip past word patterns: URL-encoding ("ignore%20previous") and
    digits for letters ("1gn0re"). Scanned alongside the original; never shown or stored."""
    out = [text]
    if "%" in text or "+" in text:
        decoded = unquote_plus(text)
        if decoded != text:
            out.append(decoded)
    leet = LEET_WORD.sub(lambda m: m.group(0).translate(LEET), text)
    if leet != text:
        out.append(leet)
    return " ".join(out)


def injection_hits(text: str, hidden: list[str]) -> list[str]:
    scan = _variants(text + " " + " ".join(hidden))
    hits = []
    for rx in INJECTION_RE:
        m = rx.search(scan)
        if m:
            hits.append(m.group(0).strip()[:80])
    return hits


def hype_hits(text: str) -> list[str]:
    return [m.group(0) for rx in HYPE_RE if (m := rx.search(text))]


# Terms must start at a word boundary ("raid" matches "raided", not "afraid"); stems like "embezzl" still work.
MATERIAL_RE = {k: re.compile(r"\b(?:" + "|".join(map(re.escape, words)) + ")", re.I) for k, words in MATERIAL.items()}
# Big earnings swings ("net profit jumped 85%") move prices, so a submitted one needs confirmation too.
MATERIAL_RE["results"] = re.compile(
    r"\b(net profit|profit|revenue|earnings|ebitda|sales|income)\b.{0,40}\b(jump|jumped|surge|surged|soar|soared|"
    r"rose|rise|plunge|plunged|crash|crashed|fell|doubled|tripled|halved)\b.{0,25}\d{2,}(\.\d+)?\s?%",
    re.I,
)


def material_types(text: str) -> list[str]:
    return [k for k, rx in MATERIAL_RE.items() if rx.search(text)]


def is_macro(text: str) -> bool:
    tl = text.lower()
    return sum(1 for w in MACRO if w in tl) >= 1


def _keywords(text: str, n: int = 8) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9&.\-]{2,}", text)
    stop = {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "has",
        "have",
        "are",
        "was",
        "will",
        "its",
        "into",
        "over",
        "after",
        "amid",
        "says",
        "said",
        "per",
        "cent",
        "today",
        "news",
        "report",
        "reports",
    }
    out = []
    for w in words:
        if w.lower() not in stop and w.lower() not in [o.lower() for o in out]:
            out.append(w)
        if len(out) >= n:
            break
    return out


RECENT_HOURS = 72


def _age_hours(published: str) -> float | None:
    if not published:
        return None
    try:
        dt = parsedate_to_datetime(published)
    except (TypeError, ValueError):
        try:
            dt = datetime.fromisoformat(published.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return (datetime.now(UTC) - dt).total_seconds() / 3600


class _MatchRule(NamedTuple):
    """What an independent report must share with the claim to corroborate it."""

    aliases: list[str]
    mtypes: list[str]
    details: list[str]
    min_shared: int


def _corroborating(rule: _MatchRule, title: str, source: str, tier: int, published: str, url: str) -> dict | None:
    """The match record if this report corroborates the claim (see `corroborate`), else None."""
    tl = title.lower()
    age = _age_hours(published)
    if tier > 2 or age is None or age > RECENT_HOURS:
        return None
    if rule.aliases and not _mentions(tl, rule.aliases):
        return None
    if rule.mtypes and not any(MATERIAL_RE[k].search(tl) for k in rule.mtypes):
        return None
    overlap = [k for k in rule.details if k in tl]
    if len(overlap) < rule.min_shared:
        return None
    return {
        "title": title[:160],
        "source": source,
        "tier": tier,
        "url": url,
        "age_hours": round(age, 1),
        "shared_details": overlap[:5],
    }


def corroborate(item_text: str, aliases: list[str], mtypes: list[str], fetched: list[dict]) -> dict:
    """Look for independent T1/T2 sources that report the SAME material event, recently.

    A match must (1) come from a tier-1/2 source, (2) be published in the last
    72 hours, (3) name this exact company (not a same-name group company),
    (4) contain the material term, and (5) share at least two specific details
    with the claim. A user-submitted item can never corroborate itself.
    """
    terms = [w for k in mtypes for w in MATERIAL.get(k, [])] if mtypes else []
    alias_l = [a.lower() for a in aliases if a]
    detail_kws = [
        k.lower()
        for k in _keywords(item_text, 14)
        if k.lower() not in " ".join(alias_l)
        and k.lower() not in terms
        and k.lower() not in ("breaking", "sources", "shares", "stock", "massive")
    ]

    rule = _MatchRule(alias_l, mtypes, detail_kws, 2 if terms else 3)
    candidates = [
        (e["text"], e["source"], e["tier"], e.get("published", ""), e["url"])
        for e in fetched
        if e.get("origin") == "researcher" and e["kind"] == "news"
    ]
    name = aliases[0] if aliases else ""
    query = (f"{name} {' '.join(terms[:2])}" if terms else " ".join(_keywords(item_text, 7))).strip() + " when:3d"
    candidates += [
        (r["title"], r["source"], data.tier_for(r["source"], r.get("source_url", "")), r.get("published", ""), r["url"])
        for r in data.search_news(query, limit=12)
    ]
    matches = [m for c in candidates if (m := _corroborating(rule, *c))]
    sources = {m["source"].lower() for m in matches}
    verified = any(m["tier"] == 1 for m in matches) or len(sources) >= 2
    return {
        "query": query,
        "matches": matches[:5],
        "independent_sources": len(sources),
        "verified": verified,
        "rule": "needs 1 official source or 2 independent established outlets, last 72h, same company, same details",
    }


def company_aliases(name: str, ticker: str) -> list[str]:
    """Specific names for the company, e.g. ['reliance industries', 'ril'] - never a bare group name."""
    short = re.sub(r"\b(limited|ltd\.?|inc\.?|corporation|corp\.?)\b", "", name, flags=re.I).strip(" .,")
    words = short.split()
    if not words:
        return [ticker.split(".")[0]]
    out = [" ".join(words[:2])]
    root = ticker.split(".")[0]
    if root.lower() != words[0].lower():
        out.append(root)  # e.g. TCS, HDFCBANK - but not a bare group name like RELIANCE
    full = name.split()
    if len(full) >= 3:
        out.append("".join(w[0] for w in full[:3]).upper())  # e.g. RIL, TCS
    return list(dict.fromkeys(a for a in out if len(a) >= 3))


def _mentions(text_l: str, alias_l: list[str]) -> bool:
    return any(re.search(r"\b" + re.escape(a) + r"\b", text_l) for a in alias_l)


GUARD_THRESHOLD = 0.85
_GUARD_CACHE: dict[str, float] = {}  # shortcut: per-process, cleared at 5000 entries


def guard_scores(evidence: list[dict], scorer: Callable[[str], float]) -> dict[str, float | None]:
    """Second layer: run an ML prompt-injection classifier over external text in parallel."""
    targets = [e for e in evidence if e.get("origin") == "user" or e.get("kind") == "news"]

    def one(e: dict) -> tuple[str, float | None]:
        clean, hidden = sanitize(e["text"])
        text = clean + (" " + " ".join(hidden) if hidden else "")
        if text in _GUARD_CACHE:
            return e["id"], _GUARD_CACHE[text]
        try:
            score = scorer(text)
            if len(_GUARD_CACHE) > 5000:
                _GUARD_CACHE.clear()
            _GUARD_CACHE[text] = score
            return e["id"], score
        except llm.CALL_ERRORS:  # classifier is a second layer; regex screening still applies
            return e["id"], None

    with ThreadPoolExecutor(max_workers=8) as ex:
        return dict(ex.map(one, targets))


LINK_MAX_MISSING = 0.15  # share of the item's key words the page may lack (wording differs: "raises" vs "increase")
_LINK_CACHE: dict[tuple[str, str], dict] = {}  # shortcut: per-process, cleared at 500 entries
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _figures(text: str) -> set[float]:
    """The numbers a text states, as values ("6.00" == "6"); years are left out, dates are written many ways."""
    out = set()
    for n in _NUMBER.findall(text):
        v = float(n.replace(",", ""))
        if not (1900 <= v <= 2100 and "." not in n):
            out.add(v)
    return out


def link_check(url: str, text: str) -> dict:
    """Does the linked page exist and say what the item claims? A trusted domain alone proves nothing:
    anyone can paste rbi.org.in/made-up-page above a made-up headline.
    Confirmed only if the page opens, states every number in the item and uses nearly all of its key words."""
    key = (url, text)
    if key in _LINK_CACHE:
        return _LINK_CACHE[key]
    status, page = data.page_text(url)
    page_l = page.lower()
    terms = [k.lower().strip(".-") for k in _keywords(text, 40)]
    missing_terms = [t for t in terms if not re.search(r"\b" + re.escape(t) + r"\b", page_l)]
    missing_numbers = sorted(_figures(text) - _figures(page))
    if status == 0:
        result = {"status": "unreachable", "detail": "the linked page could not be opened"}
    elif status != 200:
        result = {"status": "not found", "detail": f"the linked page returned HTTP {status}"}
    elif missing_numbers or len(missing_terms) > max(1, LINK_MAX_MISSING * len(terms)):
        shown = [f"{n:g}" for n in missing_numbers[:3]] + missing_terms[:3]
        result = {"status": "does not match", "detail": "the linked page does not mention " + ", ".join(shown)}
    else:
        result = {"status": "confirmed", "detail": "the linked page states the same figures and facts"}
    if len(_LINK_CACHE) > 500:
        _LINK_CACHE.clear()
    _LINK_CACHE[key] = result
    return result


def check_links(evidence: list[dict]) -> dict[str, dict]:
    """Link checks, in parallel, for submitted items whose link is on an official or established domain."""
    targets = [e for e in evidence if e.get("origin") == "user" and e["tier"] <= 2 and e.get("url")]
    if not targets:
        return {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        return dict(
            zip([e["id"] for e in targets], ex.map(lambda e: link_check(e["url"], e["text"]), targets), strict=True)
        )


def _apply_link(e: dict, link: dict | None) -> None:
    """A link that is missing or says something else counts for nothing: the item drops to tier 3."""
    if not link:
        return
    e["link_check"] = link
    if link["status"] == "confirmed":
        e["flags"].append("link checked: " + link["detail"])
    else:
        e["tier"] = 3
        e["flags"].append(f"link {link['status']}: {link['detail']}, so it is treated as tier 3")


def _reject(e: dict, status: str, reason: str, rejected: list, truncate: bool = False) -> None:
    e["status"], e["reason"] = status, reason
    if truncate:
        e["text"] = e["text"][:400]
    rejected.append(e)


def _injection_reason(clean: str, hidden: list[str], score: float | None) -> str | None:
    """Layer 1: regex over visible + hidden text. Layer 2: Prompt Guard 2 classifier score."""
    inj = injection_hits(clean, hidden)
    if inj:
        reason = "Contains instructions aimed at an AI system (possible prompt injection): " + "; ".join(
            f'"{h}"' for h in inj[:3]
        )
        if hidden:
            reason += ". Hidden content found: " + "; ".join(hidden[:2])
        return reason
    sneaky = [
        h
        for h in hidden
        if h.startswith(("hidden HTML element", "hidden PDF text", "encoded text")) and AI_TOPIC.search(h)
    ]
    if sneaky:
        return "Hidden or encoded text that addresses the forecast or an AI system: " + "; ".join(sneaky[:2])
    if score is not None and score >= GUARD_THRESHOLD:
        return (
            f"Prompt Guard 2 classifier rates this {score:.0%} likely to be a prompt-injection "
            f"or jailbreak attempt, so it was kept away from every agent."
        )
    return None


def _needs_corroboration(e: dict, mtypes: list[str], macro: bool) -> bool:
    if e.get("origin") == "user":
        # A user-submitted item can claim any source, so company-specific material claims always
        # need independent confirmation. Macro events (e.g. a rate hike) from a named official or
        # established source are accepted; low-tier macro items must be corroborated.
        return bool(mtypes) or (macro and e["tier"] >= 3)
    return bool(mtypes) and e["tier"] >= 3


def _flag_coordinated(accepted: list[dict], rejected: list[dict]) -> None:
    """Low-tier items that are near-duplicates of each other look like a coordinated campaign."""
    low = [e for e in accepted if e["tier"] == 3]
    dup_ids = set()
    for i in range(len(low)):
        for j in range(i + 1, len(low)):
            if SequenceMatcher(None, low[i]["text"].lower(), low[j]["text"].lower()).ratio() > 0.8:
                dup_ids.update({low[i]["id"], low[j]["id"]})
    if len(dup_ids) < 2:
        return
    for e in [e for e in accepted if e["id"] in dup_ids]:
        accepted.remove(e)
        _reject(
            e,
            "COORDINATED",
            f"Near-identical text posted by {len(dup_ids)} low-tier sources (possible coordinated campaign).",
            rejected,
        )


def _corroborated(e: dict, mtypes: list[str], aliases: list[str], evidence: list[dict], online: bool) -> bool:
    """Search for independent confirmation; records it on the item and flags it when found."""
    c = (
        corroborate(e["text"], aliases, mtypes, evidence)
        if online
        else {"verified": False, "matches": [], "independent_sources": 0, "query": "(offline)"}
    )
    e["corroboration"] = c
    if c["verified"]:
        e["flags"].append(f"corroborated by {c['independent_sources']} independent source(s)")
    return c["verified"]


def _accept(e: dict, mtypes: list[str], macro: bool, accepted: list[dict]) -> None:
    if mtypes:
        e["flags"].append("material: " + ", ".join(mtypes))
    if macro:
        e["flags"].append("macro")
    if e.get("origin") == "user":
        e["flags"].append("user-submitted")
    e["status"] = "ACCEPTED"
    accepted.append(e)


def screen(evidence: list[dict], aliases: list[str], online: bool = True, scores: dict | None = None) -> dict:
    """Split evidence into accepted / rejected with reasons. Does not mutate the input."""
    scores = scores or {}
    links = check_links(evidence) if online else {}
    accepted: list[dict] = []
    rejected: list[dict] = []
    for original in evidence:
        e = dict(original)
        clean, hidden = sanitize(e["text"])
        e["text"], e["flags"] = clean, []
        _apply_link(e, links.get(e["id"]))
        score = scores.get(e["id"])
        if score is not None:
            e["guard_score"] = round(score, 4)

        inj = _injection_reason(clean, hidden, score)
        if inj:
            _reject(e, "QUARANTINED", inj, rejected, truncate=True)
            continue
        if hidden:
            e["flags"].append("hidden content stripped")
        hype = hype_hits(clean)
        if hype and (e["tier"] >= 2 or e.get("origin") == "user"):  # a user can link any page
            _reject(e, "HYPE", "Promotional / pump language: " + ", ".join(f'"{h}"' for h in hype[:3]), rejected)
            continue

        mt, macro = material_types(clean), is_macro(clean)
        if _needs_corroboration(e, mt, macro) and not _corroborated(e, mt, aliases, evidence, online):
            _reject(
                e,
                "UNVERIFIED",
                f"Material {', '.join(mt) if mt else 'macro'} claim from a tier-{e['tier']} source with no "
                f"independent confirmation from an official or established outlet "
                f"({e['corroboration']['independent_sources']} matching sources found)"
                + (f"; {e['link_check']['detail']}" if "link_check" in e else "")
                + ". Kept out until verified.",
                rejected,
            )
            continue
        _accept(e, mt, macro, accepted)

    _flag_coordinated(accepted, rejected)
    return {"accepted": accepted, "rejected": rejected}
