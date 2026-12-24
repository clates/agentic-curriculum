"""Lay out the picture pages (``weekdoc.kinds_pictures``) as SVG.

Each function takes a page's data and the height it may use, and returns the page below its
head. Drawing in one coordinate space (720 wide, a Letter sheet less its margins) means every
position is worked out here, nothing overlaps, and the page looks the same on screen and on
paper. The same data always gives the same page.
"""

from __future__ import annotations

import html
import math
from typing import Any

try:  # package context (tests, app)
    from .weekdoc import art
    from .weekdoc import kinds_pictures as kp
    from .weekdoc.art.moon import PHASES, shadow_path
except ImportError:  # scripts put src/ on sys.path
    from weekdoc import art  # type: ignore
    from weekdoc import kinds_pictures as kp  # type: ignore
    from weekdoc.art.moon import PHASES, shadow_path  # type: ignore

W = 720  # CSS pixels: the printable width of a Letter sheet
INK, FAINT = "#111", "#9a9a9a"
# Letter widths in Andika as a share of its size, measured in Chromium.
_WIDTHS = {
    0.27: " '`’‘il",
    0.30: "j.:",
    0.32: ",;|",
    0.38: "!f()[]",
    0.42: "t-^r",
    0.48: "JsI/{}”",
    0.51: '"*c?kz“vy–',
    0.54: "Lexégq",
    0.57: "FaboEShpPdnuñ",
    0.59: "#$+0123456789<=>&Z",
    0.63: "T_BKRY",
    0.66: "XCVA",
    0.71: "GDUOHQN",
    0.76: "%w",
    0.84: "m@…—",
    0.88: "M",
    1.02: "W",
}
_CHAR = {c: w for w, letters in _WIDTHS.items() for c in letters}
DEFAULT_ROOM = 730.0

CSS = """\
<style>
  /* Picture pages */
  .pp { display: block; width: 100%; height: auto; }
  .pp text { fill: #111; }
  .pp-say { font-size: 13pt; font-weight: bold; line-height: 1.35; margin: 12px 0 6px; }
  .pp-qs { list-style: none; margin-top: 12px; font-size: 13pt; line-height: 1.35; }
  .pp-qs.two { display: grid; grid-template-columns: 1fr 1fr; gap: 0 32px; }
  .pp-qs li { position: relative; padding-left: 26px; margin-bottom: 8px; }
  .pp-qs b { position: absolute; left: 0; }
  .pp-line { border-bottom: 1.5px solid #555; height: 30px; }
  .pp-qs li.run b { bottom: 0; }
  .pp-qs .short { display: flex; gap: 14px; align-items: flex-end; height: 32px; }
  .pp-qs .short .pp-line { flex: 1; height: 24px; }
</style>"""


def _h(text: Any) -> str:
    return html.escape(str(text))


def text_width(text: str, size: float) -> float:
    """About how wide ``text`` prints in Andika."""
    return size * sum(_CHAR.get(c, 0.59) for c in text)


def _fit(text: str, size: float, width: float) -> float:
    """``size``, or the smaller one at which ``text`` is no wider than ``width``."""
    return min(size, width / max(0.1, text_width(text, 1)))


def _text(
    x: float,
    y: float,
    text: str,
    size: float = 18,
    *,
    at: str = "middle",
    bold: bool = False,
    fill: str = "",
    extra: str = "",
) -> str:
    paint = f' style="fill:{fill}"' if fill else ""
    weight = ' font-weight="700"' if bold else ""
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size:.1f}" text-anchor="{at}"{weight}{paint}'
        f"{extra}>{_h(text)}</text>"
    )


def _rule(x1: float, y: float, x2: float) -> str:
    return f'<path d="M{x1:.1f} {y:.1f}H{x2:.1f}" stroke="#555" stroke-width="1.8"/>'


def _box(x: float, y: float, w: float, h: float, r: float = 14, extra: str = "") -> str:
    look = extra or f'fill="#fff" stroke="{INK}" stroke-width="2.6"'
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" {look}/>'


def _svg(height: float, body: str, label: str) -> str:
    return (
        f'<svg class="pp" viewBox="0 0 {W} {height:.0f}" role="group" aria-label="{_h(label)}">'
        f"{body}</svg>"
    )


