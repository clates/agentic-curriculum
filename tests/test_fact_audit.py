"""The fact audit: findings go back to the writer sentence by sentence; what stays false is held."""

from __future__ import annotations

import json

import pytest

from authoring import author_week
from authoring.audit import TASK, audit_mode, reader_text
from authoring.text_edits import apply_edits, has_quote, places_quoting, related_places
from llm import LLMClient
from llm.config import task_config
from llm.errors import CostCapExceeded, LLMAuthError, LLMServerError
from tests.authoring_fixtures import STANDARDS, good_plan, good_week, mutate, text
from tests.llm_provider_fakes import ScriptedProvider
from tests.test_authoring_pipeline import ENV, STUDENT, TENANT, env  # noqa: F401
from weekdoc import WeekDoc

PASSAGE = "/days/0/worksheets/0/data/passage"
FALSE = "The Sun is a planet."
PROMPT = "/prep_checks/0/prompt"


def false_week() -> dict:
    """Monday's passage says a false thing, and the first prep check says it again."""

    def fn(w):
        w["days"][0]["worksheets"][0]["data"]["passage"] = f"Nova looks at the sky.\n\n{FALSE}"
        w["prep_checks"][0]["prompt"] = "Say: the Sun is a planet. Ask what the sky looks like."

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


FIX_BOTH = fix(edit(), edit(PROMPT, "Say: the Sun is a planet.", "Say: the Sun is a star."))


def go(*script, mode="repair", week=None, cost=0.001, **kw):
    provider = ScriptedProvider(text(good_plan()), text(week or false_week()), *script, cost=cost)
    client = LLMClient(provider, env=ENV, sleep=lambda _s: None)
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
    _res, provider = go(audit(finding()), FIX_BOTH, audit())
    req = provider.requests[3]
    assert req.model == ENV["LLM_MODEL_AUTHOR"]
    ask = req.messages[0]["content"]
    assert "The Sun is a star." in ask and "FOUND IN" in ask and PASSAGE in ask
    assert PROMPT in ask.split("OTHER PLACES:")[1]


def test_a_second_round_fixes_what_the_first_did_not(env):  # noqa: F811
    bad = fix(edit(new="The Sun is a planet, a big one."))
    again = finding("The Sun is a planet, a big one.")
    good = fix(edit(old="The Sun is a planet, a big one."))
    res, provider = go(audit(finding()), bad, audit(again), good, audit())
    assert res.run.audit["status"] == "passed" and res.run.audit["rounds"] == 2
    assert passage(res.week).endswith("The Sun is a star.")


# ── what does not go back to the writer ──


@pytest.mark.parametrize("type_", ["misleading", "inconsistent"])
def test_a_less_sure_finding_is_only_a_warning(env, type_):  # noqa: F811
    res, provider = go(audit(finding(type_=type_, confidence="medium")))
    assert len(provider.requests) == 3 and stored(res)[1] == "ready"
    assert res.run.audit["status"] == "passed"
    assert res.run.warnings[0].startswith(f"Fact check: Monday · Monday reading: “{FALSE}”")
    assert "not sure enough" in res.run.warnings[0]


def test_a_false_finding_goes_back_at_any_confidence(env):  # noqa: F811
    res, _ = go(audit(finding(confidence="low")), FIX_BOTH, audit())
    assert res.run.audit["findings"][0]["outcome"] == "fixed"


def test_an_unfixed_misleading_statement_warns_but_does_not_hold(env):  # noqa: F811
    keep = fix(kept=[{"finding": 1, "reason": "A fair simplification."}])
    res, _ = go(audit(finding(type_="misleading")), keep)
    assert res.run.audit["status"] == "unresolved" and stored(res)[1] == "ready"


# ── a false statement that survives is held ──


def test_a_kept_statement_is_recorded_with_its_reason_and_held(env):  # noqa: F811
    keep = fix(kept=[{"finding": 1, "reason": "It is a story."}])
    res, provider = go(audit(finding()), keep)
    assert res.ok and res.saved and len(provider.requests) == 4  # no second ask, no new audit
    assert stored(res)[1] == "held" and res.run.audit["held"]
    assert res.run.audit["findings"][0]["outcome"] == "kept"
    assert "The writer kept it: It is a story." in res.run.warnings[0]


def test_a_statement_still_false_after_two_rounds_is_held(env):  # noqa: F811
    def bad(old, new):
        return fix(edit(old=old, new=new))

    one, two = "The Sun is a planet too.", "The Sun is one big planet."
    res, provider = go(
        audit(finding()), bad(FALSE, one), audit(finding(one)), bad(one, two), audit(finding(two)),
    )  # fmt: skip
    assert not provider.script and res.run.audit["rounds"] == 2
    assert stored(res)[1] == "held" and res.run.audit["status"] == "unresolved"
    assert any("That is false" in w for w in res.run.warnings)


def test_an_edit_elsewhere_does_not_count_as_the_fix(env):  # noqa: F811
    only_check = fix(edit(PROMPT, "Say: the Sun is a planet.", "Say: the Sun is a star."))
    res, _ = go(audit(finding()), only_check, audit(), only_check)
    assert res.run.audit["findings"][0]["outcome"] == "not_fixed" and stored(res)[1] == "held"


