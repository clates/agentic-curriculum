"""The fact audit: findings go back to the writer sentence by sentence; what stays false is held."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from authoring import author_week
from authoring.audit import TASK, audit_mode, auditors, reader_text
from authoring.audit_findings import is_statement, locate
from authoring.standards import Standard
from authoring.text_edits import (
    apply_edits,
    has_quote,
    places_quoting,
    related_places,
    text_fields,
)
from llm import LLMClient
from llm.config import task_config
from llm.errors import CostCapExceeded, LLMAuthError, LLMBadRequest, LLMServerError
from tests.authoring_fixtures import STANDARDS, good_plan, good_week, mutate, text
from tests.llm_provider_fakes import ScriptedProvider
from tests.test_authoring_pipeline import ENV as AUTHOR_ENV
from tests.test_authoring_pipeline import STUDENT, TENANT, env  # noqa: F401
from weekdoc import WeekDoc

ENV = {**AUTHOR_ENV, "LLM_MODEL_AUDIT": "test/auditor", "LLM_FALLBACK_MODEL_AUDIT": ""}
BACKUP = {**ENV, "LLM_FALLBACK_MODEL_AUDIT": "test/backup, test/last"}
PASSAGE = "/days/0/worksheets/0/data/passage"
FALSE = "The Sun is a planet."
PROMPT = "/prep_checks/0/prompt"


def false_week() -> dict:
    """Monday's passage says a false thing, and the first prep check says it again."""

    def fn(w):
        w["days"][0]["worksheets"][0]["data"]["passage"] = f"Nova looks at the sky.\n\n{FALSE}"
        w["prep_checks"][0]["prompt"] = "Say: the Sun is a planet. Ask what the sky looks like."
        w["teacher_guide"]["days"][0]["blocks"][1]["paragraphs"] = ["Q1 Nova sings."]

    return mutate(fn)


def finding(quote=FALSE, type_="false", confidence="high", where=PASSAGE, **kw) -> dict:
    return {
        "type": type_, "quote": quote, "where": where, "places": 1,
        "why": "The Sun is a star.", "confidence": confidence, "audience": "child", **kw,
    }  # fmt: skip


def audit(*findings) -> str:
    return json.dumps({"claims": 9, "findings": list(findings)})


def edit(where=PASSAGE, old=FALSE, new="The Sun is a star.", n=1) -> dict:
    return {"finding": n, "where": where, "old": old, "new": new}


def fix(*edits, kept=()) -> str:
    return json.dumps({"edits": list(edits), "kept": list(kept)})


FIX_CHECK = edit(PROMPT, "Say: the Sun is a planet.", "Say: the Sun is a star.")
FIX_BOTH = fix(edit(), FIX_CHECK)


def go(*script, mode="repair", week=None, cost=0.001, models=ENV, **kw):
    provider = ScriptedProvider(text(good_plan()), text(week or false_week()), *script, cost=cost)
    client = LLMClient(provider, env=models, sleep=lambda _s: None)
    args = {"student_id": "stu_1", "client": client, "audit": mode, **kw}
    return author_week(TENANT, STUDENT, "Weather", STANDARDS, **args), provider


def stored(res) -> tuple[WeekDoc, str]:
    import packet_store
    import week_store

    week = week_store.get_week("stu_1", res.packet_id, family_id="fam_t")
    packet = packet_store.get_weekly_packet("stu_1", res.packet_id, family_id="fam_t")
    return week, packet["status"]


def passage(week: WeekDoc) -> str:
    return week.days[0].worksheets[0].data["passage"]


# ── a clean week, and a fixed one ──


def test_a_clean_week_costs_one_call_and_changes_nothing(env):  # noqa: F811
    res, provider = go(audit())
    assert res.ok and res.week == WeekDoc.model_validate(false_week())
    assert len(provider.requests) == 3 and stored(res)[1] == "ready"
    a = res.run.audit
    assert (a["status"], a["held"], a["audits"], a["rounds"], a["claims"]) == (
        "passed", False, 1, 0, 9,
    )  # fmt: skip
    assert a["cost_usd"] == pytest.approx(0.001) and not any(
        w.startswith("Fact check") for w in res.run.warnings
    )


def test_the_auditor_gets_the_weeks_text_and_the_grade_and_no_profile(env):  # noqa: F811
    _res, provider = go(audit())
    sent = json.dumps(provider.requests[2].messages, ensure_ascii=False)
    assert "grade 2 child" in sent and f"{PASSAGE}: Nova looks" in sent
    for private in ("Ada", "hands-on", "Lovelace", "stu_1", "fam_t"):
        assert private not in sent
    assert provider.requests[2].response_format["type"] in ("json_schema", "json_object")


def test_a_false_statement_is_fixed_everywhere_and_audited_again(env):  # noqa: F811
    res, provider = go(audit(finding()), FIX_BOTH, audit())
    week, status = stored(res)
    assert status == "ready" and week == res.week
    assert passage(week).endswith("The Sun is a star.")
    assert week.prep_checks[0].prompt.startswith("Say: the Sun is a star.")
    a = res.run.audit
    assert (a["status"], a["audits"], a["rounds"]) == ("passed", 2, 1)
    [f] = a["findings"]
    assert f["outcome"] == "fixed" and f["label"] == "Monday · Monday reading"
    assert [(c["before"], c["after"]) for c in f["changes"]][0] == (FALSE, "The Sun is a star.")
    assert [c["scope"] for c in res.run.calls] == ["plan", "draft", "audit", "audit-fix", "audit"]
    # only those two fields changed
    before, after = WeekDoc.model_validate(false_week()).model_dump(), week.model_dump()
    after["days"][0]["worksheets"][0]["data"]["passage"] = before["days"][0]["worksheets"][0][
        "data"
    ]["passage"]
    after["prep_checks"][0]["prompt"] = before["prep_checks"][0]["prompt"]
    assert before == after


def test_the_writer_is_shown_the_finding_and_the_other_places(env):  # noqa: F811
    week = false_week()
    week["prep_checks"][1]["prompt"] = "Ask which planet the Sun is."
    _res, provider = go(audit(finding()), FIX_BOTH, audit(), week=week)
    req = provider.requests[3]
    assert req.model == ENV["LLM_MODEL_AUTHOR"]
    found, others = req.messages[0]["content"].split("OTHER PLACES:")[:2]
    found = found.split("FOUND IN:")[1]
    assert "The Sun is a star." in req.messages[0]["content"]
    assert PASSAGE in found and PROMPT in found and "/prep_checks/1/prompt" in others