def _picture(picture: Any, name: str, x: float, y: float, size: float, **how: Any) -> str:
    """The drawing, or a card with its word where the library has none."""
    if picture is not None:
        return art.use(picture, x, y, size, **how)
    look = f'fill="#fff" stroke="{INK}" stroke-width="2"'
    return _box(x + size * 0.04, y + size * 0.27, size * 0.92, size * 0.46, 6, look) + _text(
        x + size / 2, y + size * 0.56, name, _fit(name, size * 0.3, size * 0.86), bold=True
    )


def _word_box(words: list[str], top: float, primary: str, tint: str) -> tuple[str, float]:
    """The word box across the page: its drawing and its height."""
    left = 114.0
    size, x, line, rows = 17, left, 27, [[]]  # type: ignore[var-annotated]
    for word in words:
        width = text_width(word, size) + 24
        if x + width > W - 8 and rows[-1]:
            rows.append([])
            x = left
        rows[-1].append((x, word))
        x += width
    height = len(rows) * line + 17
    body = _box(0, top, W, height, 12, f'fill="{tint}"')
    body += _text(18, top + 28, "Word box", 17, at="start", bold=True, fill=primary)
    for r, row in enumerate(rows):
        for at, word in row:
            body += _text(at, top + 28 + r * line, word, size, at="start")
    return body, height


# ── questions under a picture ──


def _side_by_side(questions: list[dict[str, Any]]) -> bool:
    return len(questions) == 2 and all(
        not q.get("short") and len(q["prompt"]) <= 62 and q.get("lines", 1) == 1 for q in questions
    )


def _questions_height(questions: list[dict[str, Any]]) -> float:
    if not questions:
        return 0
    across = 33 if _side_by_side(questions) else 74
    tall = [
        (
            40
            if q.get("short")
            else math.ceil(len(q["prompt"]) / across) * 24 + q.get("lines", 1) * 30 + 10
        )
        for q in questions
    ]
    return 14 + (max(tall) if _side_by_side(questions) else sum(tall))


def _questions(questions: list[dict[str, Any]], primary: str) -> str:
    if not questions:
        return ""
    items = ""
    for i, q in enumerate(questions, 1):
        body = _h(q["prompt"]) + '<div class="pp-line"></div>' * q.get("lines", 1)
        if q.get("short"):  # a word or a number: its line runs on from the question
            body = f'<div class="short"><span>{_h(q["prompt"])}</span><div class="pp-line"></div></div>'
            items += f'<li class="run"><b style="color:{primary}">{i}.</b>{body}</li>'
            continue
        items += f'<li><b style="color:{primary}">{i}.</b>{body}</li>'
    two = " two" if _side_by_side(questions) else ""
    return f'<ol class="pp-qs{two}">{items}</ol>'


# ── a scene to search and count ──

_BANDS = {  # from the top; a thing goes to the band of its picture's spot
    "pond": ("sky", "ground", "water"),
    "sea": ("sky", "water", "ground"),
    "garden": ("sky", "ground"),
    "forest": ("sky", "ground"),
    "farm": ("sky", "ground"),
    "snow": ("sky", "ground"),
    "sky": ("sky",),
    "space": ("sky",),
    "table": ("ground",),
}
_FLIPS = {"animals", "birds", "sea", "bugs", "stages"}
_TURNS = {"butterfly", "bee", "fly", "ladybug", "beetle", "fish", "tropical-fish", "star", "leaf"}


def _scatter(sizes: list[float], area: tuple[float, float, float, float], chance: Any) -> list:
    """The middle of a square of each size inside ``area`` (x, y, width, height), spread about
    with no two touching. Each goes to the emptiest of a few dozen random spots; when one finds no
    room, all start again a little smaller. Returns (x, y, size) in the order given."""
    x0, y0, wide, high = area
    scale = 1.0
    while True:
        done: dict[int, tuple[float, float, float]] = {}
        for i in sorted(range(len(sizes)), key=lambda i: -sizes[i]):
            size = min(sizes[i] * scale, wide, high)
            best, most = None, 0.0
            for _ in range(60):
                x = x0 + size / 2 + chance.random() * (wide - size)
                y = y0 + size / 2 + chance.random() * (high - size)
                room = min(
                    (
                        max(abs(x - a), abs(y - b)) - (size + other) / 2
                        for a, b, other in done.values()
                    ),
                    default=1.0,
                )
                if room > most:
                    best, most = (x, y, size), room
            if best is None:
                break
            done[i] = best
        else:
            return [done[i] for i in range(len(sizes))]
        scale *= 0.94


