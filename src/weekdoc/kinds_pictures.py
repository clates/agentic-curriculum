"""Picture pages: scene to count, stages to name, counting, lines and tracing, Moon phases.

The author gives data and picture names (``weekdoc.art``), never a position, a size or a drawing;
``picture_pages.py`` lays every page out, the same way each time. What the data settles (a count,
a stage's name, a phase) is computed here, so the page, the answer key, the teacher guide and
the fact auditor's text all come from one place.
"""

from __future__ import annotations

import random
import zlib
from collections import Counter
from typing import Annotated, Any, Iterator, Literal, Union

from pydantic import Discriminator, Field, StringConstraints, Tag, model_validator

from . import art
from .art.moon import PHASES
from .kinds import PICTURE_FIELDS, ItemRef, KindData, PictureName, register
from .kinds_classification import _unique
from .kinds_comprehension import Text

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=28)]
Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]

MAX_IN_SCENE = 28


def rng(*seed: Any) -> random.Random:
    """The same page always comes out the same: chance is seeded by the page's own data."""
    return random.Random(zlib.crc32(repr(seed).encode()))


def mixed(items: list[Any], *seed: Any) -> list[Any]:
    """``items`` in another order, none in its old place where that can be done."""
    if len(items) < 2:
        return list(items)
    chance, order = rng(*seed, len(items)), list(range(len(items)))
    for _ in range(50):
        chance.shuffle(order)
        if all(i != n for i, n in enumerate(order)):
            break
    return [items[n] for n in order]


def settle(names: list[str]) -> list[art.Picture | None]:
    """The picture for each name on a page where they must be told apart. A name that is not an
    id takes the closest match, unless that drawing is on the page already (or one too like it):
    then None, and the page prints the thing's word."""
    known = art.pictures()
    exact = [known.get(n) for n in names]
    taken = {t for p in exact if p for t in (p.id, p.alike) if t}
    out: list[art.Picture | None] = []
    for name, picture in zip(names, exact, strict=True):
        if picture is None:
            picture = art.find(name)
            if picture and {picture.id, picture.alike} & taken:
                picture = None
            if picture:
                taken |= {t for t in (picture.id, picture.alike) if t}
        out.append(picture)
    return out


def spoils(name: str, picture: art.Picture | None, other: art.Picture) -> bool:
    """Whether a child counting ``name`` (drawn as ``picture``) could rightly count ``other``
    too: an owl among the birds, a nest of eggs among the eggs, or a drawing that looks alike."""
    asked = art.names(name)
    if picture:
        if other.id == picture.id or (other.alike and other.alike == picture.alike):
            return True
        asked = asked | {picture.id}
        if not art.familiar(name):  # go by what the drawing is instead
            asked |= {"-".join(k.split()) for k in picture.kinds}
    return bool(asked & art.counts_as(other))


def countable(things: list[tuple[str, str]]) -> list[art.Picture | None]:
    """The picture to draw for each counted (name, picture name), so that the number of things
    on the page is the number in the key. A drawing that shows several things, or that belongs
    among another of the counted things, gives way to a card with the word."""
    found = [p if p and not p.several else None for p in settle([p for _n, p in things])]
    for i, (name, _p) in enumerate(things):
        for j, other in enumerate(found):
            if i != j and other and spoils(name, found[i], other):
                found[j] = None
    return found


def _listed(words: list[str]) -> str:
    return " and ".join([", ".join(words[:-1]), words[-1]] if len(words) > 2 else words)


# ── sceneCountWorksheet ─────────────────────────────────────────────────────

Place = Literal["pond", "garden", "forest", "farm", "sea", "sky", "snow", "space", "table"]


class SceneThing(KindData):
    picture: PictureName
    name: Name = Field(description="plural, as in the graph: frogs")
    count: Annotated[int, Field(ge=1, le=9)]


class SceneQuestion(KindData):
    """Everything but "own" is worded and answered by code from the counts."""

    ask: Literal["most", "fewest", "how_many_more", "how_many_in_all", "own"]
    of: Annotated[list[Name], Field(max_length=5)] = Field(
        default_factory=list, description="names; two for how_many_more"
    )
    prompt: Line | None = Field(default=None, description='only for "own"')