def test_a_second_round_fixes_what_the_first_did_not(env):  # noqa: F811
    bad = fix(edit(new="The Sun is a planet, a big one."), FIX_CHECK)
    again = finding("The Sun is a planet, a big one.")
    good = fix(edit(old="The Sun is a planet, a big one."))
    res, provider = go(audit(finding()), bad, audit(again), good, audit())
    assert res.run.audit["status"] == "passed" and res.run.audit["rounds"] == 2
    assert passage(res.week).endswith("The Sun is a star.")


# ── a short answer that is wrong in one place and right in others ──

MOON = json.loads((Path(__file__).parent / "fixtures/fact_audit/moon_week.json").read_text("utf-8"))
NOON_KEY = "/days/3/worksheets/0/answers/1/answer"
AREA = "Use Area Models to Check the Amounts"


def test_the_live_moon_week_ends_ready_with_all_four_errors_fixed(env):  # noqa: F811
    """Its short answer, "1 hour 25 minutes", is also a correct duration in three other fields.
    It was held although the writer fixed the right one. (Grade 6: its recorded plan is from
    before picture pages, which goes back to the planner for a younger child.)"""
    standards = [Standard(s, "What the week teaches") for s in MOON["standards"]]
    provider = ScriptedProvider(*map(json.dumps, [MOON["plan"], MOON["week"], *MOON["replies"]]))
    client = LLMClient(provider, env=ENV, sleep=lambda _s: None)
    res = author_week(
        TENANT, {**STUDENT, "grade": 6}, "Moon Base", standards, student_id="stu_1",
        client=client, audit="repair",
    )  # fmt: skip
    a = res.run.audit
    assert (a["status"], a["held"], stored(res)[1]) == ("passed", False, "ready")
    assert [f["outcome"] for f in a["findings"]] == ["fixed"] * 4
    assert len(provider.script) == 1  # no second round was needed
    [warning] = [w for w in res.run.warnings if w.startswith("Fact check")]
    assert "still stand in Thursday · Solve the Crew’s Time Problems" in warning
    before, after = (
        dict(text_fields(w)) for w in (MOON["week"], stored(res)[0].model_dump(mode="json"))
    )
    assert {p for p in before if before[p] != after[p]} == {
        "/days/0/worksheets/0/data/passage", "/days/1/worksheets/0/data/passage", NOON_KEY,
    }  # fmt: skip


@pytest.mark.parametrize(
    "where,quote,field",
    [
        # as Gemini 4 Hydrogen and its backups have written them, about this week
        ("Thursday worksheet 0 answer 1", "1 hour 25 minutes", NOON_KEY),
        ("Thursday worksheet 0, answer key (questions.1)", "1 hour 25 minutes", NOON_KEY),
        ("Thursday worksheet answer key, question 1", "1 hour 25 minutes", NOON_KEY),
        ("days/3/worksheets/0/answers/1/answer", "1 hour 25 minutes", NOON_KEY),
        (f"Thursday, worksheet 0 answer key ({NOON_KEY})", "1 hour 25 minutes", NOON_KEY),
        (
            "Thursday 'Find Elapsed Time Across Noon' answer key, question 2 "
            "(days/3/worksheets/0/answers/1)",
            "1 hour 25 minutes",
            NOON_KEY,
        ),
        (
            "Thursday worksheet 'Solve the Crew's Time Problems' answer key, task 1",
            "1 hour 20 minutes",
            "/days/3/worksheets/1/answers/1/answer",
        ),
        (
            "Tuesday worksheet 'Connect Moon Positions to Phases and Tides' answer key, pair 4",
            "Smaller",
            "/days/1/worksheets/1/answers/4/answer",
        ),
        (
            "Friday worksheet 'Check the Kit, Time, and Tide Plans' answer key, task 1",
            "3/4",
            "/days/4/worksheets/1/answers/1/answer",
        ),
        (
            f"Wednesday worksheet '{AREA}' answer key, grid 0",
            "3/4",
            "/days/2/worksheets/1/answers/0/answer",
        ),
        (
            "Thursday teacher guide Answers, item 2",
            "1 hour 35 minutes",
            "/teacher_guide/days/3/blocks/5/paragraphs/0",
        ),
        (
            "Thursday teacher guide, Answers for 'Find Elapsed Time Across Noon', item 2",
            "1 hour 35 minutes",
            "/teacher_guide/days/3/blocks/5/paragraphs/0",
        ),
        ("Prep check, Friday", "1 hour 25 minutes", "/prep_checks/9/prompt"),
    ],
)
def test_the_auditors_wordings_single_out_one_field(where, quote, field):
    week = copy.deepcopy(MOON["week"])
    if quote == "1 hour 35 minutes":  # so that it is in the key as well
        week["days"][3]["worksheets"][0]["answers"][1]["answer"] = quote
    assert len(places_quoting(week, quote)) > 1
    assert locate(week, quote, where) == ([field], True)


def test_teacher_guide_sections_tell_blocks_apart():
    week = good_week()
    blocks = week["teacher_guide"]["days"][1]["blocks"]
    blocks[1]["paragraphs"], blocks[2]["paragraphs"] = ["It is 40 cm."], ["Not 40 cm."]
    at = "/teacher_guide/days/1/blocks/{}/paragraphs/0"
    assert locate(week, "40 cm", "Teacher guide, Tuesday, Answers") == ([at.format(1)], True)
    assert locate(week, "40 cm", "Tuesday teacher guide Watch for") == ([at.format(2)], True)
    assert locate(week, "40 cm", "Tuesday teacher guide") == ([at.format(1), at.format(2)], False)


@pytest.mark.parametrize(
    "where,quote",
    [
        ("Thursday", "1 hour 25 minutes"),  # two fields
        (f"Wednesday worksheet '{AREA}' answer key, grid 3", ">"),  # counted from 0, or from 1?
        ("Monday answer key", "1 hour 25 minutes"),  # not there
        ("", "1 hour 25 minutes"),
    ],
)
def test_wordings_that_could_mean_several_fields_are_not_clear(where, quote):
    at, clear = locate(MOON["week"], quote, where)
    assert len(at) > 1 and not clear


def test_every_place_an_auditor_names_has_to_change():
    where = f"Thursday worksheet 0 answer 1; Friday prep check and {NOON_KEY}"
    assert locate(MOON["week"], "1 hour 25 minutes", where, places=2) == (
        [NOON_KEY, "/prep_checks/9/prompt"], True,
    )  # fmt: skip