def scene_layout(
    d: Any, height: float
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[float]]:
    """Where everything in a scene goes: the pictures, a few spots for scenery, and the lines
    between bands. Every picture keeps a square to itself, so each can be counted."""
    chance = kp.rng(d.place, d.title, [(t.picture, t.count) for t in d.things], round(height))
    counted = kp.countable([(t.name, t.picture) for t in d.things])
    extras = [
        p
        for p in map(art.find, d.also)
        if p and not any(kp.spoils(t.name, c, p) for t, c in zip(d.things, counted, strict=True))
    ]
    extras = list(dict.fromkeys(extras))
    bands = _BANDS[d.place]
    holds: dict[str, list[tuple[Any, str, bool]]] = {b: [] for b in bands}

    def band_of(picture: Any) -> str:
        spot = picture.spot if picture else "ground"
        return spot if spot in holds else ("ground" if "ground" in holds else bands[0])

    for thing, picture in zip(d.things, counted, strict=True):
        holds[band_of(picture)] += [(picture, thing.name, True)] * thing.count
    for picture in extras:
        holds[band_of(picture)].append((picture, picture.name, False))

    share = {b: len(items) + 1.8 for b, items in holds.items()}
    # Every band gets a least height, whatever the scene's; the rest goes by what is in each.
    floor = {b: 48.0 if holds[b] else 36.0 for b in bands}
    rest, total = max(0.0, height - sum(floor.values())), sum(share.values())
    placed, spare, edges, top = [], [], [], 0.0
    for n, band in enumerate(bands):
        tall = floor[band] + rest * share[band] / total
        if n:
            edges.append(top)
        pad_top, pad_end = (11 if n else 7), (11 if n < len(bands) - 1 else 7)
        area = (9.0, top + pad_top, W - 18.0, tall - pad_top - pad_end)
        top += tall
        items = holds[band]
        each = min(124.0, math.sqrt(area[2] * area[3] / (len(items) + 1)) * 0.92)
        sizes = [each * chance.uniform(0.82, 1) * (1 if c else 0.85) for _p, _n, c in items]
        marks = 4 if len(items) < 14 else 2
        spots = _scatter(sizes + [34.0] * marks, area, chance)
        for (picture, name, counts), (x, y, size) in zip(items, spots, strict=False):
            placed.append(
                {
                    "picture": picture,
                    "name": name,
                    "counted": counts,
                    "size": size,
                    "x": x - size / 2,
                    "y": y - size / 2,
                    "flip": bool(picture and picture.category in _FLIPS and chance.random() < 0.5),
                    "turn": (chance.uniform(-12, 12) if picture and picture.id in _TURNS else 0),
                }
            )
        spare += [{"band": band, "x": x, "y": y} for x, y, _size in spots[len(items) :]]
    return placed, spare, edges


def _wave(y: float, chance: Any, flat: bool = False) -> str:
    """The line between two bands; straight where waves are counted."""
    if flat:
        return f'<path d="M2 {y:.1f}H{W - 2}" stroke="{INK}" stroke-width="2.4"/>'
    a, b = chance.uniform(4, 7), chance.uniform(4, 7)
    return (
        f'<path d="M2 {y:.1f}C{W * 0.12:.0f} {y - a:.1f} {W * 0.2:.0f} {y + b:.1f} {W * 0.36:.0f} '
        f"{y:.1f}S{W * 0.6:.0f} {y - a:.1f} {W * 0.72:.0f} {y:.1f}S{W * 0.9:.0f} {y + b:.1f} "
        f'{W - 2} {y - 2:.1f}" fill="none" stroke="{INK}" stroke-width="2.4"/>'
    )


def _taken(d: Any) -> set[str]:
    """Every name for the things a scene counts."""
    out: set[str] = set()
    for t, picture in zip(
        d.things, kp.countable([(t.name, t.picture) for t in d.things]), strict=True
    ):
        out |= art.names(t.name) | (art.counts_as(picture) if picture else set())
    return out


# What each bit of scenery could be taken for. It is left out when one of these is counted.
_LOOKS_LIKE = {
    "waves": {"wave", "water", "worm", "snake"},
    "clouds": {"cloud"},
    "grass": {"grass", "plant", "leaf", "wheat", "feather"},
    "specks": {"snowflake", "snow", "rock", "stone", "shell", "seed", "drop", "bug", "dot"},
    "dots": {"star", "planet", "moon", "dot", "rock", "meteor", "satellite"},
}


