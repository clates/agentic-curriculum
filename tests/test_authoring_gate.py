"""M3.4: the completeness gate rejects each failure class and accepts a complete week."""

import pytest

from authoring.gate import completeness_problems, completeness_warnings, make_week_check
from tests.authoring_fixtures import STANDARDS, good_week, mutate
from weekdoc import WeekDoc

ALLOWED = set(STANDARDS)


def problems(week: dict):
    return completeness_problems(WeekDoc.model_validate(week), allowed_standards=ALLOWED)


def test_a_complete_week_passes():
    assert problems(good_week()) == []
    assert make_week_check(allowed_standards=ALLOWED)(WeekDoc.model_validate(good_week())) is None


def _drop_day(w):
    del w["days"][4]
    w["prep_checks"] = [c for c in w["prep_checks"] if c["day"] != "Friday"]
    del w["teacher_guide"]["days"][4]


def _one_ws(w):
    del w["days"][1]["worksheets"][1]


def _few_checks(w):
    w["prep_checks"] = w["prep_checks"][:6]


def _guide_day(w):
    del w["teacher_guide"]["days"][2]


def _no_extension(w):
    w["teacher_guide"]["days"][0]["blocks"] = [
        b for b in w["teacher_guide"]["days"][0]["blocks"] if b.get("style") != "extension"
    ]


def _missing_answer(w):
    del w["days"][0]["worksheets"][0]["answers"][1]


def _wrong_math(w):
    w["days"][0]["worksheets"][1]["answers"][0]["answer"] = "8"


def _match_unknown(w):
    w["days"][2]["worksheets"][2]["answers"][0]["answer"] = "A cloud"


def _match_identity(w):
    ws = w["days"][2]["worksheets"][2]
    ws["data"]["right_items"] = ["Moving air", "Falling water", "Warm light"]


def _match_dup(w):
    w["days"][2]["worksheets"][2]["answers"][1]["answer"] = "Moving air"


def _placeholder(w):
    w["days"][3]["worksheets"][0]["data"]["passage"] = "TBD later\n\nmore"


def _bad_standard(w):
    w["days"][0]["standards"] = ["VA.SCIENCE.9.9.9"]


def _bad_check_standard(w):
    w["prep_checks"][0]["standard_id"] = "VA.MATH.1.1.1"


def _no_check_friday(w):
    w["prep_checks"] = [c for c in w["prep_checks"] if c["day"] != "Friday"] + [
        dict(w["prep_checks"][0], id=f"x{i}") for i in range(2)
    ]


CASES = [
    (_drop_day, "exactly Monday"),
    (_one_ws, "need at least 2"),
    (_few_checks, "prep checks"),
    (_guide_day, "teacher_guide must have exactly one entry"),
    (_no_extension, "lacks a 'extension' callout"),
    (_missing_answer, "answers missing for item_refs questions.1"),
    (_wrong_math, "is wrong; the correct answer is 7"),
    (_match_unknown, "not one of right_items"),
    (_match_identity, "left_items.0, left_items.1, left_items.2"),
    (_match_dup, "share one right item"),
    (_placeholder, "placeholder text"),
    (_bad_standard, "not in the STANDARDS list"),
    (_bad_check_standard, "not in the STANDARDS list"),
    (_no_check_friday, "no prep check on Friday"),
]


@pytest.mark.parametrize("fn,expect", CASES, ids=[c[0].__name__ for c in CASES])
def test_gate_rejects(fn, expect):
    try:
        week = mutate(fn)
    except Exception:  # pragma: no cover
        raise
    found = problems(week)
    assert any(expect in p for p in found), found


def _matching(order, *, drop=()):
    """A week whose matching page puts left item ``order[row]``'s answer on each row."""
    week = good_week()
    ws = week["days"][2]["worksheets"][2]
    n = len(order)
    ws["data"]["left_items"] = [f"Word {i}" for i in range(n)]
    ws["data"]["right_items"] = [f"Meaning {i}" for i in order]
    ws["answers"] = [
        {"item_ref": f"left_items.{i}", "answer": f"Meaning {i}"} for i in range(n) if i not in drop
    ]
    return [p for p in problems(week) if "own answer" in p]


@pytest.mark.parametrize(
    "order,aligned",
    [
        ([0, 1], [0, 1]),
        ([0, 1, 2], [0, 1, 2]),
        ([0, 2, 3, 1], [0]),
        ([0, 1, 2, 4, 3], [0, 1, 2]),
        ([1, 0, 2, 4, 5, 3], [2]),
    ],
)
def test_matching_rows_that_show_their_own_answer_are_named(order, aligned):
    (found,) = _matching(order)
    named = found.split("own answer: ")[1].split(";")[0]
    assert named == ", ".join(f"left_items.{i}" for i in aligned)