class SceneCountData(KindData):
    title: Text
    instructions: Text | None = None
    place: Place
    things: Annotated[list[SceneThing], Field(min_length=2, max_length=5)]
    also: Annotated[list[PictureName], Field(max_length=4)] = Field(
        default_factory=list, description="other pictures in the scene, not counted"
    )
    questions: Annotated[list[SceneQuestion], Field(min_length=1, max_length=3)]

    @model_validator(mode="after")
    def _checks(self) -> "SceneCountData":
        _unique([t.name for t in self.things], "names of things")
        if sum(t.count for t in self.things) > MAX_IN_SCENE:
            raise ValueError(f"a scene holds at most {MAX_IN_SCENE} things in all")
        counts = self.counts
        for q in self.questions:
            _unique(q.of, "names in of")
            unknown = [n for n in q.of if n.casefold() not in counts]
            if unknown:
                raise ValueError(f"question about {unknown}, which is not one of the things")
            if (q.ask == "own") != (q.prompt is not None):
                raise ValueError('give prompt for "own" questions and only for them')
            if q.ask == "how_many_more" and len(q.of) != 2:
                raise ValueError("how_many_more compares two things: name both in of")
            if q.ask in ("most", "fewest"):
                target = (max if q.ask == "most" else min)(counts.values())
                if list(counts.values()).count(target) > 1:
                    raise ValueError(f"two things tie for {q.ask}; change a count")
        return self

    @property
    def counts(self) -> dict[str, int]:
        return {t.name.casefold(): t.count for t in self.things}

    def _pair(self, q: SceneQuestion) -> list[str]:
        """The two names, the greater count first, so "how many more" has an answer."""
        return sorted(q.of, key=lambda n: -self.counts[n.casefold()])

    def words(self, q: SceneQuestion) -> str:
        if q.ask == "own":
            return q.prompt or ""
        if q.ask in ("most", "fewest"):
            return f"Which did you find the {q.ask} of?"
        if q.ask == "how_many_more":
            more, fewer = self._pair(q)
            return f"How many more {more} than {fewer}?"
        return (
            f"How many {_listed(q.of)} are there in all?"
            if q.of
            else ("How many things did you count in all?")
        )

    def answer(self, q: SceneQuestion) -> str | None:
        counts = self.counts
        if q.ask == "own":
            return None
        if q.ask in ("most", "fewest"):
            pick = max if q.ask == "most" else min
            return pick(self.things, key=lambda t: t.count).name
        if q.ask == "how_many_more":
            a, b = (counts[n.casefold()] for n in self._pair(q))
            return str(a - b)
        return str(sum(counts[n.casefold()] for n in q.of) if q.of else sum(counts.values()))


def _scene_items(d: SceneCountData) -> list[ItemRef]:
    return [
        *(ItemRef(f"things.{i}", f"How many {t.name}?") for i, t in enumerate(d.things)),
        *(ItemRef(f"questions.{i}", d.words(q)) for i, q in enumerate(d.questions)),
    ]


def _scene_answers(d: SceneCountData) -> dict[str, str]:
    out = {f"things.{i}": str(t.count) for i, t in enumerate(d.things)}
    for i, q in enumerate(d.questions):
        settled = d.answer(q)
        if settled is not None:
            out[f"questions.{i}"] = settled
    return out


register("sceneCountWorksheet", SceneCountData, _scene_items, compute=_scene_answers)


# ── pictureStagesWorksheet ──────────────────────────────────────────────────


class PictureQuestion(KindData):
    prompt: Line
    lines: Annotated[int, Field(ge=1, le=3)] = 1


class Stage(KindData):
    picture: PictureName
    name: Name = Field(description="the word the child writes")