def _mark(place: str, band: str, x: float, y: float, taken: set[str]) -> str:
    """A small grey bit of scenery, or nothing where it could be taken for a thing to count."""
    if place == "space":
        looks = "dots"
    elif band == "water":
        looks = "waves"
    elif band == "sky":
        looks = "clouds"
    else:
        looks = "grass" if place in ("garden", "forest", "farm", "pond") else "specks"
    if _LOOKS_LIKE[looks] & taken:
        return ""
    if place == "space":
        return f'<circle cx="{x:.0f}" cy="{y:.0f}" r="2.4" fill="{INK}"/>'
    if band == "water":
        d = f"M{x - 18:.0f} {y:.0f}q9-8 18 0t18 0"
    elif band == "sky":
        d = f"M{x - 15:.0f} {y + 6:.0f}h28a7 7 0 0 0-5-12a9 9 0 0 0-16-1a7 7 0 0 0-7 13Z"
    elif place in ("garden", "forest", "farm", "pond"):
        d = f"M{x - 9:.0f} {y + 7:.0f}q0-8-4-13M{x:.0f} {y + 7:.0f}v-16M{x + 9:.0f} {y + 7:.0f}q0-8 4-13"
    elif place in ("snow", "sea"):
        d = f"M{x - 12:.0f} {y:.0f}h.1M{x:.0f} {y + 8:.0f}h.1M{x + 12:.0f} {y - 2:.0f}h.1"
    else:
        return ""
    return f'<path d="{d}" fill="none" stroke="{FAINT}" stroke-width="2.2" stroke-linecap="round"/>'


def scene_count(data: dict[str, Any], primary: str, tint: str, room: float) -> str:
    d = kp.SceneCountData.model_validate(data)
    asks = [
        {"prompt": d.words(q), "short": q.ask != "own" and len(d.words(q)) < 58}
        for q in d.questions
    ]
    row, foot = 44, 26
    graph = len(d.things) * row + foot
    high = min(430.0, max(250.0, room - graph - _questions_height(asks) - 14))
    placed, spare, edges = scene_layout(d, high)
    chance, taken = kp.rng("scenery", d.title), _taken(d)
    body = _box(1.5, 1.5, W - 3, high - 3)
    body += "".join(_wave(y, chance, "wave" in taken) for y in edges)
    body += "".join(_mark(d.place, s["band"], s["x"], s["y"], taken) for s in spare)
    for p in placed:
        how = {"flip": p["flip"], "turn": p["turn"]} if p["picture"] else {}
        body += _picture(p["picture"], p["name"], p["x"], p["y"], p["size"], **how)

    across = min(10, max(6, max(t.count for t in d.things) + 1))
    left, top = 196, high + 14
    cell = (W - 2 - left) / across
    for r, (thing, picture) in enumerate(
        zip(d.things, kp.countable([(t.name, t.picture) for t in d.things]), strict=True)
    ):
        y = top + r * row
        body += _picture(picture, thing.name, 4, y + 2, row - 4)
        size = _fit(thing.name, 18, left - 62)
        body += _text(54, y + row / 2 + 6, thing.name, size, at="start")
        body += "".join(
            f'<rect x="{left + c * cell:.1f}" y="{y:.1f}" width="{cell:.1f}" height="{row}" '
            'fill="#fff" stroke="#333" stroke-width="1.8"/>'
            for c in range(across)
        )
    for c in range(across):
        y = top + len(d.things) * row + 20
        body += _text(left + (c + 0.5) * cell, y, str(c + 1), 17, bold=True, fill=primary)
    names = ", ".join(t.name for t in d.things)
    label = f"A {d.place} scene to search for {names}, and a graph to color"
    return _svg(top + graph, body, label) + _questions(asks, primary)


# ── stages to name ──


def _arrow(x: float, y: float, degrees: float, primary: str, scale: float = 1) -> str:
    return (
        f'<g transform="translate({x:.1f} {y:.1f}) rotate({degrees:.1f}) scale({scale:g})">'
        f'<path d="M-22 5Q0-7 20 3M9-6L21 4L7 11" fill="none" stroke="{primary}" '
        'stroke-width="4.4" stroke-linecap="round" stroke-linejoin="round"/></g>'
    )


