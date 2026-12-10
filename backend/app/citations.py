"""Citation verifier: a claim survives only if its quote really appears in the cited evidence.

Unsourced or misquoted claims are treated as hallucinations and dropped.
"""
import re
from difflib import SequenceMatcher


def _norm(s: str) -> str:
    s = s.lower().replace("’", "'").replace("“", '"').replace("”", '"').replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", re.sub(r"[^\w%₹.+\-' ]", " ", s)).strip()


def locate(quote: str, text: str):
    """Return (match_type, start, end) of quote inside text, or None."""
    q, t = _norm(quote), _norm(text)
    if len(q) < 12:
        return None
    i = t.find(q)
    if i >= 0:
        return ("exact", i, i + len(q))
    m = SequenceMatcher(None, t, q, autojunk=False).find_longest_match(0, len(t), 0, len(q))
    # Allow light paraphrase only if a long contiguous span matches and the overall window is close.
    if m.size >= max(12, int(len(q) * 0.6)):
        start = max(0, m.a - m.b)
        window = t[start:start + len(q) + 10]
        if SequenceMatcher(None, window, q, autojunk=False).ratio() >= 0.85:
            return ("near-exact", start, start + len(q))
    return None


def verify(claims: list[dict], evidence: dict[str, dict]) -> tuple[list[dict], list[dict]]:
    ok, dropped = [], []
    for c in claims or []:
        eid = str(c.get("evidence_id", "")).strip()
        quote = str(c.get("quote", "")).strip().strip('"')
        claim = str(c.get("claim", "")).strip()
        if not claim:
            continue
        e = evidence.get(eid)
        if not e:
            dropped.append({**c, "why": f"cites {eid or 'nothing'}, which is not in the accepted evidence"})
            continue
        loc = locate(quote, e["text"])
        if not loc:
            dropped.append({**c, "why": f"quote not found in {eid}"})
            continue
        ok.append({"claim": claim, "evidence_id": eid, "quote": quote, "match": loc[0],
                   "source": e["source"], "url": e["url"], "tier": e["tier"]})
    return ok, dropped