OTHER_KEYS = [f"/days/{d}/worksheets/1/answers/0/answer" for d in range(1, 5)]
RIGHT_THERE = [{"finding": 1, "where": p, "reason": f"It is right in {p}."} for p in OTHER_KEYS]
ONE_CHANGED = edit("/days/0/worksheets/1/answers/0/answer", "7", "7.0")


def test_an_unclear_short_answer_the_writer_accounts_for_is_a_warning(env):  # noqa: F811
    res, provider = go(audit(finding("7", where="")), fix(ONE_CHANGED, kept=RIGHT_THERE), audit())
    assert not provider.script and stored(res)[1] == "ready"
    assert res.run.audit["findings"][0]["outcome"] == "warning"
    assert "changed 1 of the 5 places and kept the rest" in res.run.warnings[0]
    assert f"Tuesday · Tuesday math (answer key): It is right in {OTHER_KEYS[0]}." in (
        res.run.warnings[0]
    )
    asked = provider.requests[3].messages[0]["content"]
    assert "PLACE UNCLEAR" in asked and all(p in asked for p in OTHER_KEYS)


def test_the_reasons_may_come_in_the_second_round(env):  # noqa: F811
    res, _ = go(
        audit(finding("7", where="")), fix(ONE_CHANGED), audit(), fix(kept=RIGHT_THERE)
    )  # fmt: skip
    assert res.run.audit["findings"][0]["outcome"] == "warning" and stored(res)[1] == "ready"


@pytest.mark.parametrize(
    "replies",
    [
        [fix(ONE_CHANGED, kept=RIGHT_THERE[:-1]), audit(), fix()],  # one place left unexplained
        [fix(ONE_CHANGED, kept=[{"finding": 1, "reason": "Right."}]), audit(), fix()],  # which?
        [fix(kept=RIGHT_THERE)],  # nothing was changed
        [fix(ONE_CHANGED, kept=RIGHT_THERE), audit(finding("7", where="")), fix()],  # again
        [fix(ONE_CHANGED, kept=RIGHT_THERE), LLMAuthError("no")],  # nobody read the change
    ],
    ids=["unexplained", "no place given", "no change", "raised again", "not audited"],
)
def test_an_unclear_short_answer_not_accounted_for_still_holds(env, replies):  # noqa: F811
    res, _ = go(audit(finding("7", where="")), *replies)
    assert stored(res)[1] == "held"


MONDAY_KEY = "/days/0/worksheets/0/answers/0/answer"


def with_a_copy(answer: str) -> dict:
    """A wrong short answer in Monday's key, and again in Monday's guide and Friday's."""

    def fn(w):
        w["days"][0]["worksheets"][0]["answers"][0]["answer"] = answer
        for d in (0, 4):
            blocks = w["teacher_guide"]["days"][d]["blocks"]
            blocks[1]["paragraphs"] = [f"The first answer is {answer}."]

    return mutate(fn)


FRIDAY_GUIDE = "/teacher_guide/days/4/blocks/1/paragraphs/0"


@pytest.mark.parametrize("answer", ["8", "12 eggs"])
def test_a_copy_of_a_short_answer_is_shown_and_named_if_it_stays(env, answer):  # noqa: F811
    """The auditor names only the key and counts one place; the guide says the same."""
    week, found = with_a_copy(answer), finding(answer, where="Monday worksheet 0 answer 0")
    key = edit(MONDAY_KEY, answer, "nine")
    res, provider = go(audit(found), fix(key), audit(), week=week)
    asked = provider.requests[3].messages[0]["content"].split("RULES")[0]
    copies = asked.split("SAME WORDS ELSEWHERE")[1]
    assert GUIDE in copies and FRIDAY_GUIDE in copies and "may be right there" in copies
    assert MONDAY_KEY in asked.split("SAME WORDS ELSEWHERE")[0]
    assert res.run.audit["findings"][0]["outcome"] == "fixed" and stored(res)[1] == "ready"
    [warning] = [w for w in res.run.warnings if w.startswith("Fact check")]
    assert f"“{answer}”" in warning and "teacher guide, Monday" in warning
    assert "Friday" not in warning  # another day: too often right there

    line = f"The first answer is {answer}."
    guide = edit(GUIDE, line, "The first answer is nine.")
    res, _ = go(audit(found), fix(key, guide), audit(), week=week)
    assert not [w for w in res.run.warnings if w.startswith("Fact check")]


def test_the_writers_reason_for_a_copy_it_left_is_in_the_warning(env):  # noqa: F811
    left = [{"finding": 1, "where": GUIDE, "reason": "It counts owls there."}]
    found = finding("8", where="Monday worksheet 0 answer 0")
    res, _ = go(
        audit(found), fix(edit(MONDAY_KEY, "8", "nine"), kept=left), audit(), week=with_a_copy("8")
    )
    assert "teacher guide, Monday (the writer: It counts owls there.)" in res.run.warnings[0]


def test_a_kept_entry_may_have_no_place(env):  # noqa: F811
    kept = [{"finding": 1, "where": None, "reason": "The rest is right."}]
    res, _ = go(audit(finding()), fix(edit(), FIX_CHECK, kept=kept), audit())
    assert res.run.audit["findings"][0]["outcome"] == "fixed"


def test_a_title_that_another_title_starts_with_is_not_clear():
    week = good_week()
    for i, title in enumerate(["Moon", "Moon Phases Chart"]):
        week["days"][2]["worksheets"][i]["data"]["title"] = title
        week["days"][2]["worksheets"][i]["answers"][0]["answer"] = "40 cm"
    keys = [f"/days/2/worksheets/{i}/answers/0/answer" for i in (0, 1)]
    assert locate(week, "40 cm", "Wednesday 'Moon' answer key") == (keys, False)
    assert locate(week, "40 cm", "Wednesday 'Moon Phases Chart' answer key") == ([keys[1]], True)


def test_reasons_do_not_excuse_a_false_sentence_left_standing(env):  # noqa: F811
    left = [{"finding": 1, "where": PROMPT, "reason": "It is right there."}]
    res, _ = go(audit(finding(where="")), fix(edit(), kept=left), audit(), fix(kept=left))
    assert stored(res)[1] == "held"


# ── what does not go back to the writer ──


@pytest.mark.parametrize("type_", ["misleading", "inconsistent"])
def test_a_less_sure_finding_is_only_a_warning(env, type_):  # noqa: F811
    res, provider = go(audit(finding(type_=type_, confidence="low")))
    assert len(provider.requests) == 3 and stored(res)[1] == "ready"
    assert res.run.audit["status"] == "passed"
    assert res.run.warnings[0].startswith(f"Fact check: Monday · Monday reading: “{FALSE}”")
    assert res.run.warnings[0].endswith("It was left as it is.")