def _stage(
    n: int, stage: Any, picture: Any, cx: float, top: float, size: float, primary: str
) -> str:
    half = max(74.0, size * 0.55)
    base = top + size + 30
    if picture:
        shown = _picture(
            picture, stage.name, cx - size / 2, top, size, label=f"picture {n}: {picture.name}"
        )
    else:  # its word would give the answer away: the child draws it, from the word box
        look = 'fill="#fff" stroke="#777" stroke-width="2.4" stroke-dasharray="7 6"'
        shown = _box(cx - size / 2 + 6, top + 6, size - 12, size - 12, 12, look)
        shown += _text(cx, top + size / 2 + 6, "Draw it here", min(17, size / 7), fill="#555")
    return (
        shown
        + _text(cx - half, base - 2, str(n), 21, bold=True, fill=primary)
        + _rule(cx - half + 14, base, cx + half)
    )


def _cycle(d: Any, pictures: list[Any], high: float, primary: str, tint: str) -> str:
    n = len(d.stages)
    size = {3: 176, 4: 158, 5: 146, 6: 128}[n]
    size = min(size, (high - (90 if n < 5 else 100)) / (2.45 if n < 5 else 3.05))
    tall = size + 40
    cx, cy = W / 2, high / 2
    rx, ry = W / 2 - max(74.0, size * 0.55) - 14, (high - tall) / 2
    if n == 3:  # the lower two stand at half height below the middle: use the whole height
        ry, cy = (high - tall) / 1.5, tall / 2 + (high - tall) / 1.5
    body = ""
    at = [-math.pi / 2 + i * 2 * math.pi / n for i in range(n)]
    for i, (stage, picture) in enumerate(zip(d.stages, pictures, strict=True)):
        x, y = cx + rx * math.cos(at[i]), cy + ry * math.sin(at[i])
        body += _stage(i + 1, stage, picture, x, y - tall / 2, size, primary)
        mid = at[i] + math.pi / n
        ax, ay = cx + rx * 0.98 * math.cos(mid), cy + ry * 0.98 * math.sin(mid)
        if n == 5 and i in (1, 3):  # these two stand right under a stage's line
            ay += 9
        lean = math.degrees(math.atan2(ry * math.cos(mid), -rx * math.sin(mid)))
        body += _arrow(ax, ay, lean, primary)
    words = kp.mixed([s.name for s in d.stages], d.title)
    line = 25
    wide = min(214.0, max(150.0, max(text_width(w, 18) for w in words) + 30))
    deep = 42 + line * n
    # In the middle of the free space: between the top picture's line and the lowest pictures.
    mid_y = cy + (0 if n % 2 == 0 else size * 0.06)
    if n == 3:
        mid_y = tall + 14 + deep / 2
    body += _box(cx - wide / 2, mid_y - deep / 2, wide, deep, 14, f'fill="{tint}"')
    body += _text(cx, mid_y - deep / 2 + 25, "Word box", 16, bold=True, fill=primary)
    for i, word in enumerate(words):
        y = mid_y - deep / 2 + 25 + line * (i + 1)
        body += _text(cx, y, word, _fit(word, 18, wide - 16))
    return body


def _in_line(
    d: Any, pictures: list[Any], high: float, primary: str, tint: str
) -> tuple[str, float]:
    n = len(d.stages)
    cols = 2 if n == 4 else 3
    rows = math.ceil(n / cols)
    box, box_high = _word_box(kp.mixed([s.name for s in d.stages], d.title), 0, primary, tint)
    row = min(290.0, (high - box_high - (34 if d.shape == "cycle" else 12)) / rows)
    cell = W / cols
    size = min(row - 50, cell - 76, 210)
    body, top = box, box_high + 12
    for i, (stage, picture) in enumerate(zip(d.stages, pictures, strict=True)):
        r, c = divmod(i, cols)
        in_row = cols if r < rows - 1 else n - cols * r
        shift = (cols - in_row) * cell / 2 if n == 5 else 0
        cx = (c + 0.5) * cell + shift
        y = top + r * row + 4
        body += _stage(i + 1, stage, picture, cx, y, size, primary)
        if c < in_row - 1:
            body += _arrow(cx + cell / 2, y + size / 2, 0, primary)
    if d.shape == "cycle":
        body += _text(W - 8, high - 4, "After the last picture, start again at 1.", 17, at="end")
    return body, top + rows * row


