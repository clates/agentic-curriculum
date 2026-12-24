"""Picture pages: the data they take, what code works out, and how they are laid out."""

from __future__ import annotations

import json
import math
import random
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

import picture_pages
from authoring.audit import reader_text
from authoring.gate import completeness_problems, picture_warnings
from tests.authoring_fixtures import STANDARDS, good_week
from weekdoc import WeekDoc, art, computed_answers, item_refs
from weekdoc.kinds import parse_data
from weekdoc.kinds_pictures import (
    MoonPhasesData,
    SceneCountData,
    countable,
    mixed,
    page_in_words,
    settle,
)
from weekdoc.render import render_packet, render_teacher_guide
from worksheet_html_renderer import render_worksheet_html

WEEKS = sorted((Path(__file__).parent / "fixtures/weekdoc/picture_weeks").glob("*.json"))
COLORS = ("#1d4ed8", "#e8effd")


def pic(picture: str, name: str = "", **more) -> dict:
    return {"picture": picture, "name": name or picture, **more}


CASES: dict[str, dict] = {
    "sceneCountWorksheet": {
        "title": "Count at Fern Pool",
        "place": "pond",
        "things": [
            pic("frog", "frogs", count=5),
            pic("tadpole", "tadpoles", count=6),
            pic("butterfly", "butterflies", count=3),
            pic("duck", "ducks", count=2),
        ],
        "also": ["lily-pad"],
        "questions": [
            {"ask": "most"},
            {"ask": "how_many_more", "of": ["ducks", "tadpoles"]},
            {"ask": "own", "prompt": "Which animals here can fly?"},
        ],
    },
    "pictureStagesWorksheet": {
        "title": "The Life of a Wood Frog",
        "shape": "cycle",
        "stages": [
            pic("frog-eggs", "eggs"),
            pic("tadpole"),
            pic("tadpole-back-legs", "tadpole with legs"),
            pic("froglet"),
            pic("frog"),
        ],
        "questions": [{"prompt": "Which legs grow first?"}],
    },
    "picturePracticeWorksheet": {
        "title": "What Does a Bird Need?",
        "parts": [
            {
                "do": "count",
                "say": "Count each group.",
                "groups": [pic("bird", "birds", count=3), pic("worm", "worms", count=5)],
            },
            {
                "do": "link",
                "say": "Draw a line from the bird to what it needs.",
                "middle": pic("bird"),
                "around": [
                    pic("worm", belongs=True),
                    pic("raindrop", "water", belongs=True),
                    pic("scissors", belongs=False),
                    pic("rocket", belongs=False),
                ],
            },
            {
                "do": "pairs",
                "say": "Match each animal to its home.",
                "pairs": [
                    {"left": pic("bird"), "right": pic("nest")},
                    {"left": pic("bee"), "right": pic("beehive", "hive")},
                    {"left": pic("spider"), "right": pic("spider-web", "web")},
                ],
            },
        ],
    },
    "moonPhasesWorksheet": {
        "title": "See the Moon From Earth",
        "moons": 8,
        "questions": [{"prompt": "Where do they line up?"}],
    },
}
TRACE = {
    "title": "Trace",
    "parts": [
        {
            "do": "trace",
            "say": "Say it. Trace it.",
            "words": [{"picture": "sun", "word": "sun"}, {"picture": "cat", "word": "cat"}],
        }
    ],
}


def draw(kind: str, data: dict, room: float = 730) -> str:
    return picture_pages.PAGES[kind](data, *COLORS, room)


def scene(**change) -> dict:
    return {**CASES["sceneCountWorksheet"], **change}


# ── what code works out ──


def test_counts_and_their_questions_are_answered_from_the_data():
    assert computed_answers("sceneCountWorksheet", scene()) == {
        "things.0": "5",
        "things.1": "6",
        "things.2": "3",
        "things.3": "2",
        "questions.0": "tadpoles",
        "questions.1": "4",
    }
    d = SceneCountData.model_validate(scene())
    assert d.words(d.questions[1]) == "How many more tadpoles than ducks?"  # greater count first
    every = scene(
        questions=[{"ask": "how_many_in_all"}, {"ask": "how_many_in_all", "of": ["frogs", "Ducks"]}]
    )
    got = computed_answers("sceneCountWorksheet", every)
    assert (got["questions.0"], got["questions.1"]) == ("16", "7")


@pytest.mark.parametrize(
    "change, why",
    [
        ({"questions": [{"ask": "how_many_more", "of": ["frogs"]}]}, "compares two"),
        ({"questions": [{"ask": "most", "of": ["newts"]}]}, "not one of the things"),
        ({"questions": [{"ask": "own"}]}, "give prompt"),
        ({"questions": [{"ask": "most", "prompt": "Which?"}]}, "give prompt"),
        ({"things": [pic("frog", "frogs", count=2), pic("duck", "ducks", count=2)]}, "tie"),
        ({"things": [pic("frog", "a", count=9), pic("duck", "b", count=9), pic("bee", "c", count=9), pic("fly", "d", count=8)]}, "at most"),
    ],
)  # fmt: skip
def test_a_scene_that_has_no_clear_answer_is_refused(change, why):
    data = scene(**{"questions": [{"ask": "most"}], **change})
    with pytest.raises(ValidationError, match=why):
        parse_data("sceneCountWorksheet", data)


def test_names_lines_and_groups_are_answered_from_the_data():
    stages = computed_answers("pictureStagesWorksheet", CASES["pictureStagesWorksheet"])
    assert stages["stages.2"] == "tadpole with legs" and "questions.0" not in stages
    assert computed_answers("picturePracticeWorksheet", CASES["picturePracticeWorksheet"]) == {
        "parts.0.groups.0": "3",
        "parts.0.groups.1": "5",
        "parts.1.around": "worm and water",
        "parts.2.pairs.0": "nest",
        "parts.2.pairs.1": "hive",
        "parts.2.pairs.2": "web",
    }
    assert item_refs("picturePracticeWorksheet", TRACE) == []