@pytest.mark.parametrize(
    "type_,confidence",
    [("false", "low"), ("misleading", "medium"), ("inconsistent", "medium")],
)
def test_what_goes_back_to_the_writer(env, type_, confidence):  # noqa: F811
    res, _ = go(audit(finding(type_=type_, confidence=confidence)), FIX_BOTH, audit())
    assert res.run.audit["findings"][0]["outcome"] == "fixed"


def test_a_passage_that_gives_away_an_answer_is_only_a_warning(env):  # noqa: F811
    res, provider = go(audit(finding(type_="gives_away")))
    assert len(provider.requests) == 3 and stored(res)[1] == "ready"
    assert "gives away the answer" in res.run.warnings[0]


GUIDE = "/teacher_guide/days/0/blocks/1/paragraphs/0"


@pytest.mark.parametrize(
    "found,status",
    [
        (finding(type_="misleading", confidence="high"), "held"),
        (finding(type_="misleading", confidence="medium"), "ready"),
        (
            finding("Q1 Nova sings.", "misleading", "high", where=GUIDE),
            "ready",
        ),  # the parent reads it
        (finding(type_="inconsistent", confidence="high"), "ready"),
        (finding(confidence="medium"), "held"),
        (finding(confidence="low"), "ready"),  # false, but barely sure, and the writer disagrees
    ],
)
def test_what_holds_the_week_when_the_writer_keeps_it(env, found, status):  # noqa: F811
    keep = fix(kept=[{"finding": 1, "reason": "It is right."}])
    res, _ = go(audit(found), keep)
    assert res.run.audit["status"] == "unresolved" and stored(res)[1] == status
    assert "The writer kept it: It is right." in res.run.warnings[0]


def test_a_barely_sure_false_finding_nobody_answered_still_holds(env):  # noqa: F811
    res, _ = go(audit(finding(confidence="low")), fix(), fix())
    assert stored(res)[1] == "held"


# ── a false statement that survives is held ──


def test_a_kept_statement_is_recorded_with_its_reason_and_held(env):  # noqa: F811
    keep = fix(kept=[{"finding": 1, "reason": "It is a story."}])
    res, provider = go(audit(finding()), keep)
    assert res.ok and res.saved and len(provider.requests) == 4  # no second ask, no new audit
    assert stored(res)[1] == "held" and res.run.audit["held"]
    assert res.run.audit["findings"][0]["outcome"] == "kept"
    assert "The writer kept it: It is a story." in res.run.warnings[0]


def test_a_statement_still_false_after_two_rounds_is_held(env):  # noqa: F811
    one, two = "The Sun is a planet too.", "The Sun is one big planet."
    res, provider = go(
        audit(finding()),
        fix(edit(new=one), FIX_CHECK),
        audit(finding(one)),
        fix(edit(old=one, new=two)),
        audit(finding(two)),
    )
    assert not provider.script and res.run.audit["rounds"] == 2
    assert stored(res)[1] == "held" and res.run.audit["status"] == "unresolved"
    assert any("That is false" in w for w in res.run.warnings)


def test_a_false_sentence_in_two_readings_must_change_in_both(env):  # noqa: F811
    """The second audit misses the copy that is left; the text does not."""

    def fn(w):
        for d in (0, 1):
            w["days"][d]["worksheets"][0]["data"]["passage"] = f"Nova looks at the sky.\n\n{FALSE}"

    res, _ = go(audit(finding()), fix(edit()), audit(), fix(), week=mutate(fn))
    [f] = res.run.audit["findings"]
    assert f["outcome"] == "not_fixed" and stored(res)[1] == "held"
    both = fix(edit(), edit("/days/1/worksheets/0/data/passage"))
    res, _ = go(audit(finding()), both, audit(), week=mutate(fn))
    assert res.run.audit["findings"][0]["outcome"] == "fixed" and stored(res)[1] == "ready"


@pytest.mark.parametrize(
    "old,new",
    [
        ("Nova looks at the sky.", "Nova looks up at the sky."),  # the sentence next to it
        (f"Nova looks at the sky.\n\n{FALSE}", f"Nova looks up.\n\n{FALSE}"),  # around it
    ],
)
def test_an_edit_beside_the_false_sentence_is_not_a_fix(env, old, new):  # noqa: F811
    res, _ = go(audit(finding()), fix(edit(old=old, new=new), FIX_CHECK), audit(), fix())
    assert res.run.audit["findings"][0]["outcome"] == "not_fixed" and stored(res)[1] == "held"


SPIDERS = "Spiders are insects."
KEY0 = "/days/0/worksheets/1/answers/0/answer"
TUESDAY = "/days/1/worksheets/0/data/passage"


def outcome_after(found: dict, *edits, week=None) -> tuple[str, str]:
    """What becomes of one finding when these edits are made and the next audit says nothing."""
    res, _ = go(audit(found), fix(*edits), audit(), fix(), week=week)
    [f] = res.run.audit["findings"]
    return f["outcome"], stored(res)[1]


def with_passages(*passages) -> dict:
    def fn(w):
        for d, p in enumerate(passages):
            w["days"][d]["worksheets"][0]["data"]["passage"] = p

    return mutate(fn)


@pytest.mark.parametrize("quote", [SPIDERS, "spiders are insects", "Penguins fly."])
def test_a_short_whole_sentence_must_change_everywhere(env, quote):  # noqa: F811
    said = f"{quote[0].upper()}{quote[1:].rstrip('.')}."
    week = with_passages(f"Nova looks up. {said}", f"Nova reads. {said}")
    one, two = edit(old=said, new="Nova waves."), edit(TUESDAY, said, "Nova waves.")
    assert outcome_after(finding(quote), one, week=week) == ("not_fixed", "held")
    assert outcome_after(finding(quote), one, two, week=week) == ("fixed", "ready")


@pytest.mark.parametrize(
    "new",
    [
        "The Sun is a planet and grins.",
        "Remember: the Sun is a planet!",
        "the sun is a  planet",  # case, spacing and punctuation only
        "The Sun, is a planet...",
    ],
)
def test_the_false_words_still_standing_are_not_a_fix(env, new):  # noqa: F811
    assert outcome_after(finding(), edit(new=new), FIX_CHECK) == ("not_fixed", "held")