def picture_stages(data: dict[str, Any], primary: str, tint: str, room: float) -> str:
    d = kp.PictureStagesData.model_validate(data)
    asks = [q.model_dump() for q in d.questions]
    pictures = kp.settle([s.picture for s in d.stages])
    high = max(330.0, min(660.0, room - _questions_height(asks) - 6))
    if d.shape == "cycle" and high >= {3: 430, 4: 470, 5: 485, 6: 570}[len(d.stages)]:
        body = _cycle(d, pictures, high, primary, tint)
    else:
        body, used = _in_line(d, pictures, high, primary, tint)
        high = high if d.shape == "cycle" else used
    kind = "in a circle" if d.shape == "cycle" else "in order"
    return _svg(high, body, f"{len(d.stages)} stages to name, {kind}") + _questions(asks, primary)


# ── count, draw lines, trace ──


def _group(picture: Any, name: str, count: int, x: float, y: float, w: float, h: float) -> str:
    """``count`` pictures in rows of at most five, centred, as big as the space allows."""
    options = range(1, count + 1) if count <= 5 else [5]  # fives are easy to count on from
    cols = max(options, key=lambda c: min(w / c, h / math.ceil(count / c)))
    rows = math.ceil(count / cols)
    size = min(w / cols, h / rows, 104)
    out = ""
    for i in range(count):
        r, c = divmod(i, cols)
        in_row = cols if r < rows - 1 else count - cols * r
        left = x + (w - in_row * size) / 2
        above = y + (h - rows * size) / 2
        out += _picture(picture, name, left + c * size + 2, above + r * size + 2, size - 4)
    return out


def _count_part(part: Any, high: float, primary: str, tint: str) -> str:
    gap, wide, body = 14, (W - 14) / 2, ""
    rows = math.ceil(len(part.groups) / 2)
    tall = (high - gap * (rows - 1)) / rows
    pictures = [kp.countable([(g.name, g.picture)])[0] for g in part.groups]
    for i, (g, picture) in enumerate(zip(part.groups, pictures, strict=True)):
        r, c = divmod(i, 2)
        x, y = c * (wide + gap), r * (tall + gap)
        body += _box(x + 1.5, y + 1.5, wide - 3, tall - 3)
        body += _group(picture, g.name, g.count, x + 12, y + 9, wide - 104, tall - 18)
        side = min(70.0, tall - 26)
        look = f'fill="#fff" stroke="{primary}" stroke-width="2.6" stroke-dasharray="7 6"'
        body += _box(x + wide - 82, y + (tall - side - 8) / 2, 68, side + 8, 10, look)
    return body


def _named(picture: Any, name: str, cx: float, top: float, size: float, text: float = 16) -> str:
    # Drawings leave about a tenth of their square empty at the foot; a big one shows it.
    under = top + size * (0.93 if size > 150 else 1) + text * 0.95
    return _picture(picture, name, cx - size / 2, top, size) + (
        _text(cx, under, name, text) if picture else ""
    )


def _link_part(part: Any, high: float, primary: str, tint: str) -> str:
    around = list(part.around)
    kp.rng(part.say, len(around)).shuffle(around)
    pictures = kp.settle([c.picture for c in around])
    left = math.ceil(len(around) / 2)
    body = ""
    for _side, cx, n, start in (("l", 118, left, 0), ("r", W - 118, len(around) - left, left)):
        cell = high / n
        size = min(cell - 28, 112)
        for i in range(n):
            k = start + i
            body += _named(pictures[k], around[k].name, cx, i * cell + (cell - size - 22) / 2, size)
    big = min(high - 30, 236)
    return body + _named(
        art.find(part.middle.picture), part.middle.name, W / 2, (high - big - 24) / 2, big, 18
    )


def _pairs_part(part: Any, high: float, primary: str, tint: str) -> str:
    left = [p.left for p in part.pairs]
    right = kp.mixed([p.right for p in part.pairs], part.say)
    cell = high / len(left)
    size = min(cell - 26, 118)
    body = ""
    for column, cx, dot in ((left, 130, 238), (right, W - 130, W - 238)):
        for i, (item, picture) in enumerate(
            zip(column, kp.settle([p.picture for p in column]), strict=True)
        ):
            top = i * cell + (cell - size - 20) / 2
            body += _named(picture, item.name, cx, top, size)
            body += f'<circle cx="{dot}" cy="{top + size / 2:.1f}" r="4.500" fill="{primary}"/>'
    return body


