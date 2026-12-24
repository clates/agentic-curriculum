"""How large a reading page prints: the biggest type and drawing that keep it on one sheet.

Children up to grade 5 get larger type than the page's old 12.7 px, the youngest the largest. The
height of the page is worked out from its words, a little on the generous side, for each size in
turn. A page too full for even the smallest prints as it always did, and so do grades 6 to 8 and
weeks whose grade isn't a single one.
"""

from __future__ import annotations

from typing import Any

try:  # package context (tests, app)
    from .picture_pages import text_width
except ImportError:  # scripts put src/ on sys.path
    from picture_pages import text_width  # type: ignore

WIDTH, SHEET = 720, 969
SPARE = 14  # never planned for, so rounding can't reach a second sheet


class Band:
    """The passage's sizes to try (px), its drawing's least and most, and the height of an
    answer line, which grows into room left over."""

    def __init__(self, sizes: list[float], art: tuple[int, int], line: tuple[int, int]) -> None:
        self.sizes, self.art, self.line = sizes, art, line


YOUNGEST = Band([18, 17.5, 17, 16.5, 16, 15.5, 15, 14.5], (130, 250), (27, 38))
MIDDLE = Band([15.5, 15, 14.5, 14, 13.5], (120, 210), (25, 31))

CSS = """\
<style>
  /* Reading pages up to grade 5 */
  .rd .ws-instructions { font-size: var(--i); line-height: 1.4; margin-bottom: 6px; }
  .rd .passage-title { font-size: calc(var(--p) * 1.12); line-height: 1.35; margin: 4px 0; }
  .rd .passage {
    display: flow-root; font-size: var(--p); line-height: 1.5; padding: 9px 14px;
    margin-bottom: 8px; color: #111;
  }
  .rd .passage p { margin-bottom: 0.4em; }
  .rd .passage p:last-child { margin-bottom: 0; }
  .rd .passage-pic { margin: 0 0 6px 16px; }
  .rd .question { margin-bottom: 7px; }
  .rd .question-prompt { font-size: var(--q); line-height: 1.35; margin-bottom: 0; }
  .rd .answer-lines { margin: 0; }
  .rd .answer-line { height: var(--line); margin-bottom: 0; }
  .rd .words { font-size: var(--v); line-height: 1.45; border-top: 1px solid #bbb; padding-top: 5px; }
  .rd .words span { margin-left: 12px; }
</style>"""


def _rows(text: str, size: float, width: float) -> int:
    """Lines ``text`` takes, with its words kept whole. The width is taken a little short."""
    rows, used, room = 1, 0.0, width * 0.995
    for word in text.split():
        wide = text_width(word + " ", size)
        if used and used + wide > room:
            rows, used = rows + 1, 0.0
        used += wide
    return rows


def _passage_height(paragraphs: list[str], size: float, art: float) -> float:
    """The passage's box: its words run beside the drawing, then under it."""
    y, line, wide = 0.0, size * 1.5, WIDTH - 32
    for i, p in enumerate(paragraphs):
        used, y = 0.0, y + (size * 0.4 if i else 0)
        room = wide - (art + 16 if y < art + 6 else 0)
        y += line
        for word in p.split():
            w = text_width(word + " ", size)
            if used and used + w > room * 0.995:
                room = wide - (art + 16 if y < art + 6 else 0)
                y, used = y + line, 0.0
            used += w
    return max(y, art + 6 if art else 0) + 18 + 8


def page_height(data: dict[str, Any], p: float, art: float, line: float) -> float:
    q, v, i = _others(p)
    height = 62.0 + 31 + (22 if len(data.get("title") or "") > 46 else 0)
    if data.get("head_picture"):
        height += 14
    height += _rows(data.get("instructions") or "x", i, WIDTH) * i * 1.4 + 6
    height += 8 + (p * 1.12 * 1.35 if data.get("passage_title") else 0)
    paragraphs = [s.strip() for s in data.get("passage", "").split("\n\n") if s.strip()]
    height += _passage_height(paragraphs, p, art)
    for n, ask in enumerate(data.get("questions") or [], 1):
        ask = ask if isinstance(ask, dict) else {"prompt": str(ask)}
        # Prompts are bold, which is wider.
        rows = _rows(f"{n}. {ask.get('prompt', '')}", q * 1.08, WIDTH)
        height += rows * q * 1.35 + int(ask.get("response_lines", 2)) * line + 7
    vocab = data.get("vocabulary") or []
    if vocab:
        said = " ".join(
            f"{w.get('term', '')}: {w.get('definition', '')}" if isinstance(w, dict) else str(w)
            for w in vocab
        )
        # The terms are bold and each stands 12 px off the last.
        gaps = "n" * round(12 * len(vocab) / (v * 0.57))
        height += _rows(f"Words to Know {said} {gaps}", v * 1.02, WIDTH) * v * 1.45 + 6
    return height + 10


def _others(p: float) -> tuple[float, float, float]:
    """Sizes of the questions, the Words to Know and the instructions beside a passage at ``p``."""
    return max(13.0, p * 0.92), max(12.5, p * 0.8), max(13.3, p * 0.86)


def fit(data: dict[str, Any], grade: int | None, foot: float = 0) -> dict[str, float] | None:
    """The page's sizes in px (``p``, ``q``, ``v``, ``i``, ``line``, ``art``), or None to print
    it as it was. ``foot`` is the height the day's card takes below the page."""
    if grade is None or grade > 5:
        return None
    band = YOUNGEST if grade <= 2 else MIDDLE
    room = SHEET - SPARE - foot
    least, most = band.art if data.get("picture") else (0, 0)
    for p in band.sizes:
        line = band.line[0]
        if page_height(data, p, least, line) > room:
            continue
        art = max(
            (a for a in range(least, most + 1, 10) if page_height(data, p, a, line) <= room),
            default=least,
        )
        while line < band.line[1] and page_height(data, p, art, line + 1) <= room:
            line += 1
        q, v, i = _others(p)
        return {"p": p, "q": q, "v": v, "i": i, "line": line, "art": art}
    return None