def test_a_paraphrased_finding_needs_its_own_field_to_change(env):  # noqa: F811
    """The auditor did not copy the words, so only the field it names can tell."""
    loose = "The passage says our star is one of the planets"
    away = edit(PROMPT, "Ask what the sky looks like.", "Ask about the sky.")
    assert outcome_after(finding(loose), away) == ("not_fixed", "held")
    assert outcome_after(finding(loose), edit(new=FALSE.lower())) == ("not_fixed", "held")
    assert outcome_after(finding(loose), edit()) == ("fixed", "ready")
    assert outcome_after(finding(loose, where="Monday"), edit()) == ("not_fixed", "held")


def test_a_short_quote_in_several_places_nobody_can_tell_apart_stays_open(env):  # noqa: F811
    week = mutate(lambda w: w["days"][0]["worksheets"][1]["answers"][0].update(answer="7 "))
    vague = finding("7", where="somewhere")
    assert outcome_after(vague, edit(KEY0, "7", "7.0"), week=week)[0] == "not_fixed"


def test_symbols_that_carry_the_meaning_count_as_a_change():
    from authoring.text_edits import bare

    assert bare("Bones: |||| |") != bare("Bones: ||||| |")
    assert bare("7.5 cm") != bare("75 cm") and bare("1/2") != bare("12")
    assert bare("$2.00") != bare("$20.0") and bare("-5") != bare("5")
    assert bare("3,000 eggs!") == bare("3000 eggs") and bare("well-known") == bare("Well known")
    assert not has_quote("||||| |", "|||| |") and has_quote("Teeth: |||| |", "|||| |")


def test_a_short_wrong_answer_must_change_only_where_the_auditor_says():
    """ "7" is the key on every day. Monday's is the wrong one; Tuesday's is right and stays."""
    from authoring import audit_findings as af
    from authoring.text_edits import text_fields

    doc = good_week()
    monday, tuesday = (f"/days/{d}/worksheets/1/answers/0/answer" for d in (0, 1))
    raw = {**finding("7", where=f"Monday answer key ({monday})"), "audit": 1}
    found = af.merge([], [af.report_from(doc, dict(text_fields(doc)), raw)], doc, {}, set(), set())

    def after(day, answer):
        new = good_week()
        new["days"][day]["worksheets"][1]["answers"][0]["answer"] = answer
        copy = [{**f, "outcome": "changed"} for f in found]
        where = f"/days/{day}/worksheets/1/answers/0/answer"
        return af.merge(copy, [], new, dict(text_fields(new)), {where}, set())[0]["outcome"]

    assert found[0]["at"] == [monday] and tuesday not in found[0]["at"]
    assert after(0, "8") == "fixed" and after(0, "17") == "fixed"
    assert after(1, "8") == "not_fixed"


def test_an_edit_elsewhere_does_not_count_as_the_fix(env):  # noqa: F811
    only_check = fix(FIX_CHECK)
    res, _ = go(audit(finding()), only_check, audit(), only_check)
    assert res.run.audit["findings"][0]["outcome"] == "not_fixed" and stored(res)[1] == "held"


def test_a_contradiction_settled_on_its_other_side_stays_as_a_warning(env):  # noqa: F811
    clash = finding("Q1 Nova sings.", "inconsistent", where=GUIDE)
    keep = [{"finding": 2, "reason": "It matches now."}]
    res, _ = go(audit(finding(), clash), fix(edit(), FIX_CHECK, kept=keep), audit())
    assert [f["outcome"] for f in res.run.audit["findings"]] == ["fixed", "warning"]
    assert "Q1 Nova sings." in res.run.warnings[0] and "It matches now." in res.run.warnings[0]
    assert stored(res)[1] == "ready"


def test_a_kept_misleading_finding_whose_words_went_stays_as_a_warning(env):  # noqa: F811
    doubt = finding("Owls hum loudly at noon.", "misleading", "high")
    keep = [{"finding": 2, "reason": "Some owls do."}]
    both = f"Owls hum loudly at noon. {FALSE}"
    change = fix(edit(old=both, new="The Sun is a star."), kept=keep)
    res, _ = go(audit(finding(), doubt), change, audit(), week=with_passages(both))
    assert [f["outcome"] for f in res.run.audit["findings"]] == ["fixed", "warning"]
    assert "Some owls do." in res.run.warnings[0] and stored(res)[1] == "ready"


def test_a_kept_misleading_finding_whose_words_stand_is_not_lost(env):  # noqa: F811
    for sure, status in (("medium", "ready"), ("high", "held")):
        doubt = finding("Owls hum loudly at noon.", "misleading", sure)
        keep = [{"finding": 2, "reason": "Some owls do."}]
        week = with_passages(f"Owls hum loudly at noon. {FALSE}")
        res, _ = go(audit(finding(), doubt), fix(edit(), kept=keep), audit(), week=week)
        assert res.run.audit["findings"][1]["outcome"] == "kept" and stored(res)[1] == status
        assert "Some owls do." in res.run.warnings[0]


def test_a_kept_false_statement_stays_open_even_if_the_next_audit_misses_it(env):  # noqa: F811
    other = finding("Q1 Nova sings.", where=GUIDE)
    half = fix(
        edit(GUIDE, "Q1 Nova sings.", "Q1 Nova the owl hums.", 2),
        kept=[{"finding": 1, "reason": "It is a story."}],
    )
    res, _ = go(audit(finding(), other), half, audit())
    assert [f["outcome"] for f in res.run.audit["findings"]] == ["kept", "fixed"]
    assert stored(res)[1] == "held"


def test_a_statement_found_twice_is_not_fixed_because_a_third_audit_misses_it(env):  # noqa: F811
    """Round 1 changes the sentence and it is still false; round 2 changes only something else."""
    worse = "The Sun is a planet, a big one."
    other = finding("Q1 Nova sings.", where=GUIDE)
    res, provider = go(
        audit(finding()),
        fix(edit(new=worse), FIX_CHECK),
        audit(finding(worse), other),
        fix(edit(GUIDE, "Q1 Nova sings.", "Q1 Nova the owl hums.", 2)),
        audit(),
    )
    assert not provider.script
    first, second = res.run.audit["findings"]
    assert (first["quote"], first["outcome"]) == (worse, "not_fixed")
    assert second["outcome"] == "fixed" and stored(res)[1] == "held"


def test_flag_mode_changes_nothing_and_still_holds_a_false_week(env):  # noqa: F811
    res, provider = go(audit(finding()), mode="flag")
    assert len(provider.requests) == 3 and passage(res.week).endswith(FALSE)
    assert stored(res)[1] == "held" and "Repairs are turned off" in res.run.warnings[0]


# ── the structure is checked again ──