def test_a_contradiction_settled_by_changing_its_other_side_is_fixed(env):  # noqa: F811
    clash = finding("Say: the Sun is a planet.", "inconsistent", where=PROMPT)
    keep = [{"finding": 2, "reason": "It matches now."}]
    res, _ = go(audit(finding(), clash), fix(edit(), kept=keep), audit())
    assert [f["outcome"] for f in res.run.audit["findings"]] == ["fixed", "fixed"]
    assert res.run.audit["findings"][1]["note"] == "It matches now."  # its reason stays recorded
    assert res.run.audit["status"] == "passed" and stored(res)[1] == "ready"


def test_a_kept_false_statement_stays_open_even_if_the_next_audit_misses_it(env):  # noqa: F811
    other = finding("Say: the Sun is a planet.", where=PROMPT)
    half = fix(
        edit(PROMPT, "Say: the Sun is a planet.", "Say: the Sun is a star.", 2),
        kept=[{"finding": 1, "reason": "It is a story."}],
    )
    res, _ = go(audit(finding(), other), half, audit())
    assert [f["outcome"] for f in res.run.audit["findings"]] == ["kept", "fixed"]
    assert stored(res)[1] == "held"


def test_a_statement_found_twice_is_not_fixed_because_a_third_audit_misses_it(env):  # noqa: F811
    """Round 1 changes the sentence and it is still false; round 2 changes only something else."""
    worse = "The Sun is a planet, a big one."
    other = finding("Say: the Sun is a planet.", where=PROMPT)
    res, provider = go(
        audit(finding()),
        fix(edit(new=worse)),
        audit(finding(worse), other),
        fix(edit(PROMPT, "Say: the Sun is a planet.", "Say: the Sun is a star.", 2)),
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
    assert passage(res.week).endswith("It is sunny.") and res.run.audit["status"] == "passed"


def test_a_fix_that_cannot_be_made_whole_is_dropped_and_the_week_held(env):  # noqa: F811
    broken = fix(edit(), blank_answer())
    res, _ = go(audit(finding()), *[broken, "{}", "{}"] * 2)
    assert res.ok and res.saved and passage(res.week).endswith(FALSE)
    assert res.week.days[0].worksheets[1].answers[0].answer == "7"
    assert stored(res)[1] == "held" and res.run.audit["findings"][0]["changes"] == []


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


def test_a_fix_nobody_checked_again_is_kept_and_held(env):  # noqa: F811
    res, _ = go(audit(finding()), FIX_BOTH, LLMAuthError("no"))
    week, status = stored(res)
    assert status == "held" and passage(week).endswith("The Sun is a star.")
    assert res.run.audit["findings"][0]["outcome"] == "unconfirmed"
    assert "was not checked again" in res.run.warnings[0]


@pytest.mark.parametrize(
    "calls,outcome,status",
    [(2, None, "ready"), (3, "not_fixed", "held"), (4, "unconfirmed", "held")],
)
def test_a_run_at_its_spending_cap_still_saves_its_week(env, calls, outcome, status):  # noqa: F811
    """The cap is reached before the audit, before the fix, or before the second audit."""
    res, _ = go(audit(finding()), FIX_BOTH, audit(), cost=1.0, max_cost_usd=calls)
    assert res.ok and res.saved and stored(res)[1] == status
    a = res.run.audit
    assert CostCapExceeded.__name__ in a["errors"][0] and "spending limit" in a["stopped"]
    assert [f["outcome"] for f in a["findings"]] == ([outcome] if outcome else [])


def test_the_fallback_model_audits_when_the_first_is_down(env, monkeypatch):  # noqa: F811
    monkeypatch.delenv("LLM_MODEL")
    monkeypatch.delenv("OPENAI_MODEL")
    monkeypatch.setenv("LLM_RETRY_ATTEMPTS", "1")
    down = [LLMServerError("503")] * 8

    class Provider(ScriptedProvider):
        def complete(self, request):
            if request.model == "google/gemini-4-hydrogen":
                self.requests.append(request)
                raise down.pop()
            return super().complete(request)

    provider = Provider(text(good_plan()), text(good_week()), audit())
    client = LLMClient(provider, env=ENV, sleep=lambda _s: None)
    res = author_week(TENANT, STUDENT, "Weather", STANDARDS, client=client, audit="repair")
    assert res.run.audit["status"] == "passed"
    assert res.run.audit["models"] == ["anthropic/claude-opus-5.5"]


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
    assert (cfg.model, cfg.fallback_model) == (
        "google/gemini-4-hydrogen", "anthropic/claude-opus-5.5",
    )  # fmt: skip
    assert cfg.max_tokens >= 30000 and cfg.temperature is None and cfg.timeout_s >= 300


def test_the_auditor_reads_numbers_too():
    lines = reader_text(WeekDoc.model_validate(good_week())).splitlines()
    assert "/days/0/worksheets/1/data/problems/0/operand_one: 4" in lines
    assert not any("/standards" in line or "/kind:" in line for line in lines)
    assert "{text}" in TASK


def test_short_answers_match_whole_words_only():
    assert has_quote("There are 7 eggs.", "7") and not has_quote("There are 17 eggs.", "7")
    assert not has_quote("It is 7.5 cm", "7") and has_quote("It is “7”.", "7")
    doc = good_week()
    at = "/days/0/worksheets/1/answers/0/answer"
    assert [p for p, _ in places_quoting(doc, "7", f"Monday key ({at})")] == [at]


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