def _trace_columns(n: int) -> int:
    return {2: 2, 4: 4, 7: 4, 8: 4}.get(n, 3)


def _trace_part(part: Any, high: float, primary: str, tint: str) -> str:
    cols = _trace_columns(len(part.words))
    rows = math.ceil(len(part.words) / cols)
    cell, tall = W / cols, high / rows
    write = tall >= 175  # room for a line to write the word again
    longest = max((w.word for w in part.words), key=len)
    size = min(_fit(longest, 54, cell - 22), tall * 0.36)
    outline = ' stroke="#777" stroke-width="2.4" paint-order="stroke"'  # hides inner overlaps
    body = ""
    for i, w in enumerate(part.words):
        r, c = divmod(i, cols)
        in_row = cols if r < rows - 1 else len(part.words) - cols * r
        cx = (c + 0.5) * cell + (cols - in_row) * cell / 2
        y = r * tall
        art_size = min(tall - size * 1.25 - (46 if write else 4), cell - 40, 130)
        body += _text(cx, y + size, w.word, size, fill="#fff", extra=outline)
        body += _picture(art.find(w.picture), w.word, cx - art_size / 2, y + size * 1.25, art_size)
        if write:
            body += _rule(cx - cell / 2 + 18, y + tall - 12, cx + cell / 2 - 18)
    return body


_PARTS = {  # how to draw each part, its share of the page, and the most it can use
    "count": (_count_part, lambda p: math.ceil(len(p.groups) / 2), 190),
    "link": (_link_part, lambda p: 1.15 * max(2, math.ceil(len(p.around) / 2)) - 0.3, 175),
    "pairs": (_pairs_part, lambda p: 0.85 * len(p.pairs), 175),
    "trace": (
        _trace_part,
        lambda p: 1.15 * math.ceil(len(p.words) / _trace_columns(len(p.words))),
        215,
    ),
}


def picture_practice(data: dict[str, Any], primary: str, tint: str, room: float) -> str:
    d = kp.PicturePracticeData.model_validate(data)
    heads = sum(20 + 24 * math.ceil(len(p.say) / 72) for p in d.parts)
    shares = [_PARTS[p.do][1](p) for p in d.parts]
    unit = (room - heads - 8) / sum(shares)
    out = ""
    for part, share in zip(d.parts, shares, strict=True):
        draw, _share, most = _PARTS[part.do]
        high = share * min(unit, most)
        out += f'<div class="pp-say">{_h(part.say)}</div>'
        out += _svg(high, draw(part, high, primary, tint), part.say)
    return out


# ── the Moon's phases ──


def moon_spots(d: Any, cx: float, cy: float, orbit: float) -> list[tuple[int, float, float]]:
    """(phase, x, y) of each Moon. The Sun is to the right, so new Moon is the rightmost, and the
    Moon goes round counterclockwise, as seen from above the North Pole."""
    out = []
    for phase in d.phases:
        turn = math.radians(45 * phase)
        out.append((phase, cx + orbit * math.cos(turn), cy - orbit * math.sin(turn)))
    return out