def _week(kind: str, data: dict, answers: list | None = None, **page) -> dict:
    w = good_week()
    w["days"][0]["worksheets"].append(
        {"id": "mon-9", "kind": kind, "data": data, "answers": answers or [], **page}
    )
    return w


def test_a_wrong_answer_to_a_computed_item_is_replaced_and_ones_own_are_kept():
    wrong = [
        {"item_ref": "things.0", "answer": "11"},
        {"item_ref": "questions.2", "answer": "Butterflies and ducks."},
    ]
    week = WeekDoc.model_validate(_week("sceneCountWorksheet", scene(), wrong))
    answers = {a.item_ref: a.answer for a in week.days[0].worksheets[-1].answers}
    assert answers["things.0"] == "5" and answers["questions.2"] == "Butterflies and ducks."
    assert completeness_problems(week, allowed_standards=set(STANDARDS)) == []
    again = WeekDoc.model_validate(week.model_dump(mode="json"))
    assert again == week


def test_the_gate_still_wants_an_answer_to_the_authors_own_question():
    week = WeekDoc.model_validate(_week("sceneCountWorksheet", scene()))
    problems = completeness_problems(week, allowed_standards=set(STANDARDS))
    assert len(problems) == 1 and "questions.2" in problems[0]


# ── the Moon ──


@pytest.mark.parametrize("moons", [4, 8])
def test_the_moon_goes_counterclockwise_from_new_moon_beside_the_sun(moons):
    d = MoonPhasesData.model_validate({"title": "Moon", "moons": moons})
    spots = picture_pages.moon_spots(d, 100, 100, 50)
    assert len(spots) == moons
    where = {phase: (x - 100, 100 - y) for phase, x, y in spots}  # y upwards
    assert where[0] == pytest.approx((50, 0))  # new: towards the Sun, on the right
    assert where[2] == pytest.approx((0, 50))  # first quarter: a quarter turn on
    assert where[4] == pytest.approx((-50, 0))  # full: behind Earth
    assert where[6] == pytest.approx((0, -50))
    for phase, (x, y) in where.items():
        assert math.degrees(math.atan2(y, x)) % 360 == pytest.approx(45 * phase)


def test_the_moon_key_says_which_side_to_shade():
    said = computed_answers("moonPhasesWorksheet", CASES["moonPhasesWorksheet"])
    assert said["moons.0"] == "new moon: shade all of it"
    assert said["moons.2"] == "first quarter: shade the left half"
    assert said["moons.4"] == "full moon: leave all of it light"
    assert said["moons.6"] == "third quarter: shade the right half"
    page = draw("moonPhasesWorksheet", CASES["moonPhasesWorksheet"])
    assert page.count('fill="#475569"') == 8  # every Moon on the orbit is half dark


# ── layout ──


def _scene_data(n: int, place: str) -> dict:
    kinds = ["butterfly", "fish", "cow", "frog", "zzz-unknown"][: 2 + n % 4]
    things = [pic(k, f"{k}s", count=1 + (n * 7 + i * 5) % 6) for i, k in enumerate(kinds)]
    return scene(title=f"Scene {n}", place=place, things=things, questions=[{"ask": "how_many_in_all"}], also=["sun", "tree", "lily-pad"])  # fmt: skip


@pytest.mark.parametrize("place", list(picture_pages._BANDS))
def test_everything_in_a_scene_can_be_counted(place):
    for n in range(12):
        d = SceneCountData.model_validate(_scene_data(n, place))
        for high in (250, 420):
            placed, _spare, edges = picture_pages.scene_layout(d, high)
            for t in d.things:
                assert sum(p["counted"] and p["name"] == t.name for p in placed) == t.count
            for i, a in enumerate(placed):
                assert a["size"] > 20
                assert 0 <= a["x"] and a["x"] + a["size"] <= picture_pages.W
                assert 0 <= a["y"] and a["y"] + a["size"] <= high
                assert all(not a["y"] < y < a["y"] + a["size"] for y in edges)
                for b in placed[i + 1 :]:
                    apart = max(abs(a["x"] + a["size"] / 2 - b["x"] - b["size"] / 2), abs(a["y"] + a["size"] / 2 - b["y"] - b["size"] / 2))  # fmt: skip
                    assert apart >= (a["size"] + b["size"]) / 2 - 1e-6


@pytest.mark.parametrize("kind", list(CASES))
def test_a_page_is_the_same_every_time_and_every_picture_has_words(kind):
    page = draw(kind, CASES[kind])
    assert page == draw(kind, CASES[kind])
    uses = re.findall(r"<use [^>]*>", page)
    assert uses
    for use in uses:
        assert 'aria-hidden="true"' in use or re.search(r'aria-label="[^"]+"', use)
    assert "NaN" not in page and "None" not in page


def test_the_scene_prints_as_many_of_each_as_the_key_says():
    page = draw("sceneCountWorksheet", scene())
    for t in scene()["things"]:  # one more stands beside the graph
        assert len(re.findall(rf'href="#art-{t["picture"]}"', page)) == t["count"] + 1


def test_extra_pictures_never_look_like_a_counted_one():
    page = draw("sceneCountWorksheet", scene(also=["frog-face", "duck", "goose", "cattails"]))
    assert "art-frog-face" not in page and "art-goose" not in page and "art-cattails" in page