def blank_answer() -> dict:
    return edit("/days/0/worksheets/1/answers/0/answer", "7", "8")


def day_unit(week: dict) -> str:
    return json.dumps(
        {
            "day": week["days"][0],
            "guide": week["teacher_guide"]["days"][0],
            "prep_checks": [c for c in week["prep_checks"] if c["day"] == "Monday"],
        }
    )


def test_a_fix_that_breaks_a_page_gets_the_days_structural_repair(env):  # noqa: F811
    res, provider = go(
        audit(finding()), fix(edit(), blank_answer()), day_unit(good_week()), audit()
    )
    assert "repair-day-0" in [c["scope"] for c in res.run.calls] and not provider.script
    assert passage(res.week) == passage(WeekDoc.model_validate(good_week()))
    assert res.run.audit["status"] == "passed"


def test_a_fix_that_cannot_be_made_whole_is_dropped_and_the_week_held(env):  # noqa: F811
    broken = fix(edit(), blank_answer())
    res, _ = go(audit(finding()), *[broken, "{}", "{}"] * 2)
    assert res.ok and res.saved and passage(res.week).endswith(FALSE)
    assert res.week.days[0].worksheets[1].answers[0].answer == "7"
    assert stored(res)[1] == "held" and res.run.audit["findings"][0]["changes"] == []


def test_a_broken_page_does_not_drop_the_fixes_on_other_days(env):  # noqa: F811
    tuesday = "/days/1/worksheets/0/data/passage"
    week = false_week()
    week["days"][1]["worksheets"][0]["data"]["passage"] = "Nova looks up. The Moon is a star."
    moon = finding("The Moon is a star.", where=tuesday)
    fixes = fix(
        edit(),
        FIX_CHECK,
        blank_answer(),
        edit(tuesday, "The Moon is a star.", "The Moon is a moon.", 2),
    )
    res, provider = go(audit(finding(), moon), fixes, "{}", "{}", audit(finding()), FIX_BOTH, audit(),
                       week=week)  # fmt: skip
    assert not provider.script and res.week.days[1].worksheets[0].data["passage"].endswith(
        "a moon."
    )
    again = provider.requests[-2].messages[0]["content"]
    assert "1. FALSE" in again and "2. " not in again.split("RULES")[0]  # only Monday's is left
    assert [f["outcome"] for f in res.run.audit["findings"]] == ["fixed", "fixed"]
    assert stored(res)[1] == "ready"


# ── an outage or the budget never loses the week ──


@pytest.mark.parametrize("fault", [LLMAuthError("no"), RuntimeError("bug")])
def test_an_audit_that_cannot_run_saves_the_week_as_not_audited(env, fault):  # noqa: F811
    res, _ = go(fault)
    assert res.ok and stored(res) == (WeekDoc.model_validate(false_week()), "ready")
    assert res.run.audit["status"] == "not_audited" and not res.run.audit["held"]
    assert res.run.warnings[0].startswith("Fact check did not run")
    assert type(fault).__name__ in res.run.audit["errors"][0]


def test_a_failed_fix_keeps_the_week_and_holds_it(env):  # noqa: F811
    res, _ = go(audit(finding()), LLMAuthError("no"))
    assert stored(res)[1] == "held" and res.run.audit["findings"][0]["outcome"] == "not_fixed"


def test_a_fix_nobody_checked_again_is_undone_and_the_week_held(env):  # noqa: F811
    res, _ = go(audit(finding()), FIX_BOTH, LLMAuthError("no"))
    week, status = stored(res)
    assert status == "held" and week == WeekDoc.model_validate(false_week())
    [f] = res.run.audit["findings"]
    assert f["outcome"] == "not_fixed" and f["changes"] == [] and len(f["undone"]) == 2
    assert "The fix was undone" in res.run.warnings[0]


def test_undoing_the_second_round_keeps_the_first(env):  # noqa: F811
    one = "The Sun is a planet too."
    first = fix(edit(new=one), FIX_CHECK)
    res, _ = go(
        audit(finding()), first, audit(finding(one)), fix(edit(old=one)), LLMAuthError("no")
    )
    week, status = stored(res)
    assert passage(week).endswith(one) and status == "held"  # the last text that was audited
    [f] = res.run.audit["findings"]
    assert len(f["changes"]) == 2 and len(f["undone"]) == 1


@pytest.mark.parametrize(
    "calls,outcome,status",
    [(2, None, "ready"), (3, "not_fixed", "held"), (4, "not_fixed", "held")],
)
def test_a_run_at_its_spending_cap_still_saves_its_week(env, calls, outcome, status):  # noqa: F811
    """The cap is reached before the audit, before the fix, or before the second audit."""
    res, _ = go(audit(finding()), FIX_BOTH, audit(), cost=1.0, max_cost_usd=calls)
    assert res.ok and res.saved and stored(res)[1] == status
    a = res.run.audit
    assert CostCapExceeded.__name__ in a["errors"][0] and "spending limit" in a["stopped"]
    assert [f["outcome"] for f in a["findings"]] == ([outcome] if outcome else [])
    assert passage(res.week).endswith(FALSE)  # nothing unaudited went out


def test_the_writing_cannot_spend_what_the_audit_needs(env):  # noqa: F811
    """Two dollars of writing under a $3 cap: a third writing call would eat the audit's share."""
    broken = mutate(lambda w: w["days"][0].pop("title"))
    res, provider = go(week=broken, cost=1.0, max_cost_usd=3)
    assert res.status == "budget_exceeded" and len(provider.requests) == 2
    assert "set aside" in res.errors[0]
    res, provider = go(text(good_week()), week=broken, cost=1.0, max_cost_usd=3, mode="off")
    assert res.ok  # nothing is set aside when there is no audit


@pytest.mark.parametrize(
    "failures",
    [
        [LLMBadRequest("HTTP 404: no endpoints")],
        [LLMAuthError("no")],
        [LLMServerError("503")] * 3,
        ["not json", "still not json"],
        [json.dumps({"claims": 0, "findings": []})] * 2,  # it read nothing
        [audit(*[finding(type_="misleading")] * 31)],  # it lists everything, right or wrong
        [RuntimeError("bug")],
    ],
    ids=["404", "auth", "down", "unparseable", "no claims", "too many", "bug"],
)
def test_the_fallback_reads_the_week_whatever_went_wrong(env, failures):  # noqa: F811
    res, provider = go(*failures, audit(), models=BACKUP)
    assert not provider.script
    assert res.run.audit["status"] == "passed" and res.run.audit["read_by"] == ["test/backup"]
    assert [r.model for r in provider.requests[2:]] == ["test/auditor"] * len(failures) + [
        "test/backup"
    ]
    assert res.run.audit["errors"][0].startswith("test/auditor: ")