class PictureStagesData(KindData):
    title: Text
    instructions: Text | None = None
    shape: Literal["cycle", "line"] = Field(description="cycle: the last stage leads to the first")
    stages: Annotated[list[Stage], Field(min_length=3, max_length=6)]
    questions: Annotated[list[PictureQuestion], Field(max_length=3)] = Field(default_factory=list)

    @model_validator(mode="after")
    def _checks(self) -> "PictureStagesData":
        _unique([s.name for s in self.stages], "stage names")
        return self


def _stage_items(d: PictureStagesData) -> list[ItemRef]:
    return [
        *(ItemRef(f"stages.{i}", f"Name picture {i + 1}") for i in range(len(d.stages))),
        *(ItemRef(f"questions.{i}", q.prompt) for i, q in enumerate(d.questions)),
    ]


register(
    "pictureStagesWorksheet",
    PictureStagesData,
    _stage_items,
    compute=lambda d: {f"stages.{i}": s.name for i, s in enumerate(d.stages)},
)


# ── picturePracticeWorksheet ────────────────────────────────────────────────


class Pictured(KindData):
    picture: PictureName
    name: Name


class CountGroup(KindData):
    picture: PictureName
    name: Name = Field(description="plural")
    count: Annotated[int, Field(ge=1, le=12)]


class CountPart(KindData):
    do: Literal["count"]
    say: Line
    groups: Annotated[list[CountGroup], Field(min_length=2, max_length=8)]


class Choice(Pictured):
    belongs: bool


class LinkPart(KindData):
    """One big picture in the middle; a line goes to each thing around it that belongs."""

    do: Literal["link"]
    say: Line
    middle: Pictured
    around: Annotated[list[Choice], Field(min_length=4, max_length=8)]

    @model_validator(mode="after")
    def _checks(self) -> "LinkPart":
        _unique([c.name for c in self.around], "names around the middle")
        if len({c.belongs for c in self.around}) != 2:
            raise ValueError("some things around the middle must belong and some must not")
        return self


class Pair(KindData):
    left: Pictured
    right: Pictured


class PairsPart(KindData):
    """Two columns; code mixes the right one."""

    do: Literal["pairs"]
    say: Line
    pairs: Annotated[list[Pair], Field(min_length=3, max_length=6)]

    @model_validator(mode="after")
    def _checks(self) -> "PairsPart":
        _unique([p.left.name for p in self.pairs], "left names")
        _unique([p.right.name for p in self.pairs], "right names")
        return self


class TraceWord(KindData):
    picture: PictureName
    word: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12)]


class TracePart(KindData):
    do: Literal["trace"]
    say: Line
    words: Annotated[list[TraceWord], Field(min_length=2, max_length=8)]

    @model_validator(mode="after")
    def _checks(self) -> "TracePart":
        _unique([w.word for w in self.words], "words")
        return self


def _do(v: Any) -> str | None:
    raw = v.get("do") if isinstance(v, dict) else getattr(v, "do", None)
    return raw if isinstance(raw, str) else None


Part = Annotated[
    Union[
        Annotated[CountPart, Tag("count")],
        Annotated[LinkPart, Tag("link")],
        Annotated[PairsPart, Tag("pairs")],
        Annotated[TracePart, Tag("trace")],
    ],
    Discriminator(_do),
]


class PicturePracticeData(KindData):
    title: Text
    instructions: Text | None = None
    parts: Annotated[list[Part], Field(min_length=1, max_length=3)]


def _practice_items(d: PicturePracticeData) -> list[ItemRef]:
    out = []
    for i, part in enumerate(d.parts):
        if isinstance(part, CountPart):
            out += [
                ItemRef(f"parts.{i}.groups.{j}", f"How many {g.name}?")
                for j, g in enumerate(part.groups)
            ]
        elif isinstance(part, LinkPart):
            out.append(ItemRef(f"parts.{i}.around", part.say))
        elif isinstance(part, PairsPart):
            out += [ItemRef(f"parts.{i}.pairs.{j}", p.left.name) for j, p in enumerate(part.pairs)]
    return out


