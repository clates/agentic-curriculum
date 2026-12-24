"""Draw the pictures OpenMoji doesn't have (``index.json`` entries without a ``code``).

    venv/bin/python scripts/draw_art.py

Same line as OpenMoji: a 72 x 72 grid, 2-wide black strokes, round ends. Each drawing is a list of
shapes with the colour they take in the colour version; in the outline version every colour is
white, so a shape in front still hides what is behind it and the child has something to color.
These drawings mix with OpenMoji's on the page and carry the same licence (CC BY-SA 4.0).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from weekdoc.art.moon import PHASES, shadow_path  # noqa: E402

ART = ROOT / "src" / "weekdoc" / "art"
GROUP = 'fill="none" stroke="#000" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'
GREEN, OLIVE, BROWN, TAN = "#5C9E31", "#B1CC33", "#A57939", "#E0BB95"
YELLOW, RED, GREY, BLUE, ORANGE = "#FCEA2B", "#EA5A47", "#D0CFCE", "#92D3F5", "#F1B31C"
SOIL = "#A57939"


def P(d: str, fill: str = "none") -> str:
    return f'<path d="{d}"' + (f' fill="{fill}"' if fill != "none" else "") + "/>"


def C(x: float, y: float, r: float, fill: str = "none") -> str:
    return (
        f'<circle cx="{x}" cy="{y}" r="{r}"' + (f' fill="{fill}"' if fill != "none" else "") + "/>"
    )


def dot(x: float, y: float, r: float) -> str:
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="#000" stroke="none"/>'


def limb(d: str, colour: str, width: float = 3) -> str:
    """A leg as a tube along ``d``: the outline, then the colour on top of it."""
    return (
        f'<path d="{d}" stroke-width="{width + 3.6:g}"/>'
        f'<path d="{d}" stroke="{colour}" stroke-width="{width:g}"/>'
    )


def eye(x: float, y: float, r: float = 3.2) -> str:
    return C(x, y, r, "#fff") + dot(x - 0.5, y, r * 0.45)


# ── a wood frog growing up, facing left ──
_TAIL = P("M33 25C43 18 57 24 68 35C58 46 45 52 33 47Z", OLIVE)
_TAIL += P("M39 33C48 32 57 33 62 35C56 38 48 39 39 39")
_HEAD = P("M6 36C6 26 14 21 24 21S41 27 41 36S34 51 24 51S6 46 6 36Z", GREEN)
_FACE = eye(16, 31) + P("M8 41C11 44 15 44 18 42")
TADPOLE = _TAIL + _HEAD + _FACE
_BACK_LEG = "M36 45C37 52 43 54 47 50C46 55 46 57 43 60M43 60H37M43 60L48 62"
BACK_LEGS = _TAIL + limb(_BACK_LEG, GREEN, 2.4) + _HEAD + _FACE

_F_TAIL = P("M46 41C54 41 61 45 68 53C60 55 52 55 45 53Z", OLIVE)
_F_BODY = P(
    "M8 34C8 29 12 26 17 26C18 19 27 19 28 26C39 28 49 35 52 46C53 52 48 54 42 54H27"
    "C20 54 17 49 16 43C11 42 8 38 8 34Z",
    GREEN,
)
FROGLET = (
    _F_TAIL
    + _F_BODY
    + eye(22.5, 26)
    + P("M9 37C13 40 19 40 24 36")
    + limb("M23 46C24 51 22 55 18 59M18 59H11M18 59L14 63", GREEN, 2.6)
    + P("M50 54C49 44 37 43 34 49C33 52 36 55 41 56Z", GREEN)
    + limb("M44 56L33 61M33 61H26M33 61L28 65", GREEN, 2.6)
)
FROG = (
    P(
        "M7 31C7 25 12 21 18 21C19 12 30 12 31 21C46 23 60 35 63 50C64 56 60 58 55 58H30"
        "C21 58 17 50 16 42C10 41 7 36 7 31Z",
        GREEN,
    )
    + eye(24.500, 20.500, 4)
    + P("M8 34C13 38 21 38 28 33")
    + P("M52 35C54 37 55 38 56 40M44 30L47 32")
    + limb("M24 47C25 53 23 57 19 62M19 62H11M19 62L14 66", GREEN, 3)
    + P("M59 48C56 38 42 37 39 46C37 52 42 57 49 58Z", GREEN)
    + limb("M51 58L37 63M37 63H29M37 63L31 67M51 58C55 59 59 58 60 55", GREEN, 3)
)
# ── a hen and her chick, facing left like the frogs ──
HEN = (
    limb("M30 55V65M30 65H23M30 65L34 67", ORANGE, 2)
    + limb("M46 55V65M46 65H39M46 65L50 67", ORANGE, 2)
    + P("M14 13C12 8 16 5 18 8C19 3 25 3 25 8C29 5 32 9 28 14Z", RED)
    + P("M13 23C9 25 9 32 13 33C17 32 17 26 16 23Z", RED)
    + P("M12 17L4 21L12 24Z", YELLOW)
    + P(
        "M12 21C11 14 16 10 21 10C28 10 31 15 31 21C31 28 36 31 43 30C50 29 53 22 55 15"
        "C58 17 59 20 59 22C62 21 64 23 64 25C67 26 68 29 67 32C68 46 58 58 40 58"
        "C24 58 15 49 16 37C16 31 13 27 12 21Z",
        TAN,
    )
    + P("M29 40C33 36 41 37 47 38C52 38 55 36 57 34C57 46 50 51 42 51C34 51 29 47 29 40Z", BROWN)
    + P("M38 45C42 46 46 45 49 42")
    + eye(20, 18, 2.600)
)
CHICK = (
    limb("M31 57V65M31 65H24M31 65L35 67", ORANGE, 1.8)
    + limb("M46 57V65M46 65H39M46 65L50 67", ORANGE, 1.8)
    + P("M14 26L6 30L14 33Z", ORANGE)
    + P(
        "M14 28C13 18 20 12 28 12C37 12 43 18 43 26C43 30 45 32 49 33C53 34 57 32 61 29"
        "C63 45 54 59 38 59C25 59 17 51 19 41C16 38 14 33 14 28Z",
        YELLOW,
    )
    + P("M26 12C25 8 27 6 29 5M29 12C30 9 32 7 35 7")
    + P("M33 42C38 38 46 40 51 41C49 50 36 53 33 42Z", ORANGE)
    + eye(23, 25, 3)
)
_EGG = [(24, 21), (41, 18), (15, 36), (32, 34), (49, 33), (24, 51), (41, 50), (57, 47)]
FROG_EGGS = "".join(C(x, y, 9.600, BLUE) + dot(x, y, 3) for x, y in _EGG)

# ── a butterfly growing up ──
_LEAF = P("M7 58C5 30 25 12 65 10C66 46 44 66 7 58Z", OLIVE) + P("M3 63C18 48 34 35 52 23")
BUTTERFLY_EGGS = _LEAF + "".join(
    f'<ellipse cx="{x}" cy="{y}" rx="3.600" ry="4.800" fill="{YELLOW}"/>'
    for x, y in [(37, 45), (46, 42), (42, 52)]
)
CHRYSALIS = (
    P("M6 13C22 8 48 16 66 9")
    + P("M36 12V17")
    + P("M36 17C46 19 49 27 48 36C47 47 42 57 36 64C30 57 25 47 24 36C23 27 26 19 36 17Z", OLIVE)
    + P("M26 27C32 31 40 31 46 27M24 34C31 38 41 38 48 34")
    + P("M27 47C30 43 35 41 36 46C37 41 42 43 45 47M36 46V58")
)

# ── a seed growing ──
_SOIL = P("M4 46C14 43 24 47 34 45S56 44 68 46")


def bean(x: float, y: float) -> str:
    """A kidney bean on its side, with the scar where it joined the pod."""
    return P(
        f"M{x - 11} {y}c0-6 6-8 10-5c2 1.500 3 1.500 5 0c4-3 9 0 8 5.500c-1 6-7 7.500-12 7.500S{x - 11} {y + 6} {x - 11} {y}Z",
        TAN,
    ) + P(f"M{x - 1} {y - 1}c1 1 2.500 1 3.500 0")


SEED = _SOIL + bean(35, 57)
SEED_ROOT = _SOIL + P("M36 58C38 63 34 65 36 70") + bean(35, 54)
_ROOTS = P("M36 45V66M36 51C31 53 30 57 25 59M36 54C41 55 43 59 48 60M36 60C33 62 32 64 31 67")


def leaf(x: float, y: float, side: int, size: float = 1) -> str:
    a = side * size
    return P(
        f"M{x} {y}c{4 * a:g} {-9 * size:g} {13 * a:g} {-10 * size:g} {19 * a:g} {-7 * size:g}"
        f"c{-3 * a:g} {8 * size:g} {-11 * a:g} {11 * size:g} {-19 * a:g} {7 * size:g}Z",
        GREEN,
    )


SPROUT = _SOIL + _ROOTS + P("M36 45V28") + leaf(36, 28, 1) + leaf(36, 28, -1)
YOUNG_PLANT = (
    _SOIL
    + _ROOTS
    + P("M36 45V9")
    + leaf(36, 36, 1)
    + leaf(36, 31, -1)
    + leaf(36, 20, 1, 0.8)
    + leaf(36, 16, -1, 0.8)
)
_PETAL = "".join(
    f'<ellipse cx="36" cy="7.500" rx="3.400" ry="5" fill="{YELLOW}" transform="rotate({a} 36 15)"/>'
    for a in range(0, 360, 45)
)
FLOWER_PLANT = (
    _SOIL
    + _ROOTS
    + P("M36 45V20")
    + leaf(36, 41, 1, 0.9)
    + leaf(36, 36, -1, 0.9)
    + _PETAL
    + C(36, 15, 5, BROWN)
)
LEAF = P("M17 53C9 31 25 11 58 11C62 43 42 63 17 53Z", ORANGE) + P(
    "M9 62C20 47 32 35 47 23M29 39L28 27M29 39L41 41M21 48L19 38M21 48L33 51"
)
ACORN = (
    P("M18 32C18 48 27 58 36 64C45 58 54 48 54 32Z", TAN)
    + P("M13 32C13 20 24 15 36 15S59 20 59 32C59 34 57 35 55 35H17C15 35 13 34 13 32Z", BROWN)
    + P("M36 15C36 11 38 9 41 8M24 20L30 35M36 16V35M48 20L42 35M15 27H57")
)
CATTAILS = (
    P("M24 66V14M24 14V8M46 66V24M46 24V18M24 66C14 54 12 42 12 30C18 42 23 54 24 66Z", GREEN)
    + P("M46 66C46 52 52 42 61 34C60 48 55 58 46 66Z", GREEN)
    + '<rect x="20" y="14" width="8" height="20" rx="4" fill="#A57939"/>'
    + '<rect x="42" y="24" width="8" height="20" rx="4" fill="#A57939"/>'
)
LILY_PAD = P(
    "M36 40L56 30C64 33 68 38 68 43C68 53 54 59 36 59S4 53 4 43S18 27 36 27C41 27 44 27 47 28Z",
    GREEN,
) + P("M36 40L14 35M36 40L16 50M36 40L38 54M36 40L58 46")

# ── homes, tools and a truck ──
BARN = (
    P("M10 62V32L19 18L36 9L53 18L62 32V62Z", RED)
    + P("M6 34L17 17L36 7L55 17L66 34", "none")
    + '<rect x="25" y="40" width="22" height="22" fill="#fff"/>'
    + P("M25 40L47 62M47 40L25 62M36 40V62")
    + '<rect x="30" y="21" width="12" height="11" fill="#A57939"/>'
)
BEEHIVE = (
    P(
        "M14 62C8 60 8 52 13 50C8 47 10 40 16 39C13 35 16 29 21 29C20 24 25 19 29 20C29 12 43 12 43 20"
        "C47 19 52 24 51 29C56 29 59 35 56 39C62 40 64 47 59 50C64 52 64 60 58 62Z",
        ORANGE,
    )
    + P("M13 50H26M46 50H59M16 39H56M21 29H51M29 20H43")
    + P("M28 62V54C28 44 44 44 44 54V62Z", "#6A462F")
)
BIRDHOUSE = (
    P("M33 56H39V68H33Z", BROWN)
    + P("M18 28V56H54V28L36 12Z", TAN)
    + P("M10 33L36 8L62 33L58 37L36 16L14 37Z", RED)
    + C(36, 35, 6.500, "#3F3F3F")
    + P("M36 48V52M31 50H41")
)
WATERING_CAN = (
    P("M46 34C60 22 66 40 48 52", "none")
    + P("M22 52L7 26L12 23L26 38Z", BLUE)
    + P("M4 27L13 20L15 23L6 30Z", BLUE)
    + P("M22 28H48L51 62H21Z", BLUE)
    + P("M26 28C26 14 44 14 44 28")
)
FOOD_TRUCK = (
    P("M4 20H48V56H4Z", RED)
    + P("M48 30H57L66 42V56H48Z", RED)
    + P("M52 34H56L61 42H52Z", BLUE)
    + '<rect x="10" y="31" width="29" height="13" fill="#fff"/>'
    + P(
        "M7 24H42L45 32C43 35 39 35 38 32C37 35 32 35 31 32C30 35 25 35 24.500 32C24 35 19 35 18 32"
        "C17 35 12 35 11 32C10 35 6 35 4 32Z",
        YELLOW,
    )
    + P("M16 24L18 32M24.500 24V32M33 24L31 32")
    + P("M8 46H41")
    + C(17, 57, 6, "#9B9B9A")
    + C(54, 57, 6, "#9B9B9A")
    + dot(17, 57, 1.800)
    + dot(54, 57, 1.800)
)

DRAWN = {
    "frog-eggs": FROG_EGGS,
    "tadpole": TADPOLE,
    "tadpole-back-legs": BACK_LEGS,
    "froglet": FROGLET,
    "frog": FROG,
    "hen": HEN,
    "chick": CHICK,
    "butterfly-eggs": BUTTERFLY_EGGS,
    "chrysalis": CHRYSALIS,
    "seed": SEED,
    "seed-with-root": SEED_ROOT,
    "sprout": SPROUT,
    "young-plant": YOUNG_PLANT,
    "flowering-plant": FLOWER_PLANT,
    "leaf": LEAF,
    "acorn": ACORN,
    "cattails": CATTAILS,
    "lily-pad": LILY_PAD,
    "barn": BARN,
    "beehive": BEEHIVE,
    "birdhouse": BIRDHOUSE,
    "watering-can": WATERING_CAN,
    "food-truck": FOOD_TRUCK,
}
MOON_DARK = "#3F3F3F"


def moon(phase: int) -> str:
    shade = shadow_path(36, 36, 27, phase)
    dark = f'<path d="{shade}" fill="{MOON_DARK}"/>' if shade else ""
    return C(36, 36, 27, "#FFF3B0") + dark


DRAWN |= {"moon-" + n.replace(" moon", "").replace(" ", "-"): moon(i) for i, n in enumerate(PHASES)}
KEPT_DARK = {"#000", "#fff", MOON_DARK}


def outline(shapes: str) -> str:
    return re.sub(
        r'(fill|stroke)="(#[0-9A-Fa-f]{3,6})"',
        lambda m: m.group() if m.group(2) in KEPT_DARK else f'{m.group(1)}="#fff"',
        shapes,
    )


def main() -> int:
    index = json.loads((ART / "index.json").read_text(encoding="utf-8"))
    ours = {e["id"] for e in index["pictures"] if "code" not in e}
    if ours != set(DRAWN):
        raise SystemExit(f"index and drawings differ: {sorted(ours ^ set(DRAWN))}")
    for name, shapes in DRAWN.items():
        for folder, body in (("outline", outline(shapes)), ("color", shapes)):
            (ART / folder / f"{name}.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 72 72">'
                f"<g {GROUP}>{body}</g></svg>\n",
                encoding="utf-8",
            )
    print(f"{len(DRAWN)} drawings written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