def moon_phases(data: dict[str, Any], primary: str, tint: str, room: float) -> str:
    d = kp.MoonPhasesData.model_validate(data)
    asks = [q.model_dump() for q in d.questions]
    rows = d.moons // 4
    r, small = (50, 31) if d.moons == 4 else (35, 24)
    cell = 2 * r + (40 if d.moons == 4 else 34)
    words = kp.mixed([PHASES[p] for p in d.phases], d.title)
    _b, box_high = _word_box(words, 0, primary, tint)
    say = "Shade the part that looks dark from the northern half of Earth. Then name the phase."
    rest = 46 + 14 + rows * cell + 12 + box_high + _questions_height(asks)
    air = 36 if d.moons == 8 else 0  # the fullest page there is: leave it some white
    high = min(410.0, max(260.0, room - rest - air))

    cx, cy, orbit = 282.0, high / 2, high / 2 - small - 34
    small = min(small, int(orbit * 0.31))  # neighbors, and Earth's name, stay clear of the Moons
    body = _box(1.5, 1.5, W - 3, high - 3)
    body += (
        f'<circle cx="{cx}" cy="{cy}" r="{orbit:.1f}" fill="none" stroke="#8a94a3" '
        'stroke-width="2.6" stroke-dasharray="4 9" stroke-linecap="round"/>'
    )
    globe = min(120.0, orbit * 1.02) if d.moons == 4 else min(112.0, orbit * 0.9)
    if d.moons == 4:  # the Moon below Earth starts under Earth's name
        globe = min(globe, 2 * (orbit - small - 20))
    known = art.pictures()
    body += art.use(known["earth"], cx - globe / 2, cy - globe / 2 - 6, globe)
    body += _text(cx, cy + globe / 2 + 8, "Earth", 15)
    for i, (_phase, x, y) in enumerate(moon_spots(d, cx, cy, orbit)):
        body += (
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{small}" fill="#fff" stroke="{INK}" stroke-width="2.6"/>'
            f'<path d="{shadow_path(x, y, small, 2)}" fill="#475569" stroke="{INK}" stroke-width="2.6"/>'
        )
        out = (orbit + small + 15) / orbit
        body += _text(
            cx + (x - cx) * out, cy + (y - cy) * out + 8, "ABCDEFGH"[i], 22, bold=True, fill=primary
        )
    for turn in (22.5, 202.5) if d.moons == 8 else (45, 225):  # which way the Moon goes round
        a = math.radians(turn)
        x, y = cx + orbit * math.cos(a), cy - orbit * math.sin(a)
        body += (
            f'<path d="M-6-7L5 0L-6 7" transform="translate({x:.1f} {y:.1f}) rotate({-90 - turn:g})" '
            'fill="none" stroke="#5b6675" stroke-width="3" stroke-linecap="round" '
            'stroke-linejoin="round"/>'
        )
    body += art.use(known["sun"], W - 156, cy - 78, 148) + _text(W - 82, cy + 88, "Sun", 15)
    for dy in (-62, 0, 62):
        body += (
            f'<path d="M{W - 166} {cy + dy:.1f}h-58m13-9l-13 9 13 9" fill="none" stroke="#c2660a" '
            'stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>'
        )
    body += _text(W - 195, cy - 82, "sunlight", 15)
    for x, y, s in ((34, 0.14, 4), (100, 0.09, 2.5), (520, 0.1, 3), (668, 0.12, 3.5), (30, 0.7, 2.5),
                    (470, 0.8, 3), (560, 0.74, 2.5), (74, 0.84, 3)):  # fmt: skip
        body += f'<circle cx="{x}" cy="{high * y:.0f}" r="{s}" fill="{INK}"/>'
    body += art.use(known["rocket"], 26, high * 0.22, 64, label=None)
    body += _text(
        W - 14,
        high - 14,
        "Seen from above the North Pole. Not to scale.",
        13,
        at="end",
        fill="#444",
    )

    top, lower = 6.0, ""
    for i, _phase in enumerate(d.phases):
        row, col = divmod(i, 4)
        x, y = col * W / 4 + W / 8, top + row * cell + r + 2
        lower += (
            f'<circle cx="{x}" cy="{y:.1f}" r="{r}" fill="#fff" stroke="{INK}" stroke-width="2.6"/>'
        )
        lower += _text(col * W / 4 + 14, y - r + 18, "ABCDEFGH"[i], 21, bold=True, fill=primary)
        lower += _rule(col * W / 4 + 14, y + r + cell - 2 * r - 11, (col + 1) * W / 4 - 14)
    top += rows * cell + 8
    box, box_high = _word_box(words, top, primary, tint)
    label = f"Earth, the Sun on the right, and the Moon at {d.moons} places on its orbit"
    return (
        _svg(high, body, label)
        + f'<div class="pp-say">{_h(say)}</div>'
        + _svg(top + box_high, lower + box, f"{d.moons} empty Moons to shade and name")
        + _questions(asks, primary)
    )


PAGES = {
    "sceneCountWorksheet": scene_count,
    "pictureStagesWorksheet": picture_stages,
    "picturePracticeWorksheet": picture_practice,
    "moonPhasesWorksheet": moon_phases,
}
DEFAULT_INSTRUCTIONS = {
    "sceneCountWorksheet": "Find each kind of thing. Color one box for each one you count.",
    "pictureStagesWorksheet": "Name each stage with a word from the box.",
    "picturePracticeWorksheet": "",
    "moonPhasesWorksheet": "The Sun lights half of the Moon. Pretend you stand on Earth and look up.",
}
