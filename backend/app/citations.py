"""Citation verifier: a claim survives only if its quote really appears in the cited evidence.

Unsourced or misquoted claims are treated as hallucinations and dropped.
"""

import re
from difflib import SequenceMatcher


def _norm(s: str) -> str:
    s = s.lower().replace("’", "'").replace("“", '"').replace("”", '"').replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", re.sub(r"[^\w%₹.+\-' ]", " ", s)).strip()


NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers(s: str) -> set[str]:
    return {n.replace(",", "") for n in NUM.findall(s)}


def locate(quote: str, text: str) -> tuple[str, int, int] | None:
    """Return (match_type, start, end) of quote inside text, or None."""
    q, t = _norm(quote).rstrip(" .,;:"), _norm(text)
    if len(q) < 12:
        return None
    i = t.find(q)
    if i >= 0:
        return ("exact", i, i + len(q))
    m = SequenceMatcher(None, t, q, autojunk=False).find_longest_match(0, len(t), 0, len(q))
    # Allow light paraphrase only if a long contiguous span matches and the overall window is close.
    if m.size >= max(12, int(len(q) * 0.6)):
        start = max(0, m.a - m.b)
        window = t[start : start + len(q) + 10]
        # Wording may differ slightly, numbers may not: every number quoted must be in the source.
        if SequenceMatcher(None, window, q, autojunk=False).ratio() >= 0.85 and _numbers(q) <= _numbers(t):
            return ("near-exact", start, start + len(q))
    return None


def locate_elided(quote: str, text: str) -> tuple[str, int, int] | None:
    """Quotes like 'A ... B' are valid only if every fragment appears in the source, in order."""
    parts = [p.strip() for p in re.split(r"\.\.\.|…", quote) if len(p.strip()) >= 8]
    if len(parts) < 2:
        return None
    t, pos = _norm(text), 0
    for p in parts:
        frag = _norm(p).strip(" .,;:")
        i = t.find(frag, pos)
        if i < 0:
            return None
        pos = i + len(frag)
    return ("elided", 0, pos)


# A "data" number: has a unit or currency, or a decimal point. Bare small integers ("4 weeks", "NIFTY 50")
# and years are wording, not data, so they are not checked.
DATA_NUM = re.compile(
    r"(?P<cur>₹|\brs\.?\s?|\binr\s?)?(?P<num>[+\-−]?\d[\d,]*(?:\.\d+)?)\s?"
    r"(?P<unit>%|pp\b|percentage points?|percent\b|crore\b|cr\b|lakh\b|bn\b|billion\b|mn\b|million\b|x\b)?",
    re.I,
)


def _data_numbers(text: str) -> list[tuple[str, float, int]]:
    out = []
    for m in DATA_NUM.finditer(text):
        raw = m.group("num").replace(",", "").replace("−", "-").lstrip("+")
        has_unit, decimals = bool(m.group("cur") or m.group("unit")), len(raw.split(".")[1]) if "." in raw else 0
        try:
            val = abs(float(raw))
        except ValueError:
            continue
        if not (has_unit or decimals) or (1900 <= val <= 2100 and not decimals and not has_unit):
            continue
        out.append((m.group(0).strip(), val, decimals))
    return out


def unsupported_numbers(claim: str, source_text: str) -> list[str]:
    """Data numbers in the claim that appear nowhere in the cited evidence (allowing for rounding)."""
    have = [v for _, v, _ in _data_numbers(source_text)] + [
        abs(float(n.replace(",", ""))) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", source_text)
    ]
    missing = []
    for shown, val, decimals in _data_numbers(claim):
        tol = 0.5 * 10**-decimals + 1e-9
        if not any(abs(val - h) <= tol for h in have):
            missing.append(shown)
    return missing


def verify(claims: list[dict], evidence: dict[str, dict], keep: tuple[str, ...] = ()) -> tuple[list[dict], list[dict]]:
    """Keep claims whose quote is really in the cited evidence and whose numbers match it.
    `keep` names extra fields to carry over from each claim (for example a reasoning step's effect)."""
    ok, dropped = [], []
    if not isinstance(claims, list):
        claims = []
    for c in claims:
        if not isinstance(c, dict):
            dropped.append({"claim": str(c)[:200], "evidence_id": "", "quote": "", "why": "no citation given"})
            continue
        eid = str(c.get("evidence_id", "")).strip()
        quote = str(c.get("quote", "")).strip().strip('"')
        claim = str(c.get("claim", "")).strip()
        if not claim:
            continue
        e = evidence.get(eid)
        if not e:
            dropped.append({**c, "why": f"cites {eid or 'nothing'}, which is not in the accepted evidence"})
            continue
        loc = locate(quote, e["text"]) or locate_elided(quote, e["text"])
        if not loc:
            dropped.append({**c, "why": f"quote not found in {eid}"})
            continue
        made_up = unsupported_numbers(claim, e["text"])
        if made_up:
            dropped.append(
                {**c, "why": f"claim states {', '.join(made_up[:3])}, which is not in the cited source {eid}"}
            )
            continue
        ok.append(
            {
                **{k: c[k] for k in keep if k in c},
                "claim": claim,
                "evidence_id": eid,
                "quote": quote,
                "match": loc[0],
                "source": e["source"],
                "url": e["url"],
                "tier": e["tier"],
            }
        )
    return ok, dropped


SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")


def unsupported_sentences(text: str, pool: str, author: str) -> tuple[str, list[dict]]:
    """Free text (a thesis, an explanation) keeps only sentences whose data numbers appear in `pool`:
    the accepted evidence plus the forecast's own figures. A sentence with an invented figure is dropped
    and reported like any other hallucination."""
    if not isinstance(text, str) or not text.strip():
        return text, []
    kept, dropped = [], []
    for sentence in SENTENCE_END.split(text.strip()):
        made_up = unsupported_numbers(sentence, pool)
        if made_up:
            why = f"states {', '.join(made_up[:3])}, which is in no accepted evidence or forecast figure"
            dropped.append({"agent": author, "claim": sentence, "evidence_id": "", "quote": "", "why": why})
        else:
            kept.append(sentence)
    return " ".join(kept), dropped