@pytest.mark.parametrize("order", [[1, 0], [1, 2, 0], [0, 2, 1], [1, 2, 3, 0], [4, 0, 3, 1, 2]])
def test_matching_rows_out_of_line_pass(order):
    assert _matching(order) == []


def test_matching_rows_are_compared_by_left_item_when_an_answer_is_missing():
    # Without left_items.0's answer, the rest sit one place along in the answer list.
    assert _matching([3, 0, 1, 2], drop={0}) == []
    (found,) = _matching([1, 0, 2, 3], drop={0})
    assert "left_items.2, left_items.3" in found


def test_token_is_fine_and_name_match_is_whole_word():
    week = good_week()
    week["days"][0]["worksheets"][0]["data"]["passage"] = "Adapt to {{student_name}}.\n\nOk"
    assert problems(week) == []


def test_speed_math_and_ten_frame_are_recomputed():
    from authoring.gate import _expected_arithmetic

    assert _expected_arithmetic("speedMath", {"problems": [{"a": 9, "op": "-", "b": 4}]}, 0) == 5
    assert (
        _expected_arithmetic("tenFrameWorksheet", {"problems": [{"addend_a": 3, "addend_b": 4}]}, 0)
        == 7
    )
    assert _expected_arithmetic("readingWorksheet", {}, 0) is None


def _clock_week(*answers: str) -> dict:
    week = good_week()
    week["days"][0]["worksheets"].append(
        {
            "id": "mon-clock",
            "kind": "readClockWorksheet",
            "data": {
                "title": "What Time Is It?",
                "clocks": [{"hour": 12, "minute": 30}, {"hour": 3, "minute": 5}],
            },
            "answers": [{"item_ref": f"clocks.{i}", "answer": a} for i, a in enumerate(answers)],
        }
    )
    return week


def test_clock_answers_that_match_the_drawn_clocks_pass():
    assert problems(_clock_week("12:30", "3:05")) == []


@pytest.mark.parametrize("wrong", ["12:05", "4:05", "3:50", "3:5", "13:05", "five past three"])
def test_a_clock_answer_that_does_not_match_the_drawn_clock_fails(wrong):
    found = problems(_clock_week("12:30", wrong))
    assert len(found) == 1 and "clocks.1" in found[0] and "3:05" in found[0]


def test_a_clock_without_an_answer_fails():
    assert any(
        "answers missing for item_refs clocks.1" in p for p in problems(_clock_week("12:30"))
    )


def _hands_on(w, materials=None):
    w["days"][1]["worksheets"].append(
        {"id": "tue-card", "kind": "doingCard", "data": {"label": "Try it", "text": "Pour water."}}
    )
    if materials is not None:
        w["days"][1]["materials"] = materials


def _with_say(w):
    for g in w["teacher_guide"]["days"]:
        g["blocks"].append({"style": "say", "paragraphs": ["Today we look up."]})


def warnings(week: dict):
    return completeness_warnings(WeekDoc.model_validate(week))


# The fixture is a grade 2 week with no picture page, which is a warning of its own.
NO_PICTURES = "No page works with pictures on Monday, Tuesday, Wednesday, Thursday, Friday"


def test_a_hands_on_day_without_materials_warns_but_does_not_fail():
    week = mutate(lambda w: (_hands_on(w), _with_say(w)))
    assert problems(week) == []
    assert warnings(week) == [
        "Tuesday has a hands-on card (“Try it”) but nothing to gather for it",
        NO_PICTURES,
    ]
    week = mutate(lambda w: (_hands_on(w, ["A cup of water"]), _with_say(w)))
    assert warnings(week) == [NO_PICTURES]
    # a week-wide list counts: the things may be gathered once for the week
    week = mutate(lambda w: (_hands_on(w), _with_say(w), w.update(materials=["A cup"])))
    assert warnings(week) == [NO_PICTURES]


def test_a_guide_day_without_a_say_script_warns():
    assert problems(good_week()) == []
    warned = warnings(good_week())
    assert len(warned) == 6 and warned[-1] == NO_PICTURES
    assert warned[0] == "Monday's guide has no script for what to say"


def test_a_word_to_know_the_passage_never_uses_is_a_warning():
    from authoring.gate import _unused_vocabulary, completeness_problems, completeness_warnings
    from weekdoc import WeekDoc

    page = {
        "passage": "Equal parts of one whole. The ponies orbited, and three gills moved.",
        "vocabulary": [
            {"term": t, "definition": "x"} for t in ("Orbit", "gill", "pony", "shelter")
        ],
    }
    assert _unused_vocabulary(page) == ["shelter"]

    def edit(w):
        w["days"][0]["worksheets"][0]["data"]["vocabulary"] = page["vocabulary"][3:]

    week = WeekDoc.model_validate(mutate(edit))
    assert completeness_problems(week) == []
    assert any("“shelter” under Words to Know" in w for w in completeness_warnings(week))