def test_the_word_box_and_the_right_column_are_mixed():
    for n in range(3, 9):
        items = list(range(n))
        assert all(a != b for a, b in zip(mixed(items, "seed", n), items, strict=True))
        assert sorted(mixed(items, n)) == items


# ── names that are not in the library ──


def test_an_unknown_name_takes_the_closest_picture_or_prints_its_word():
    assert [p.id if p else None for p in settle(["sparrow", "gizmotron"])] == ["bird", None]
    # The closest match is on the page already, so it could not be told apart.
    assert settle(["bird", "sparrow"])[1] is None and settle(["sparrow", "wren"])[1] is None
    page = draw("sceneCountWorksheet", scene(things=[pic("bird", "birds", count=2), pic("sparrow", "sparrows", count=3)], questions=[{"ask": "most"}]))  # fmt: skip
    assert page.count(">sparrows</text>") == 3 + 2  # each card, and the graph's card and row


def test_a_stage_without_a_picture_never_shows_its_name():
    data = {**CASES["pictureStagesWorksheet"], "questions": []}
    data["stages"] = [*data["stages"][:4], pic("gizmotron", "metamorph")]
    for shape in ("cycle", "line"):
        page = draw("pictureStagesWorksheet", {**data, "shape": shape})
        assert page.count("metamorph") == 1  # in the word box only
        assert page.count("Draw it here") == 1


# ── the sheet always agrees with its key ──


def _shown_things(page: str, name: str, own: str) -> float:
    """How many ``name`` a child could count among the drawings and word cards of ``page``."""
    total = 0.0
    for ref in re.findall(r'<use href="#art-([a-z0-9-]+)"', page):
        drawn = art.pictures()[ref]
        if ref == own or art.names(name) & art.counts_as(drawn):
            total += 99 if drawn.several else 1
    return total + len(re.findall(rf"<text [^>]*>{re.escape(name)}</text>", page))


def test_random_scenes_and_groups_hold_as_many_things_as_the_key_says():
    known = list(art.pictures().values())
    chance = random.Random(7)
    kin = {k: [p for p in known if k in art.counts_as(p)] for k in ("tree", "bird", "egg", "cloud", "star", "leaf")}  # fmt: skip
    for n in range(400):
        pool = known if n % 2 else [*chance.choice(list(kin.values())), *chance.sample(known, 4)]
        picked = list({p.id: p for p in chance.sample(pool, min(len(pool), 8))}.values())
        things = [pic(p.id, f"{p.id.replace('-', ' ')}s", count=chance.randint(1, 5)) for p in picked[: chance.randint(2, 4)]]  # fmt: skip
        data = scene(
            title=f"Scene {n}",
            place=chance.choice(list(picture_pages._BANDS)),
            things=things,
            also=[p.id for p in picked[-3:]],
            questions=[{"ask": "how_many_in_all"}],
        )
        key = computed_answers("sceneCountWorksheet", data)
        for i, t in enumerate(things):
            drawn = _shown_things(_scene_only(data), t["name"], _own(data, i))
            assert drawn == int(key[f"things.{i}"]), (n, t, data["also"])
        groups = {"title": "G", "parts": [{"do": "count", "say": "Count.", "groups": things}]}
        page = draw("picturePracticeWorksheet", groups)
        for i, t in enumerate(things):
            box = page.split("stroke-dasharray")[i]
            own = countable([(t["name"], t["picture"])])[0]
            assert _shown_things(box, t["name"], own.id if own else "") == t["count"]


def _scene_only(data: dict) -> str:
    """The scene's drawing without the graph under it."""
    page = draw("sceneCountWorksheet", data)
    rows = len(data["things"])
    drawings = re.findall(r"<use [^>]*/>|<rect [^>]*/><text [^>]*>[^<\d]*</text>", page)
    return "".join(drawings[: len(drawings) - rows])


def _own(data: dict, i: int) -> str:
    own = countable([(t["name"], t["picture"]) for t in data["things"]])[i]
    return own.id if own else ""


@pytest.mark.parametrize(
    "place, thing, gone",
    [
        ("sky", pic("cloud", "clouds", count=3), "a7 7 0 0 0"),
        ("pond", pic("wave", "waves", count=3), "q9-8 18 0t18 0"),
        ("garden", pic("seedling", "seedlings", count=3), "q0-8-4-13"),
        ("space", pic("star", "stars", count=3), "<circle"),
        ("snow", pic("snowflake", "snowflakes", count=3), "h.1M"),
    ],
)
def test_scenery_never_looks_like_what_is_counted(place, thing, gone):
    ask = [{"ask": "most"}]
    with_it = scene(
        place=place, things=[thing, pic("key", "keys", count=1)], questions=ask, also=[]
    )
    without = scene(place=place, things=[pic("key", "keys", count=3), pic("cup-with-straw", "cups", count=1)], questions=ask, also=[])  # fmt: skip
    assert gone in draw("sceneCountWorksheet", without)
    assert gone not in draw("sceneCountWorksheet", with_it)


@pytest.mark.parametrize(
    "things, why",
    [
        ([pic("mittens", count=2), pic("key", "keys", count=3)], "several things"),
        ([pic("bird", "birds", count=2), pic("owl", "owls", count=3)], "among the birds"),
        ([pic("egg", "eggs", count=2), pic("nest-with-eggs", "nests", count=3)], "among the eggs"),
    ],
)
def test_a_count_that_would_not_match_the_drawings_goes_back(things, why):
    data = scene(things=things, questions=[{"ask": "most"}])
    week = WeekDoc.model_validate(_week("sceneCountWorksheet", data))
    problems = completeness_problems(week, allowed_standards=set(STANDARDS))
    assert len(problems) == 1 and why in problems[0]


