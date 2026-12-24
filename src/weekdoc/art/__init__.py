"""The picture library: about 350 drawings a week may print, each in outline and in color.

A week names a picture by its id ("frog"); it never holds a drawing. ``index.json`` lists them
(id, plain name, search words, category, and a note where a drawing could mislead). The drawings
are files in ``outline/`` and ``color/``, cleaned by ``scripts/build_art_library.py`` or drawn by
``scripts/draw_art.py``. Licence and credit: ``NOTICE.md``.

Printing. A page refers to a drawing with ``use()`` or ``image()``; ``definitions()`` then puts
each drawing used into the document once, however often it is printed.

A name that isn't in the library never stops a week: ``find()`` gives the closest match, and where
there is none the page prints the thing's word on a card instead. It is strict on purpose: a
word card is dull, but a lizard called a newt is wrong.

Counting. A drawing may show several things (``several``: two mittens), or be an example of
something with another name (``kinds``: an owl is a bird, a nest with eggs holds eggs).
``counts_as()`` and ``names()`` tell a page which drawings would spoil a count.
"""

from __future__ import annotations

import difflib
import html
import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

ART_DIR = Path(__file__).resolve().parent
CREDIT = (
    "Pictures: OpenMoji (openmoji.org) and drawings made to match, some changed. "
    "License: CC BY-SA 4.0."
)
# A slip of spelling is only looked for in long words ("buterfly"): short ones are too often a
# different word ("flour", "beard", "coast").
_TYPO_CUTOFF, _TYPO_LETTERS = 0.9, 8
# Words that may stand before a thing's name without making it another thing ("red apple", but not
# "sea star" or "guinea pig").
_PLAIN = frozenset(
    "red orange yellow green blue purple pink brown black white gray grey golden big large little "
    "small tiny tall short long old new young happy sleepy hungry wild real one a an the my".split()
)
_IRREGULAR = {
    "geese": "goose",
    "mice": "mouse",
    "people": "person",
    "children": "child",
    "teeth": "tooth",
    "feet": "foot",
    "knives": "knife",
    "men": "man",
    "women": "woman",
    "cacti": "cactus",
    "dice": "die",
}
# What everything in a category is, by any of these names.
_CATEGORY_KINDS = {
    # Their eyes, legs and so on can be counted too, beside a drawing of one eye or leg.
    "animals": ("animal", "eye", "ear", "nose", "leg", "foot"),
    "birds": ("animal", "bird", "eye", "leg", "foot"),
    "sea": ("animal", "sea animal", "sea creature", "eye"),
    "bugs": ("animal", "bug", "eye", "leg"),  # which of them are insects is in their kinds
    "plants": ("plant",),
    "food": ("food",),
    "tools": ("tool",),
    "vehicles": ("vehicle",),
    "people": ("person", "man", "woman", "eye", "ear", "nose", "mouth"),
    "places": ("place",),
}


@dataclass(frozen=True)
class Picture:
    id: str
    name: str  # what it shows, in plain words: also its text alternative
    category: str
    words: tuple[str, ...] = ()
    kinds: tuple[str, ...] = ()  # other things a child could rightly call it, or see in it
    several: bool = False  # shows more than one of what it is named for
    spot: str = "ground"  # where it goes in a scene: "sky", "ground" or "water"
    alike: str = ""  # drawings with the same value are too alike to tell apart on one page
    note: str = ""  # what it really shows, where that could mislead
    menu: str = ""  # the few words of that note the author's prompt carries

    @property
    def says(self) -> str:
        """The picture in words, for someone who can't see the page."""
        return f"{self.name}. {self.note}" if self.note else self.name


@cache
def pictures() -> dict[str, Picture]:
    raw = json.loads((ART_DIR / "index.json").read_text(encoding="utf-8"))["pictures"]
    return {
        e["id"]: Picture(
            words=tuple(e.pop("words", ())),
            kinds=tuple(e.pop("kinds", ())),
            **{k: v for k, v in e.items() if k != "code"},
        )
        for e in raw
    }


