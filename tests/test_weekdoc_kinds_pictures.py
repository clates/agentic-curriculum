"""Picture pages: the data they take, what code works out, and how they are laid out."""

from __future__ import annotations

import json
import math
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
from weekdoc.kinds_pictures import MoonPhasesData, SceneCountData, mixed, page_in_words, settle
from weekdoc.render import render_packet, render_teacher_guide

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
    assert [p.id if p else None for p in settle(["robin", "gizmotron"])] == ["bird", None]
    # The closest match is on the page already, so it could not be told apart.
    assert settle(["bird", "robin"])[1] is None and settle(["robin", "wren"])[1] is None
    page = draw("sceneCountWorksheet", scene(things=[pic("bird", "birds", count=2), pic("robin", "robins", count=3)], questions=[{"ask": "most"}]))  # fmt: skip
    assert page.count(">robins</text>") == 3 + 2  # on each card, on the graph's card and row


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