def test_insects_and_spiders_can_be_counted_on_one_page():
    things = [pic("ant", "insects", count=4), pic("spider", "spiders", count=3)]
    data = scene(things=things, questions=[{"ask": "most"}], also=[])
    week = WeekDoc.model_validate(_week("sceneCountWorksheet", data))
    assert completeness_problems(week, allowed_standards=set(STANDARDS)) == []
    assert [p.id for p in countable([("insects", "ant"), ("spiders", "spider")])] == [
        "ant",
        "spider",
    ]


def test_an_unfamiliar_name_goes_by_what_its_picture_is():
    """ "Guppies" says nothing to the library, but the drawing is a fish, and so is the other."""
    from weekdoc.kinds_pictures import spoils

    known = art.pictures()
    assert spoils("guppies", known["fish"], known["tropical-fish"])
    assert not spoils("guppies", known["fish"], known["duck"])


def test_a_picture_graph_never_uses_a_drawing_of_several_things():
    data = {"title": "G", "rows": [{"label": "pairs", "symbols": 3, "picture": "socks"}], "questions": [{"prompt": "How many?"}]}  # fmt: skip
    answers = [{"item_ref": "questions.0", "answer": "3"}]
    week = WeekDoc.model_validate(_week("pictographWorksheet", data, answers))
    assert "socks" in completeness_problems(week, allowed_standards=set(STANDARDS))[0]
    assert "#art-socks" not in render_packet(week, "Zoe")


@pytest.mark.parametrize("place", list(picture_pages._BANDS))
def test_the_fullest_scene_fits_the_lowest_height_in_every_place(place):
    mixes = (
        ["fish", "crab", "jellyfish", "whale", "sun"],
        ["cloud", "kite", "bee", "airplane", "star"],
        ["cow", "pig", "goat", "zzz", "horse"],
    )
    for ids in mixes:
        things = [pic(k, f"{k}s", count=c) for k, c in zip(ids, (9, 9, 8, 1, 1), strict=True)]
        d = SceneCountData.model_validate(scene(place=place, things=things, questions=[{"ask": "how_many_in_all"}], also=["sun", "boat", "tree", "key"]))  # fmt: skip
        placed, _spare, _edges = picture_pages.scene_layout(d, 250)
        assert sum(p["counted"] for p in placed) == 28
        assert min(p["size"] for p in placed if p["counted"]) >= 18


def test_the_two_names_of_a_comparison_differ():
    with pytest.raises(ValidationError, match="names in of must be unique"):
        parse_data("sceneCountWorksheet", scene(questions=[{"ask": "how_many_in_all", "of": ["frogs", "Frogs"]}]))  # fmt: skip


def test_a_page_that_cannot_be_drawn_goes_back_to_the_author(monkeypatch):
    from authoring.page_check import check_pages

    def broken(*_args):
        raise ValueError("math domain error")

    data = scene(questions=[{"ask": "most"}])
    week = WeekDoc.model_validate(_week("sceneCountWorksheet", data))
    import weekdoc.render as render

    monkeypatch.setitem(render._r._RENDERERS, "sceneCountWorksheet", broken)
    problems = completeness_problems(week, allowed_standards=set(STANDARDS))
    assert len(problems) == 1 and "can't be drawn" in problems[0]
    report = check_pages(week, lambda html: [])
    assert [p.scope for p in report.located] == [0] and "mon-9" in report.problems[0]


# ── saving and editing ──


def test_a_week_without_pictures_is_saved_as_it_was_before_pictures():
    dumped = WeekDoc.model_validate(good_week()).model_dump(mode="json")
    assert '"picture"' not in json.dumps(dumped)
    assert '"picture"' not in WeekDoc.model_validate(good_week()).model_dump_json()
    w = _week("sceneCountWorksheet", scene(questions=[{"ask": "most"}]), picture="duck")
    assert WeekDoc.model_validate(w).model_dump()["days"][0]["worksheets"][-1]["picture"] == "duck"


def test_the_fact_check_cannot_edit_an_answer_code_works_out():
    from types import SimpleNamespace

    from authoring.text_edits import apply_edits

    week = WeekDoc.model_validate(_week("sceneCountWorksheet", scene(questions=[{"ask": "most"}])))
    at = "/days/0/worksheets/2"
    edits = [
        SimpleNamespace(finding=1, where=f"{at}/answers/0/answer", old="5", new="6"),
        SimpleNamespace(
            finding=1, where=f"{at}/data/things/0/name", old="frogs", new="green frogs"
        ),
    ]
    changed, out = apply_edits(week, edits)
    assert [e["before"] for e in out.done] == ["frogs"]
    assert len(out.refused) == 1 and "code works this answer out" in out.refused[0]["why"]
    assert changed.days[0].worksheets[2].answers[0].answer == "5"


def test_pictures_that_look_alike_are_marked():
    known = art.pictures()
    for a, b in (("fox", "wolf"), ("bear", "panda"), ("hen", "chick")):
        assert known[a].alike and known[a].alike == known[b].alike


def test_an_unknown_picture_never_fails_a_week_and_is_reported():
    data = scene(
        things=[pic("newt-o-saurus", "newts", count=2), pic("Frogs", "frogs", count=3)],
        questions=[{"ask": "most"}],
    )
    w = _week("sceneCountWorksheet", data, picture="gizmotron")
    w["picture"] = "wether"
    week = WeekDoc.model_validate(w)
    assert completeness_problems(week, allowed_standards=set(STANDARDS)) == []
    said = " ".join(picture_warnings(week))
    assert "“newt-o-saurus”" in said and "no picture is printed" in said
    assert "“Frogs”, which the library lacks; “frog” is printed" in said
    assert "“gizmotron”" in said
    render_packet(week, "Zoe")