def _slug(text: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", text.casefold()))


def _forms(slug: str) -> list[str]:
    """``slug``, then its likely singulars ("flies": "fly", "foxes": "fox", "ducks": "duck")."""
    out = [slug]
    if slug in _IRREGULAR:
        out.append(_IRREGULAR[slug])
    for end, put in (("ies", "y"), ("ves", "f"), ("es", ""), ("s", "")):
        if slug.endswith(end) and len(slug) > len(end) + 2:
            out.append(slug[: -len(end)] + put)
    return out


@cache
def _by_word() -> dict[str, str]:
    """Slug of every name and search word -> id. An id always means itself."""
    out: dict[str, str] = {}
    for p in pictures().values():
        for word in (p.name, *p.words):
            out.setdefault(_slug(word), p.id)
    return {**out, **{i: i for i in pictures()}}


@cache
def find(text: str) -> Picture | None:
    """The picture called ``text``: by id, by name or search word, the same without a plain word
    before it ("red apple"), then by spelling. None when nothing is close enough to be true."""
    slug = _slug(text)
    known = _by_word()
    words = slug.split("-")
    while len(words) > 1 and words[0] in _PLAIN:
        words = words[1:]
    for t in [*_forms(slug), *_forms("-".join(words))]:
        if t in known:
            return pictures()[known[t]]
    if len(slug) < _TYPO_LETTERS:
        return None
    alike = [k for k in known if k[0] == slug[0]]
    close = difflib.get_close_matches(slug, alike, n=1, cutoff=_TYPO_CUTOFF)
    return pictures()[known[close[0]]] if close else None


def names(text: str) -> set[str]:
    """What a counted thing's name could mean, in the singular: all of it and its last word
    ("small birds": small-bird, bird). In "nests with eggs" that is the nests."""
    slug = re.split(r"-(?:with|of|on|in|from)-", _slug(text))[0]
    return {f for part in {slug, slug.rsplit("-", 1)[-1]} for f in _forms(part) if f}


@cache
def _familiar() -> frozenset[str]:
    return frozenset(n for p in pictures().values() for n in counts_as(p))


def familiar(name: str) -> bool:
    """Whether the library knows what a counted thing's name takes in ("guppies": no)."""
    return bool(names(name) & _familiar())


def counts_as(picture: Picture) -> set[str]:
    """Every name under which a child could count ``picture``."""
    own = (picture.id, picture.name, *picture.words, *picture.kinds)
    return {_slug(n) for n in (*own, *_CATEGORY_KINDS.get(picture.category, ()))}


def menu() -> str:
    """Every id by category, one line each, for the author's prompt."""
    lines: dict[str, list[str]] = {}
    for p in pictures().values():
        mark = "*" if p.several else ""
        lines.setdefault(p.category, []).append(p.id + mark + (f" ({p.menu})" if p.menu else ""))
    return "\n".join(f"{c}: {', '.join(ids)}" for c, ids in lines.items())


# ── on the page ──


@cache
def _shapes(picture_id: str, folder: str) -> str:
    svg = (ART_DIR / folder / f"{picture_id}.svg").read_text(encoding="utf-8").strip()
    return svg[svg.index(">") + 1 : svg.rindex("</svg>")]


def _n(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


def use(
    picture: Picture,
    x: float,
    y: float,
    size: float,
    *,
    color: bool = False,
    flip: bool = False,
    turn: float = 0,
    label: str | None = "",
) -> str:
    """``picture`` inside an <svg>, its square's top left corner at ``x``, ``y``. ``label`` is its
    text alternative: its name by default, None when it is only decoration."""
    ref = f"art-{picture.id}" + ("-c" if color else "")
    moves = []
    if turn:
        moves.append(f"rotate({_n(turn)} {_n(x + size / 2)} {_n(y + size / 2)})")
    if flip:
        moves.append(f"translate({_n(2 * x + size)} 0) scale(-1 1)")
    move = f' transform="{" ".join(moves)}"' if moves else ""
    says = (
        ' aria-hidden="true"'
        if label is None
        else f' role="img" aria-label="{html.escape(label or picture.name)}"'
    )
    return (
        f'<use href="#{ref}" x="{_n(x)}" y="{_n(y)}" width="{_n(size)}" height="{_n(size)}"'
        f"{move}{says}/>"
    )


def image(
    picture: Picture, size: float, *, color: bool = False, label: str | None = "", cls: str = ""
) -> str:
    """``picture`` on its own in the text, ``size`` CSS pixels square."""
    klass = f' class="{cls}"' if cls else ""
    return (
        f'<svg{klass} viewBox="0 0 72 72" width="{_n(size)}" height="{_n(size)}">'
        f"{use(picture, 0, 0, 72, color=color, label=label)}</svg>"
    )


@cache
def _ink() -> dict[str, list[float]]:
    return json.loads((ART_DIR / "ink.json").read_text(encoding="utf-8"))


def ink(picture: Picture) -> tuple[float, float, float, float]:
    """The part of its 72 by 72 square the outline fills: x, y, width, height. Measured by
    ``scripts/measure_art.py``."""
    x, y, wide, high = _ink().get(picture.id, (0, 0, 72, 72))
    return x, y, wide, high


def trimmed(picture: Picture, wide: float, high: float, *, cls: str = "") -> str:
    """``picture`` without its square's empty margin, as large as fits in ``wide`` by ``high`` CSS
    pixels and centred there."""
    klass = f' class="{cls}"' if cls else ""
    box = " ".join(_n(v) for v in ink(picture))
    return (
        f'<svg{klass} viewBox="{box}" width="{_n(wide)}" height="{_n(high)}">'
        f"{use(picture, 0, 0, 72)}</svg>"
    )


_REF = re.compile(r'href="#art-([a-z0-9-]+)"')


def uses_art(page: str) -> bool:
    return bool(_REF.search(page))


def definitions(pages: str) -> str:
    """The drawings ``pages`` refer to, each once, for the top of the document; "" for none."""
    out = []
    for ref in dict.fromkeys(_REF.findall(pages)):
        folder = "outline"
        name = ref
        if ref not in pictures():
            name, folder = ref.removesuffix("-c"), "color"
        out.append(f'<symbol id="art-{ref}" viewBox="0 0 72 72">{_shapes(name, folder)}</symbol>')
    if not out:
        return ""
    return (
        '<svg width="0" height="0" style="position:absolute" aria-hidden="true">'
        + "".join(out)
        + "</svg>"
    )