def test_the_fallback_is_not_tried_when_the_money_is_gone(env):  # noqa: F811
    res, provider = go(audit(), models=BACKUP, cost=1.0, max_cost_usd=2)
    assert len(provider.requests) == 2 and res.run.audit["status"] == "not_audited"


def test_the_last_backup_reads_the_week_when_the_first_fails_too(env):  # noqa: F811
    res, _ = go(LLMAuthError("no"), LLMAuthError("no"), audit(), models=BACKUP)
    a = res.run.audit
    assert (a["auditor"], a["read_by"], a["status"]) == ("test/auditor", ["test/last"], "passed")


def test_a_week_every_model_fails_on_is_not_audited(env):  # noqa: F811
    res, _ = go(*[LLMAuthError("no")] * 3, models=BACKUP)
    assert res.run.audit["status"] == "not_audited" and stored(res)[1] == "ready"


def test_findings_count_even_without_a_claims_number(env):  # noqa: F811
    bare_reply = json.dumps({"findings": [finding()]})
    res, provider = go(bare_reply, FIX_BOTH, audit())
    assert not provider.script and res.run.audit["findings"][0]["outcome"] == "fixed"


def many(n=31, type_="false"):
    return audit(*[finding(f"{FALSE} {i}", type_) for i in range(n - 1)], finding(type_=type_))


def broken_json_type():
    return json.dumps({"claims": 3, "findings": [finding(confidence="certain")]})


@pytest.mark.parametrize(
    "replies",
    [
        [many(), LLMAuthError("no"), LLMAuthError("no")],
        [LLMAuthError("no"), many(), LLMAuthError("no")],
        [*[broken_json_type()] * 2, LLMAuthError("no"), LLMAuthError("no")],
        [broken_json_type(), "junk", LLMAuthError("no"), LLMAuthError("no")],
        [broken_json_type(), LLMAuthError("no"), LLMAuthError("no"), LLMAuthError("no")],
    ],
    ids=["first", "second", "wrong shape", "then junk", "then an outage"],
)
def test_what_an_unusable_audit_called_false_holds_the_week(env, replies):  # noqa: F811
    """No model gave an answer to trust, but one said something is false: a person looks."""
    res, provider = go(*replies, models=BACKUP)
    assert not provider.script and res.ok
    assert res.run.audit["status"] == "not_audited" and stored(res)[1] == "held"
    assert res.run.warnings[0].startswith("Fact check did not run")
    assert any(f"“{FALSE}” That is false." in w for w in res.run.warnings)
    assert len([w for w in res.run.warnings if w.startswith("Fact check")]) <= 32


def test_an_unusable_audit_with_nothing_false_does_not_hold(env):  # noqa: F811
    res, _ = go(many(type_="misleading"))
    assert res.run.audit["status"] == "not_audited" and stored(res)[1] == "ready"


def test_an_unusable_audit_is_forgotten_when_a_backup_answers(env):  # noqa: F811
    res, _ = go(many(), audit(), models=BACKUP)
    assert res.run.audit["status"] == "passed" and stored(res)[1] == "ready"


def test_an_unusable_audit_holds_when_the_money_runs_out_after_it(env):  # noqa: F811
    res, _ = go(many(), models=BACKUP, cost=1.0, max_cost_usd=3)
    assert stored(res)[1] == "held"


def test_an_unusable_answer_is_asked_for_once_more(env):  # noqa: F811
    res, provider = go(json.dumps({"claims": 0, "findings": []}), audit())
    assert res.run.audit["status"] == "passed"
    assert "claims is 0" in provider.requests[3].messages[-1]["content"]


# ── the child's name ──


def test_the_name_is_hidden_and_the_fix_lands_in_the_real_text(env):  # noqa: F811
    said = "Ada knows the Sun is a planet."

    def fn(w):
        w["days"][0]["worksheets"][0]["data"]["passage"] = f"Nova looks up. {said} ADA waves."
        w["days"][0]["title"] = "Ada’s Monday, with Adams"

    masked = said.replace("Ada", "{{student_name}}")
    better = "Ada knows the Sun is a star."
    res, provider = go(
        audit(finding(masked)), fix(edit(old=said, new=better)), audit(), week=mutate(fn)
    )
    first, asked, again = provider.requests[2:]
    for request in (first, again):
        sent = json.dumps(request.messages, ensure_ascii=False)
        assert "Ada" not in sent.replace("Adams", "") and "ADA" not in sent
        assert "{{student_name}}’s Monday, with Adams" in sent
    assert said in asked.messages[0]["content"]  # the writer edits the text as it is
    assert passage(res.week) == f"Nova looks up. {better} ADA waves."
    assert res.week.days[0].title == "Ada’s Monday, with Adams"
    assert res.run.audit["findings"][0]["outcome"] == "fixed"
    assert "Ada" not in json.dumps(res.run.audit)


@pytest.mark.parametrize("typed", ["will", "Will", "WILL"])
def test_a_name_that_is_also_a_word(typed):
    from authoring.audit import NameMask

    text = "Will looks up. WILL it rain? It will. Willow, Will’s dog, will bark."
    token = "{{student_name}}"
    assert NameMask(typed).hide(text) == (
        f"{token} looks up. {token} it rain? It will. Willow, {token}’s dog, will bark."
    )
    assert NameMask(typed).show(f"{token} waves.") == "Will waves."


def test_the_name_mask_knows_two_part_names():
    from authoring.audit import NameMask

    for typed in ("mary-jane", "Mary-jane", "Mary-Jane"):
        assert NameMask(typed).hide("Mary-Jane and MARY-JANE") == (
            "{{student_name}} and {{student_name}}"
        )


def test_the_auditor_is_told_what_the_placeholder_is(env):  # noqa: F811
    _res, provider = go(audit())
    sent = provider.requests[2].messages[1]["content"]
    assert '"{{student_name}}" stands for a child\'s first name' in sent


# ── what the child reads or hears ──


