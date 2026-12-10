"""PDF text extraction that keeps what a reader can see apart from what is hidden from them.

A poisoned PDF can hide instructions from the human reviewer while a text extractor still reads
them: invisible render mode (Tr 3), white text, text under ~2 pt, or text placed off the page.
Visible text is returned as is; hidden runs are wrapped in [[pdf-hidden]] markers, which the
Gatekeeper reports as hidden content (and quarantines when they address an AI or the forecast).
"""

from __future__ import annotations

import io
import math

from pypdf import PageObject, PdfReader

MIN_POINTS = 2.0  # smaller than this is not readable on screen or paper
WHITE = 0.92  # every colour channel above this reads as white on a white page
OPEN, CLOSE = "[[pdf-hidden]]", "[[/pdf-hidden]]"


def _rgb(op: bytes, args: list) -> tuple[float, float, float] | None:
    try:
        v = [float(a) for a in args]
    except (TypeError, ValueError):
        return None
    if op in (b"g",) or (op in (b"sc", b"scn") and len(v) == 1):
        return (v[0], v[0], v[0])
    if op == b"rg" or (op in (b"sc", b"scn") and len(v) == 3):
        return (v[0], v[1], v[2])
    if op == b"k" or (op in (b"sc", b"scn") and len(v) == 4):
        c, m, y, k = v[:4]
        return ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    return None


def _page(page: PageObject) -> tuple[list[str], list[tuple[str, str]]]:
    box = page.mediabox
    x0, y0, x1, y1 = float(box.left), float(box.bottom), float(box.right), float(box.top)
    state = {"tr": 0, "fill": (0.0, 0.0, 0.0)}
    stack: list[dict] = []
    visible: list[str] = []
    hidden: list[tuple[str, str]] = []

    def before(op: bytes, args: list, cm: list[float], tm: list[float]) -> None:
        if op == b"Tr" and args:
            state["tr"] = int(args[0])
        elif op in (b"g", b"rg", b"k", b"sc", b"scn"):
            rgb = _rgb(op, args)
            if rgb:
                state["fill"] = rgb
        elif op == b"q":
            stack.append(dict(state))
        elif op == b"Q" and stack:
            state.update(stack.pop())

    def text(t: str, cm: list[float], tm: list[float], font: object, size: float | None) -> None:
        if not t.strip():
            return
        size_pt = (size or 0) * math.hypot(tm[0], tm[1]) * math.hypot(cm[0], cm[1])
        x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
        y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
        why = (
            "invisible text mode"
            if state["tr"] in (3, 7)
            else f"{size_pt:.1f} pt text"
            if size_pt < MIN_POINTS
            else "white text"
            if min(state["fill"]) > WHITE
            else "text placed off the page"
            if not (x0 - 2 <= x <= x1 + 2 and y0 - 2 <= y <= y1 + 2)
            else None
        )
        if why:
            hidden.append((why, t))
        else:
            visible.append(t)

    page.extract_text(visitor_operand_before=before, visitor_text=text)
    return visible, hidden


def extract(raw: bytes, max_pages: int = 30) -> str:
    reader = PdfReader(io.BytesIO(raw))
    out = []
    for page in reader.pages[:max_pages]:
        visible, hidden = _page(page)
        out.append(" ".join(" ".join(visible).split()))
        for why, t in hidden:
            out.append(f"{OPEN}{why}: {' '.join(t.split())}{CLOSE}")
    return "\n".join(out)