def test_a_blank_or_overlong_extra_picture_never_fails_a_week():
    reading = {"title": "R", "passage": "Hi.", "picture": " ", "questions": [{"prompt": "Who?"}]}
    w = _week("readingWorksheet", reading, picture="")
    w["picture"] = "a very long description of a picture that nobody has ever drawn " * 3
    w["days"][0]["worksheets"][-1]["answers"] = [{"item_ref": "questions.0", "answer": "Me"}]
    week = WeekDoc.model_validate(w)
    assert week.days[0].worksheets[-1].picture is None and len(week.picture) <= 60
    assert completeness_problems(week, allowed_standards=set(STANDARDS)) == []
    assert "#art-" not in render_packet(week, "Zoe")


def test_pictures_too_alike_to_tell_apart_go_back_to_the_author():
    data = scene(things=[pic("duck", "ducks", count=2), pic("goose", "geese", count=3)], questions=[{"ask": "most"}])  # fmt: skip
    week = WeekDoc.model_validate(_week("sceneCountWorksheet", data))
    problems = completeness_problems(week, allowed_standards=set(STANDARDS))
    assert len(problems) == 1 and "duck and goose" in problems[0]
    # A life cycle shows the same animal changing, and that is the point.
    stages = _week("pictureStagesWorksheet", CASES["pictureStagesWorksheet"])
    stages["days"][0]["worksheets"][-1]["answers"] = [{"item_ref": "questions.0", "answer": "Back"}]
    week = WeekDoc.model_validate(stages)
    assert completeness_problems(week, allowed_standards=set(STANDARDS)) == []


def test_young_children_get_a_page_that_works_with_pictures_every_day():
    w = _week("picturePracticeWorksheet", CASES["picturePracticeWorksheet"])
    w["grade_band"] = "1"
    assert picture_warnings(WeekDoc.model_validate(w)) == [
        "No page works with pictures on Tuesday, Wednesday, Thursday, Friday"
    ]
    w["grade_band"] = "4"
    assert "Only 1 day(s)" in picture_warnings(WeekDoc.model_validate(w))[0]
    w["grade_band"] = "7"
    assert picture_warnings(WeekDoc.model_validate(w)) == []


# ── what the fact auditor and the parent read ──


def test_the_auditor_is_told_what_each_picture_and_page_shows():
    w = _week("moonPhasesWorksheet", CASES["moonPhasesWorksheet"], picture="telescope")
    w["picture"] = "meteor"
    text = reader_text(WeekDoc.model_validate(w).model_dump(mode="json"))
    assert "/picture: [a picture: meteor. A burning space rock with a streak. Not a comet.]" in text
    assert "/days/0/worksheets/2/picture: [a picture: telescope]" in text
    assert "C is first quarter" in text and "right half of every Moon is lit" in text
    text = reader_text(_week("sceneCountWorksheet", scene()))
    assert "5 frogs, 6 tadpoles, 3 butterflies and 2 ducks" in text
    assert "How many more tadpoles than ducks?" in text
    assert "things/0/picture: [a picture: frog. A grown frog sitting" in text
    text = page_in_words("picturePracticeWorksheet", CASES["picturePracticeWorksheet"])
    assert "Right for bird: worm and water. Not right: scissors and rocket" in text


def test_the_guide_carries_the_answers_code_worked_out_and_the_credit():
    week = WeekDoc.model_validate(_week("sceneCountWorksheet", scene()))
    guide = render_teacher_guide(week, "Zoe")
    assert "Answers for the picture pages" in guide
    assert "How many frogs? 5." in guide and "How many more tadpoles than ducks? 4." in guide
    packet = render_packet(week, "Zoe")
    assert packet.count("CC BY-SA 4.0") == guide.count("CC BY-SA 4.0") == 1
    assert packet.index("CC BY-SA 4.0") > packet.rindex('class="day-header')
    plain = WeekDoc.model_validate(good_week())
    for made in (render_packet(plain), render_teacher_guide(plain)):
        assert "CC BY-SA" not in made and "<symbol" not in made and "picture pages" not in made


# ── the page head ──


def test_the_head_shows_the_pages_picture_or_the_weeks():
    w = _week("sceneCountWorksheet", scene(questions=[{"ask": "most"}]), picture="duck")
    w["picture"] = "frog"
    html = render_packet(WeekDoc.model_validate(w), "Zoe")
    heads = re.findall(r'<div class="day-header.*?name-date-row', html, re.S)
    assert "#art-duck-c" in heads[2] and "roomy" in heads[2]
    assert all("#art-frog-c" in h for i, h in enumerate(heads) if i != 2)
    assert html.count('<symbol id="art-frog-c"') == 1  # stored once, printed on every sheet
    w["picture"] = "gizmotron"
    html = render_packet(WeekDoc.model_validate(w), "Zoe")
    assert html.count("day-header-pic") - html.count(".day-header-pic") == 1


# ── pictures on the older kinds ──