def _practice_answers(d: PicturePracticeData) -> dict[str, str]:
    out: dict[str, str] = {}
    for i, part in enumerate(d.parts):
        if isinstance(part, CountPart):
            out |= {f"parts.{i}.groups.{j}": str(g.count) for j, g in enumerate(part.groups)}
        elif isinstance(part, LinkPart):
            out[f"parts.{i}.around"] = _listed([c.name for c in part.around if c.belongs])
        elif isinstance(part, PairsPart):
            out |= {f"parts.{i}.pairs.{j}": p.right.name for j, p in enumerate(part.pairs)}
    return out


register(
    "picturePracticeWorksheet", PicturePracticeData, _practice_items, compute=_practice_answers
)


# ── moonPhasesWorksheet ─────────────────────────────────────────────────────


class MoonPhasesData(KindData):
    title: Text
    instructions: Text | None = None
    moons: Literal[4, 8] = Field(default=4, description="4 main phases, or all 8")
    questions: Annotated[list[PictureQuestion], Field(max_length=2)] = Field(default_factory=list)

    @property
    def phases(self) -> list[int]:
        """The phases shown, from new Moon round the orbit; A is the first."""
        return list(range(0, 8, 8 // self.moons))


SHADE = (
    "shade all of it",
    "shade all but a thin crescent on the right",
    "shade the left half",
    "shade a thin crescent on the left",
    "leave all of it light",
    "shade a thin crescent on the right",
    "shade the right half",
    "shade all but a thin crescent on the left",
)


def _moon_items(d: MoonPhasesData) -> list[ItemRef]:
    return [
        *(ItemRef(f"moons.{i}", f"Moon {'ABCDEFGH'[i]}") for i in range(d.moons)),
        *(ItemRef(f"questions.{i}", q.prompt) for i, q in enumerate(d.questions)),
    ]


register(
    "moonPhasesWorksheet",
    MoonPhasesData,
    _moon_items,
    compute=lambda d: {f"moons.{i}": f"{PHASES[p]}: {SHADE[p]}" for i, p in enumerate(d.phases)},
)


# ── what a page's pictures are, in words ────────────────────────────────────

PICTURE_KINDS = frozenset(
    {
        "sceneCountWorksheet",
        "pictureStagesWorksheet",
        "picturePracticeWorksheet",
        "moonPhasesWorksheet",
    }
)


def picture_names(value: Any) -> Iterator[str]:
    """Every picture name in a worksheet's data."""
    if isinstance(value, dict):
        for k, v in value.items():
            if k in PICTURE_FIELDS:
                yield from (n for n in (v if isinstance(v, list) else [v]) if n)
            else:
                yield from picture_names(v)
    elif isinstance(value, list):
        for v in value:
            yield from picture_names(v)


def told_apart(kind: str, data: dict[str, Any]) -> list[list[str]]:
    """The groups of pictures on a page the child has to tell from one another."""
    if kind == "sceneCountWorksheet":
        return [[t["picture"] for t in data["things"]]]
    if kind == "pictureStagesWorksheet":
        return [[s["picture"] for s in data["stages"]]]
    if kind == "picturePracticeWorksheet":
        out = []
        for part in data["parts"]:
            if part["do"] == "link":
                out.append([c["picture"] for c in part["around"]])
            elif part["do"] == "pairs":
                out += [[p[side]["picture"] for p in part["pairs"]] for side in ("left", "right")]
        return out
    return []


def too_alike(kind: str, data: dict[str, Any]) -> list[str]:
    """Pictures of the library used on one page that a child can't tell apart, as "a and b".
    Stages may look alike when they are meant to (a tadpole before and after it grows legs)."""
    known = art.pictures()
    clashes = []
    for group in told_apart(kind, data):
        ids = [n for n in group if n in known]
        clashes += [i for i, n in Counter(ids).items() if n > 1]
        if kind == "pictureStagesWorksheet":
            continue
        by_look: dict[str, list[str]] = {}
        for i in dict.fromkeys(ids):
            if known[i].alike:
                by_look.setdefault(known[i].alike, []).append(i)
        clashes += [_listed(same) for same in by_look.values() if len(same) > 1]
    return clashes


def miscounted(kind: str, data: dict[str, Any]) -> list[str]:
    """Why a page's counts would not match what is drawn, for pictures named by their ids."""
    known = art.pictures()
    if kind == "sceneCountWorksheet":
        groups = [[(t["name"], t["picture"]) for t in data["things"]]]
    elif kind == "picturePracticeWorksheet":
        groups = [
            [(g["name"], g["picture"])]
            for part in data["parts"]
            if part["do"] == "count"
            for g in part["groups"]
        ]
    elif kind == "pictographWorksheet":
        every = [data.get("picture"), *(r.get("picture") for r in data.get("rows", []))]
        groups = [[(p, p)] for p in dict.fromkeys(every) if p]
    else:
        return []
    out = []
    for group in groups:
        for _name, picture in group:
            if picture in known and known[picture].several:
                out.append(
                    f'"{picture}" shows several things in one drawing, so it can\'t be counted'
                )
        for i, (name, picture) in enumerate(group):
            for other_name, other in group[i + 1 :]:
                a, b = known.get(picture), known.get(other)
                if not a or not b or a.id == b.id or (a.alike and a.alike == b.alike):
                    continue  # too_alike says so
                if spoils(name, a, b) or spoils(other_name, b, a):
                    out.append(
                        f'a child could count "{other}" among the {name}, or "{picture}" among '
                        f"the {other_name}"
                    )
    return out


def picture_words(name: str) -> str:
    """What prints for a picture name, in words, for a reader who sees only text."""
    found = art.find(name)
    return f"a picture: {found.says}" if found else f'the word "{name}" on a card, no picture'


def page_in_words(kind: str, data: dict[str, Any]) -> str:
    """What code puts on a picture page beyond the data itself; "" for other kinds."""
    if kind == "sceneCountWorksheet":
        d = SceneCountData.model_validate(data)
        found = _listed([f"{t.count} {t.name}" for t in d.things])
        asks = " ".join(f"{i}. {d.words(q)}" for i, q in enumerate(d.questions, 1))
        return (
            f"The page draws one {d.place} scene holding exactly {found}, a graph with one box "
            f"to color for each, and these questions: {asks}"
        )
    if kind == "pictureStagesWorksheet":
        d2 = PictureStagesData.model_validate(data)
        order = ", then ".join(s.name for s in d2.stages)
        ends = (
            "an arrow goes from the last back to the first"
            if d2.shape == "cycle"
            else ("it stops at the last")
        )
        return (
            f"The page draws the stages in this order with an arrow from each to the next: "
            f"{order}; {ends}. The names stand mixed up in a word box."
        )
    if kind == "picturePracticeWorksheet":
        d3 = PicturePracticeData.model_validate(data)
        said = []
        for part in d3.parts:
            if isinstance(part, CountPart):
                said.append(
                    "groups to count: " + _listed([f"{g.count} {g.name}" for g in part.groups])
                )
            elif isinstance(part, LinkPart):
                yes = _listed([c.name for c in part.around if c.belongs])
                no = _listed([c.name for c in part.around if not c.belongs])
                said.append(f'"{part.say}" Right for {part.middle.name}: {yes}. Not right: {no}')
            elif isinstance(part, PairsPart):
                pairs = "; ".join(f"{p.left.name} with {p.right.name}" for p in part.pairs)
                said.append(f'"{part.say}" The right pairs: {pairs}')
            else:
                said.append("words to trace under their pictures")
        return "The page draws " + ". ".join(said) + "."
    if kind == "moonPhasesWorksheet":
        d4 = MoonPhasesData.model_validate(data)
        named = ", ".join(f"{'ABCDEFGH'[i]} is {PHASES[p]}" for i, p in enumerate(d4.phases))
        return (
            "The page draws Earth in the middle with the Moon at "
            f"{d4.moons} places on its orbit, seen from above the North Pole. The Sun is far off "
            "to the right, so the right half of every Moon is lit. A stands between Earth and the "
            f"Sun and the letters run counterclockwise: {named}. Below, the child shades each "
            "phase as seen from the Northern Hemisphere and names it from a word box."
        )
    return ""