def test_what_counts_as_text_the_child_sees():
    from authoring.audit_findings import report_from
    from authoring.text_edits import text_fields

    doc = good_week()
    doc["title"] = "The Sun is a planet week"
    doc["teacher_guide"]["days"][0]["blocks"][1] = {
        "style": "say", "paragraphs": ["Whales are big fish."],
    }  # fmt: skip
    doc["teacher_guide"]["days"][1]["blocks"][1]["paragraphs"] = ["Frogs are birds."]
    doc["prep_checks"][0]["prompt"] = "Sit down.\nSay: “Bats are blind.” Bees are flies."
    doc["prep_checks"][1]["prompt"] = "Listen for this: snakes are worms."

    def seen(quote, where=""):
        raw = {**finding(quote, "misleading", where=where), "audit": 1}
        return report_from(doc, dict(text_fields(doc)), raw)["child_sees"]

    assert seen("The Sun is a planet week") and seen("Whales are big fish.")
    assert seen("Bats are blind.") and seen("Nova looks at the sky.")
    assert not seen("Frogs are birds.") and not seen("snakes are worms")


# ── the writer's reply ──


def test_an_edit_for_a_finding_that_does_not_exist_is_refused_and_recorded(env):  # noqa: F811
    stray = edit("/days/1/title", "Tuesday lesson", "Something else", 7)
    res, _ = go(audit(finding()), fix(edit(), FIX_CHECK, stray), audit())
    assert res.week.days[1].title == "Tuesday lesson"
    [refused] = res.run.audit["refused_edits"]
    assert refused["finding"] == 7 and "no finding with that number" in refused["why"]


def test_the_fix_leaves_each_writer_its_own_limits(env):  # noqa: F811
    _res, provider = go(audit(finding()), FIX_BOTH, audit())
    assert provider.requests[3].max_tokens == provider.requests[1].max_tokens


# ── the switch, the config and the text helpers ──


def test_the_switch(env, monkeypatch):  # noqa: F811
    monkeypatch.delenv("AUTHOR_AUDIT")
    assert audit_mode(None) == "repair" == audit_mode("nonsense")
    monkeypatch.setenv("AUTHOR_AUDIT", "Flag")
    assert audit_mode(None) == "flag" and audit_mode("off") == "off"
    res, provider = go(mode="off")
    assert len(provider.requests) == 2 and res.run.audit["status"] == "off"


def test_the_audit_task_leaves_room_to_answer():
    cfg = task_config("audit", env={})
    assert cfg.model == "google/gemini-4-hydrogen"
    client = LLMClient(ScriptedProvider(), env={})
    assert auditors(client) == [
        "google/gemini-4-hydrogen", "google/gemini-4-neon", "mistralai/mistral-large-4-0",
    ]  # fmt: skip
    assert cfg.max_tokens >= 30000 and cfg.temperature is None and cfg.timeout_s >= 300


def test_the_auditor_reads_numbers_too():
    week = WeekDoc.model_validate(good_week()).model_dump(mode="json")
    week["days"][0]["worksheets"][0]["data"]["shape"] = {"type": "triangle"}
    lines = reader_text(week).splitlines()
    assert "/days/0/worksheets/0/data/shape/type: triangle" in lines
    assert "/days/0/worksheets/1/data/problems/0/operand_one: 4" in lines
    assert not any("/standards" in line or "/kind:" in line for line in lines)
    assert "{text}" in TASK


def test_short_answers_match_whole_words_only():
    assert has_quote("There are 7 eggs.", "7") and not has_quote("There are 17 eggs.", "7")
    assert not has_quote("It is 7.5 cm", "7") and has_quote("It is “7”.", "7")
    doc = good_week()
    at = "/days/0/worksheets/1/answers/0/answer"
    assert locate(doc, "7", f"Monday key ({at})") == ([at], True)
    assert locate(doc, "7", f"Monday key ({at[1:]}, also elsewhere)") == ([at], True)
    assert locate(doc, "7", "Monday worksheet 2 answer key") == ([at], True)
    everywhere = [p for p, _ in places_quoting(doc, "7")]
    assert len(everywhere) == 5 and locate(doc, "7", "somewhere") == (everywhere, False)
    assert locate(doc, "7", "Monday answer key", places=3) == (everywhere, False)
    fields = {"/p": f"Look! {SPIDERS}", "/days/0/worksheets/0/answers/0/answer": "the red bird"}
    assert is_statement(SPIDERS, fields) and not is_statement("1 hour 25 minutes", fields)
    assert not is_statement("the red bird", fields) and not is_statement("Look", fields)


def test_a_wrong_idea_the_guide_warns_about_need_not_change():
    doc = good_week()
    spot = "/teacher_guide/days/0/blocks/2/paragraphs/0"
    doc["teacher_guide"]["days"][0]["blocks"][2]["paragraphs"] = [f"Some say: {FALSE}"]
    doc["days"][0]["worksheets"][0]["data"]["passage"] = FALSE
    assert locate(doc, FALSE, "Monday passage") == ([PASSAGE], True)
    assert locate(doc, FALSE, f"{PASSAGE} and {spot}") == ([PASSAGE, spot], True)


def test_two_findings_with_the_same_short_words_stay_two(env):  # noqa: F811
    key = "/days/{}/worksheets/1/answers/0/answer"
    res, _ = go(
        audit(finding("7", where=key.format(0)), finding("7", where=key.format(1))),
        fix(kept=[{"finding": 1, "reason": "4 + 3 is 7."}, {"finding": 2, "reason": "Same."}]),
    )
    assert [f["label"].split()[0] for f in res.run.audit["findings"]] == ["Monday", "Tuesday"]


def test_edits_that_do_not_fit_are_refused_one_by_one():
    from authoring.audit import Edit

    week = WeekDoc.model_validate(false_week())
    edits = [
        Edit(**edit("/days/0/worksheets/0/kind", "readingWorksheet", "x")),
        Edit(**edit(old="not there")),
        Edit(**edit(old="s", new="z")),
        Edit(**edit("/days/0/title", "Monday lesson", "")),
        Edit(**edit()),
    ]
    after, applied = apply_edits(week, edits)
    assert len(applied.done) == 1 and len(applied.refused) == 4
    assert passage(after).endswith("The Sun is a star.")


def test_related_places_find_the_same_claim_elsewhere():
    places = related_places(false_week(), FALSE, {PASSAGE})
    assert places[0][0] == PROMPT and PASSAGE not in dict(places)


def test_related_places_find_the_claim_in_other_words():
    """ "Cut meat" says "ate other animals" again; only the reason has the shared words."""

    def fn(w):
        w["prep_checks"][3]["pass_criteria"] = "The beak helped Triceratops cut meat."

    quote, why = "Triceratops ate other animals.", "Its beak was for cutting plants, not meat."
    at = "/prep_checks/3/pass_criteria"
    assert at not in dict(related_places(mutate(fn), quote, set()))
    assert related_places(mutate(fn), quote, set(), about=why)[0][0] == at