@pytest.mark.parametrize(
    "kind, data, shown",
    [
        ("matchingWorksheet", {"title": "M", "left_items": ["a dog", "a cat"], "right_items": ["x", "y"], "left_pictures": ["dog", "cat"]}, ["dog", "cat"]),
        ("matchingWorksheet", {"title": "M", "left_items": ["a dog", "a cat"], "right_items": ["x", "y"], "right_pictures": ["", "nowhere", "extra"]}, []),
        ("wordSortWorksheet", {"title": "S", "instructions": "Cut and glue.", "categories": ["A", "B"], "tiles": ["cow", "fish"], "tile_pictures": ["cow"]}, ["cow"]),
        ("sequencingWorksheet", {"title": "S", "activity_name": "Grow", "steps": [{"text": t, "correct_order": i, "picture": t} for i, t in enumerate(("seed", "sprout", "tree"), 1)]}, ["seed", "sprout", "tree"]),
        ("pictureSequenceWorksheet", {"title": "S", "steps": [{"picture": "egg", "text": "a"}, {"emoji": "🐣", "text": "b"}, {"picture": "hen", "text": "c"}]}, ["egg", "hen"]),
        ("pictographWorksheet", {"title": "G", "picture": "bird", "rows": [{"label": "small", "symbols": 3}, {"label": "owls", "symbols": 2, "picture": "owl"}], "questions": [{"prompt": "How many?"}]}, ["bird"] * 3 + ["owl"] * 2),
        ("readingWorksheet", {"title": "R", "passage": "Hi.", "picture": "frog", "questions": [{"prompt": "Who?"}]}, ["frog"]),
    ],
)  # fmt: skip
def test_older_kinds_print_their_pictures(kind, data, shown):
    from weekdoc.render import _render_worksheet

    parse_data(kind, data)
    page = _render_worksheet(kind, data, "Monday", "mon-1")
    assert re.findall(r'href="#art-([a-z-]+)"', page) == shown


def test_a_picture_card_needs_a_picture_or_an_emoji():
    steps = [{"text": t} for t in "abc"]
    with pytest.raises(ValidationError, match="picture or an emoji"):
        parse_data("pictureSequenceWorksheet", {"title": "S", "steps": steps})


# ── four hand-made weeks ──


@pytest.mark.parametrize("path", WEEKS, ids=lambda p: p.stem)
def test_the_demo_weeks_use_only_library_pictures_and_pass_the_picture_checks(path):
    week = WeekDoc.model_validate(json.loads(path.read_text()))
    assert picture_warnings(week) == []
    from authoring.gate import _worksheet_problems

    assert [
        p for d in week.days for ws in d.worksheets for p in _worksheet_problems(d.day, ws)
    ] == []
    html = render_packet(week, "Rosie")
    assert html == render_packet(week, "Rosie")
    assert len(html) < 200_000
    used = set(re.findall(r'href="#(art-[a-z0-9-]+)"', html))
    assert used == set(re.findall(r'<symbol id="(art-[a-z0-9-]+)"', html))
    assert set(art.pictures()) >= {u.removeprefix("art-").removesuffix("-c") for u in used}


@pytest.mark.parametrize("path", WEEKS, ids=lambda p: p.stem)
def test_every_sheet_of_the_demo_weeks_fits_one_letter_page(path):
    from authoring.page_check import check_pages, chromium_measurer

    measurer = chromium_measurer()
    if measurer is None:
        pytest.skip("Playwright with Chromium is not installed")
    week = WeekDoc.model_validate(json.loads(path.read_text()))
    report = check_pages(week, measurer)
    assert report.problems == [] and report.warnings == []


# ── pages that grow with the room they have ──

ANIMALS = ["dog", "cat", "cow", "pig", "bird", "bee", "fish", "frog", "owl", "ant", "bat", "deer"]
CARD = {
    "kind": "doingCard",
    "data": {"label": "Go and do", "text": "Find three round things at home. " * 6},
}
PARAGRAPH = (
    "Tap! A small brown bird lands on the feeder and looks at me with one bright eye. I hold very "
    "still. It picks a seed, cracks the shell and drops the pieces into the grass below. "
)


