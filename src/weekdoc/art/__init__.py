"""The picture library: about 350 drawings a week may print, each in outline and in color.

A week names a picture by its id ("frog"); it never holds a drawing. ``index.json`` lists them
(id, plain name, search words, category, and a note where a drawing could mislead). The drawings
are files in ``outline/`` and ``color/``, cleaned by ``scripts/build_art_library.py`` or drawn by
``scripts/draw_art.py``. Licence and credit: ``NOTICE.md``.

Printing. A page refers to a drawing with ``use()`` or ``image()``; ``definitions()`` then puts
each drawing used into the document once, however often it is printed.

A name that isn't in the library never stops a week: ``find()`` gives the closest match, and where
there is none the page prints the thing's word on a card instead.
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
_TYPO_CUTOFF = 0.86  # "buterfly" finds "butterfly"; "boat" does not find "goat"


@dataclass(frozen=True)
class Picture:
    id: str
    name: str  # what it shows, in plain words: also its text alternative
    category: str
    words: tuple[str, ...] = ()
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
            **{k: v for k, v in e.items() if k != "code"},
        )
        for e in raw
    }


def _slug(text: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", text.casefold()))


def _forms(slug: str) -> list[str]:
    """``slug``, then its likely singulars ("flies": "fly", "foxes": "fox", "ducks": "duck")."""
    out = [slug]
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
    """The picture called ``text``: by id, by name or search word, by its last word ("red apple"),
    then by spelling. None when nothing is close."""
    slug = _slug(text)
    known = _by_word()
    tries = [*_forms(slug), *(_forms(slug.rsplit("-", 1)[-1]) if "-" in slug else [])]
    for t in tries:
        if t in known:
            return pictures()[known[t]]
    close = difflib.get_close_matches(slug, list(known), n=1, cutoff=_TYPO_CUTOFF)
    return pictures()[known[close[0]]] if close and len(slug) > 4 else None


def menu() -> str:
    """Every id by category, one line each, for the author's prompt."""
    lines: dict[str, list[str]] = {}
    for p in pictures().values():
        lines.setdefault(p.category, []).append(f"{p.id} ({p.menu})" if p.menu else p.id)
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
