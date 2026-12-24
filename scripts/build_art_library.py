"""Clean downloaded OpenMoji drawings into the picture library (``src/weekdoc/art``).

    venv/bin/python -I scripts/build_art_library.py path/to/downloads

``downloads`` holds ``black/<CODE>.svg`` and ``color/<CODE>.svg`` from
``https://cdn.jsdelivr.net/npm/openmoji@16.0.0/{black,color}/svg/``, for every entry of
``index.json`` that has a ``code``. The files are treated as untrusted: nothing is copied. Each is
parsed, and a new file is written that holds only the shapes and attributes listed below, with
every value checked against a pattern. Anything else (a script, a link, a style, an image, a
document type) stops the run. Drawings without a ``code`` are our own (``drawn.py``).
"""

from __future__ import annotations

import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ART = Path(__file__).resolve().parents[1] / "src" / "weekdoc" / "art"
SVG = "{http://www.w3.org/2000/svg}"
MAX_BYTES = 120_000

_NUM = r"-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?"
_NUMBER = re.compile(rf"{_NUM}(?:px)?")
_NUMBERS = re.compile(rf"\s*{_NUM}(?:[\s,]*{_NUM})*\s*")
_PATH = re.compile(r"[MmLlHhVvCcSsQqTtAaZz0-9eE+\-.,\s]+")
_COLOUR = re.compile(r"none|#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?")
_TRANSFORM = re.compile(r"(?:\s*(?:matrix|translate|scale|rotate)\([-+0-9eE.,\s]+\)\s*,?)+")

SHAPES: dict[str, dict[str, re.Pattern[str]]] = {
    "path": {"d": _PATH},
    "circle": {"cx": _NUMBER, "cy": _NUMBER, "r": _NUMBER},
    "ellipse": {"cx": _NUMBER, "cy": _NUMBER, "rx": _NUMBER, "ry": _NUMBER},
    "rect": {k: _NUMBER for k in ("x", "y", "width", "height", "rx", "ry")},
    "line": {k: _NUMBER for k in ("x1", "y1", "x2", "y2")},
    "polyline": {"points": _NUMBERS},
    "polygon": {"points": _NUMBERS},
}
# Presentation attributes: pattern, SVG's own default, and the default the cleaned file sets on
# its one group (most line art shares it, so it is written once).
PAINT: dict[str, tuple[re.Pattern[str], str, str]] = {
    "fill": (_COLOUR, "#000", "none"),
    "stroke": (_COLOUR, "none", "#000"),
    "stroke-width": (_NUMBER, "1", "2"),
    "stroke-linecap": (re.compile("butt|round|square"), "butt", "round"),
    "stroke-linejoin": (re.compile("miter|round|bevel"), "miter", "round"),
    "fill-rule": (re.compile("nonzero|evenodd"), "nonzero", "nonzero"),
}
# Known, harmless and not needed.
DROPPED = {"id", "stroke-miterlimit", "paint-order", "version", "viewBox"}
GROUP = " ".join(f'{k}="{v[2]}"' for k, v in PAINT.items() if v[1] != v[2])


class Unsafe(ValueError):
    """The file holds something this script does not allow."""


def _round(value: str) -> str:
    """Two decimals are finer than a printer's dot. The fixed form keeps "1.999.5" two numbers."""
    return re.sub(r"\d*\.\d{3,}", lambda m: f"{float(m.group()):.2f}", value)


def _checked(tag: str, name: str, value: str, pattern: re.Pattern[str]) -> str:
    if not pattern.fullmatch(value):
        raise Unsafe(f"<{tag}> {name}={value[:40]!r}")
    if value in ("#000000", "#000"):
        return "#000"
    return _round(" ".join(value.split())).removesuffix("px")


def clean(raw: bytes) -> str:
    """The safe drawing in ``raw``, as one group of flat shapes. Raises Unsafe."""
    if len(raw) > MAX_BYTES:
        raise Unsafe("file too large")
    text = raw.decode("utf-8")
    if "<!DOCTYPE" in text or "<!ENTITY" in text or "<?xml-stylesheet" in text:
        raise Unsafe("document type, entity or stylesheet")
    root = ET.fromstring(text)
    if root.tag != f"{SVG}svg" or root.get("viewBox") != "0 0 72 72":
        raise Unsafe(f"not a 72 x 72 drawing: {root.tag} {root.get('viewBox')}")
    out: list[str] = []

    def walk(el: ET.Element, paint: dict[str, str], moves: str) -> None:
        if not isinstance(el.tag, str) or not el.tag.startswith(SVG):
            raise Unsafe(f"element {el.tag!r}")
        tag = el.tag[len(SVG) :]
        if tag not in SHAPES and tag not in ("g", "svg"):
            raise Unsafe(f"element <{tag}>")
        paint = dict(paint)
        shape: list[str] = []
        for name, value in el.attrib.items():
            if name in PAINT:
                paint[name] = _checked(tag, name, value, PAINT[name][0])
            elif name == "transform":
                moves = f"{moves} {_checked(tag, name, value, _TRANSFORM)}".strip()
            elif name in SHAPES.get(tag, {}):
                shape.append(f'{name}="{_checked(tag, name, value, SHAPES[tag][name])}"')
            elif name not in DROPPED:
                raise Unsafe(f"<{tag}> attribute {name!r}")
        if tag in SHAPES:
            if len(el):
                raise Unsafe(f"<{tag}> has children")
            if paint["fill"] != "none" or paint["stroke"] != "none":
                if moves:
                    shape.append(f'transform="{moves}"')
                keep = [k for k, v in paint.items() if v != PAINT[k][2]]
                if paint["stroke"] == "none":  # its stroke settings show nothing
                    keep = [k for k in keep if not k.startswith("stroke-")]
                out.append(
                    f"<{tag} {' '.join(shape + [f'{k}={chr(34)}{paint[k]}{chr(34)}' for k in keep])}/>"
                )
            return
        for child in el:
            walk(child, paint, moves)

    walk(root, {k: v[1] for k, v in PAINT.items()}, "")
    if not out:
        raise Unsafe("nothing to draw")
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 72 72">'
        f"<g {GROUP}>{''.join(out)}</g></svg>\n"
    )


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    index = json.loads((ART / "index.json").read_text(encoding="utf-8"))
    for source, folder in (("black", "outline"), ("color", "color")):
        (ART / folder).mkdir(exist_ok=True)
        for entry in index["pictures"]:
            if "code" in entry:
                raw = (Path(argv[0]) / source / f"{entry['code']}.svg").read_bytes()
                try:
                    svg = clean(raw)
                except (Unsafe, ET.ParseError) as exc:
                    raise SystemExit(f"{entry['id']} ({source} {entry['code']}): {exc}") from exc
                (ART / folder / f"{entry['id']}.svg").write_text(svg, encoding="utf-8")
    print(f"{sum('code' in e for e in index['pictures'])} drawings cleaned")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