def _long_reading(words: int, warm_up: int, lines: int, picture: str = "bird") -> dict:
    """A reading page at the most the author is asked for."""
    said = (PARAGRAPH * 20).split()
    parts = [" ".join(said[i : min(i + 34, words)]) for i in range(0, words, 34)]
    left = [lines // 3 + (1 if k < lines % 3 else 0) for k in range(3)]
    ask = "What does the bird do after it lands, and how can you tell from the story?"
    out = {
        "title": "A Very Quiet Visit at the Feeder",
        "passage_title": "One Bright Eye",
        "instructions": " ".join(said[:warm_up]),
        "passage": "\n\n".join(parts),
        "questions": [{"prompt": ask, "response_lines": n} for n in left]
        + [{"prompt": "LET'S DISCUSS: " + ask, "response_lines": 0}],
        "vocabulary": [
            {"term": t, "definition": "a dish or box that holds food for wild birds"}
            for t in ("feeder", "shell", "still", "pieces")
        ],
    }
    return {**out, "picture": picture} if picture else out


def _measured(grade: str, pages: list[list[dict]]) -> tuple[list[float], str]:
    from authoring.page_check import chromium_measurer

    measurer = chromium_measurer()
    if measurer is None:
        pytest.skip("Playwright with Chromium is not installed")
    w = good_week()
    w["grade_band"], w["picture"] = grade, "bird"
    w["days"] = [
        {**w["days"][i], "worksheets": [{"id": f"d{i}-{n}", **ws} for n, ws in enumerate(page)]}
        for i, page in enumerate(pages)
    ]
    names = [d["day"] for d in w["days"]]
    w["prep_checks"] = [c for c in w["prep_checks"] if c["day"] in names]
    w["teacher_guide"]["days"] = [g for g in w["teacher_guide"]["days"] if g["day"] in names]
    html = render_packet(WeekDoc.model_validate(w), "Zoe")
    return [m.content_px for m in measurer(html)], html


def _sizes(html: str) -> list[tuple[float, float]]:
    """(passage type, drawing) in px, for each reading page that prints larger."""
    type_ = [float(x) for x in re.findall(r'class="rd" style="--p:([\d.]+)px', html)]
    art_ = [float(x) for x in re.findall(r'class="passage-pic"[^>]*? width="([\d.]+)"', html)]
    return list(zip(type_, art_, strict=True))


@pytest.mark.parametrize(
    "grade, words, lines, least_type, least_art",
    [("K", 150, 3, 17.5, 180), ("1", 175, 6, 16.5, 130), ("2", 175, 6, 16.5, 130), ("5", 280, 7, 13.5, 120)],
)  # fmt: skip
def test_the_longest_reading_page_fits_in_larger_type(grade, words, lines, least_type, least_art):
    reading = {"kind": "readingWorksheet", "data": _long_reading(words, 25, lines)}
    pages = [[reading], [reading, CARD]] if grade != "5" else [[reading]]
    tall, html = _measured(grade, pages)  # a grade 5 page this long never had room for a card
    assert max(tall) <= 969.6, tall
    type_, drawing = _sizes(html)[0]
    assert type_ >= least_type and drawing >= least_art


def test_a_reading_page_too_full_for_larger_type_prints_as_it_did():
    reading = {"kind": "readingWorksheet", "data": _long_reading(330, 30, 8)}
    plain = {"kind": "readingWorksheet", "data": _long_reading(120, 20, 3, picture="")}
    _tall, html = _measured("4", [[reading], [plain]])
    assert html.count('class="rd"') == 1  # the second page only


@pytest.mark.parametrize("grade, larger", [("7", 0), ("K-1", 0), ("Grade 2", 1), ("K", 1)])
def test_which_grades_get_larger_reading_type(grade, larger):
    reading = {"kind": "readingWorksheet", "data": _long_reading(120, 20, 3)}
    assert _measured(grade, [[reading]])[1].count('class="rd"') == larger


def test_full_pages_that_grow_still_fit_above_a_card():
    sort = {
        "title": "Sort",
        "categories": ["Has four legs", "Has wings or fins"],
        "tiles": ANIMALS,
        "tile_pictures": ANIMALS,
        "columns": 2,
    }
    rows = [{"label": a, "symbols": 3 + i, "picture": a} for i, a in enumerate(ANIMALS[:6])]
    steps = [{"text": f"The {a} walks to the pond", "correct_order": i, "picture": a} for i, a in enumerate(ANIMALS[:8], 1)]  # fmt: skip
    pages = [
        ("wordSortWorksheet", {**sort, "instructions": "Cut out the pictures and glue them."}),
        ("wordSortWorksheet", {**sort, "instructions": "Write each name in its box."}),
        ("wordSortWorksheet", {**sort, "tile_pictures": [], "instructions": "Write each name."}),
        ("pictographWorksheet", {"title": "Graph", "rows": rows, "questions": [{"prompt": "How many more frogs than dogs came to the pond on Saturday?"}] * 5}),
        ("sequencingWorksheet", {"title": "Order", "activity_name": "Pond", "instructions": "Cut out the cards.", "steps": steps}),
    ]  # fmt: skip
    tall, _html = _measured("2", [[{"kind": k, "data": d}, CARD] for k, d in pages])
    assert max(tall) <= 969.6, tall
    match = {
        "title": "Match",
        "left_items": [f"{a} number {i}" for i, a in enumerate(ANIMALS[:10])],
        "right_items": [f"a longer clue about animal {i}, on two lines" for i in range(10)],
    }
    both = [{**match, "left_pictures": ANIMALS[:10]}, match]
    tall, _html = _measured("7", [[{"kind": "matchingWorksheet", "data": d}, CARD] for d in both])
    assert max(tall) <= 969.6, tall


def test_the_eight_moon_page_keeps_some_white():
    page = {"kind": "moonPhasesWorksheet", "data": CASES["moonPhasesWorksheet"]}
    tall, _html = _measured("4", [[page]])
    assert max(tall) <= 0.94 * 969.6


@pytest.mark.parametrize("room", [560, 640, 730])
def test_earths_name_stays_clear_of_the_moon_below_it(room):
    """A page full of questions shrinks the orbit; Earth and its name shrink with it."""
    asks = CASES["moonPhasesWorksheet"]["questions"][:1] * 2
    data = {"title": "Moon", "moons": 4, "questions": asks}
    page = picture_pages.moon_phases(data, "#000000", "#ffffff", room)
    name_y = float(re.search(r'<text x="282[^"]*" y="([\d.]+)"[^>]*>\s*Earth<', page).group(1))
    x_y_r = re.findall(r'<circle cx="([\d.]+)" cy="([\d.]+)" r="([\d.]+)" fill="#fff"', page)[:4]
    below = max(x_y_r, key=lambda c: float(c[1]))
    assert name_y + 5 < float(below[1]) - float(below[2])


def _tasks(n: int, lines: int, box: float | None = None) -> dict:
    task = {
        "prompt": "Guess the length of the notebook in whole inches, then measure it to check.",
        "detail": "Line up one end of its long side with zero. Write your guess and the length.",
        "response_lines": lines,
    }
    if box:
        task["drawing_height_in"] = box
    page = {"title": "Pond gear", "instructions": "Guess first, then measure.", "tasks": [task] * n}
    return {"kind": "taskList", "data": page}


def _task_scales(html: str) -> list[float]:
    return [float(s) for s in re.findall(r'class="fx-tasks big" style="--s:([\d.]+)"', html)]


@pytest.mark.parametrize("grade, least", [("K", 1.4), ("2", 1.4), ("4", 1.3)])
def test_tasks_print_larger_for_young_children_and_stay_on_the_sheet(grade, least):
    pages = [
        [_tasks(4, 1)],
        [_tasks(6, 2)],
        [_tasks(6, 3)],
        [_tasks(3, 1, 1.9)],
        [_tasks(6, 2), CARD],
    ]
    tall, html = _measured(grade, pages)
    assert max(tall) <= 969.6, tall
    assert _task_scales(html)[0] >= least


def test_tasks_for_older_children_and_tasks_with_a_figure_keep_their_size():
    assert _task_scales(_measured("7", [[_tasks(4, 1)]])[1]) == []
    drawn = _tasks(2, 1)
    drawn["data"]["tasks"][0] = {
        **drawn["data"]["tasks"][0],
        "figure": {"kind": "calibrationRuler", "data": {"inches": 6}},
    }
    assert _task_scales(_measured("2", [[drawn]])[1]) == []


def test_two_groups_to_sort_into_fill_the_width_whatever_columns_says():
    page = {
        "title": "Sort", "instructions": "Cut out the tiles and sort them.", "columns": 3,
        "categories": [{"label": "Insects"}, {"label": "Others"}], "tiles": ["ant", "fly", "leaf"],
    }  # fmt: skip
    assert "repeat(2," in render_worksheet_html("wordSortWorksheet", page, "Monday")


def test_a_cycle_of_five_with_three_questions_is_still_a_circle():
    asks = [{"prompt": "Which legs come first?", "lines": 1}] * 2
    asks.append({"prompt": "How can an adult frog start the cycle again?", "lines": 2})
    names = ["frog-eggs", "tadpole", "tadpole-back-legs", "froglet", "frog"]
    page = {"title": "Frog", "shape": "cycle", "questions": asks,
            "stages": [{"picture": n, "name": n} for n in names]}  # fmt: skip
    assert "in a circle" in picture_pages.picture_stages(page, "#000000", "#ffffff", 743.0)
    assert "start again at 1" not in picture_pages.picture_stages(page, "#000000", "#ffffff", 743.0)


def test_a_picture_sort_with_a_long_word_keeps_its_rows_of_four_and_its_sheet():
    names = ["snail", "grasshopper", "fly", "leaf", "ant", "worm", "spider", "beetle"]
    data = {
        "title": "Sort", "instructions": "Cut out the tiles and sort them.", "columns": 2,
        "categories": [{"label": "Insects"}, {"label": "Others"}],
        "tiles": names, "tile_pictures": names,
    }  # fmt: skip
    tall, _html = _measured("2", [[{"kind": "wordSortWorksheet", "data": data}]])
    assert max(tall) <= 969.6, tall


def _graph(picture: str, counts: list[int], asks: int = 5, lines: int = 1, **row_pictures) -> dict:
    return {
        "kind": "pictographWorksheet",
        "data": {
            "title": "Read the Ready-Cell Chart", "instructions": "Use the key to answer.",
            "picture": picture, "per_symbol": 2, "unit_label": "cells", "max_symbols": 10,
            "rows": [{"label": f"Tray {i}", "symbols": n} for i, n in enumerate(counts)],
            "questions": [{"prompt": f"How many are in tray {i}?", "response_lines": lines}
                          for i in range(asks)],
        },
    }  # fmt: skip


def _marks(html: str) -> list[tuple[float, float]]:
    return [
        (float(w), float(h))
        for w, h in re.findall(
            r'<svg class="pg-pic"[^>]*? width="([\d.]+)" height="([\d.]+)"', html
        )
    ]


@pytest.mark.parametrize("grade", ["K", "4", "7"])
def test_a_wide_drawing_in_a_graph_fills_its_row_and_the_page_still_fits(grade):
    battery = _graph("battery", [1, 2, 3, 4, 5], lines=2)
    tall, html = _measured(grade, [[battery], [_graph("bird", [2, 4, 0, 3, 1])]])
    assert max(tall) <= 969.6, tall
    wide, high = _marks(html)[0]
    assert wide >= 55 and high >= 24  # it printed 23 by 11 in the middle of a 28 px square


def test_a_long_row_of_pictures_stays_on_one_line_and_every_mark_takes_the_same_width():
    page = _graph("battery", [15, 3, 7])
    page["data"]["max_symbols"] = 15
    page["data"]["rows"][1]["picture"] = "bird"
    tall, html = _measured("4", [[page]])
    assert len({w for w, _h in _marks(html)}) == 1
    assert 15 * (_marks(html)[0][0] + 4) <= 556
    assert max(tall) <= 969.6


CAUSES = {
    "title": "Tides", "instructions": "Finish each pair with a short phrase.",
    "pairs": [{"cause": "Near full Moon, Earth is between the Sun and Moon, and their tide effects "
               "work together.", "effect_lines": 2}] * 6,
}  # fmt: skip
FRAME = {
    "title": "Tell the Story", "instructions": "Tell the story aloud first, then write it.",
    "topic": "How Nell saw a frog catch a fly",
    "sections": [{"label": "Arrive at the pond", "starter": "First, Nell and Aunt Jo", "lines": 2}] * 4,
}  # fmt: skip


@pytest.mark.parametrize(
    "kind, data", [("causeEffectWorksheet", CAUSES), ("writingScaffoldWorksheet", FRAME)]
)
def test_pairs_and_writing_frames_print_larger_up_to_grade_5_and_stay_on_the_sheet(kind, data):
    part = "pairs" if "pairs" in data else "sections"
    full = {**data, part: data[part][:1] * (7 if part == "pairs" else 6)}
    pages = [[{"kind": kind, "data": d}] for d in (data, full)] + [
        [{"kind": kind, "data": data}, CARD]
    ]
    for grade, least in (("1", 1.2), ("5", 1.2)):
        tall, html = _measured(grade, pages)
        assert max(tall) <= 969.6, tall
        scales = [float(s) for s in re.findall(r'class="grown" style="--s:([\d.]+)"', html)]
        assert scales and scales[0] >= least
    assert 'class="grown"' not in _measured("7", pages)[1]
