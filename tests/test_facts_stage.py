"""AUTHOR_FACTS in the week author: the bank in the brief, the checks, the sentence repair and
what happens when any of them fails. Stubbed models only; no network."""

# ruff: noqa: F811 - the env fixture is imported, then named as a test argument

from __future__ import annotations

import json

import pytest

import facts.stage
from authoring import author_week
from facts.bank import RULE_ONE, Fact, FactBank
from facts.stage import facts_mode
from llm import LLMClient
from llm.errors import LLMBadRequest
from tests.authoring_fixtures import STANDARDS, good_plan, mutate, text
from tests.fact_stubs import FactModels, src
from tests.llm_provider_fakes import ScriptedProvider
from tests.test_authoring_ladder import Router, standard, unit
from tests.test_authoring_pipeline import ENV, STUDENT, TENANT, env  # noqa: F401

SMOKE, DROPS = "Clouds are made of white smoke.", "Clouds are made of tiny water drops."
PASSAGE = "/days/0/worksheets/0/data/passage"
FIX = {"edits": [{"where": PASSAGE, "old": SMOKE, "new": DROPS}]}


PAGE = src("s1", "nasa", "Clouds hold drops of water.")


def smoky(week: dict) -> None:
    week["days"][0]["worksheets"][0]["data"]["passage"] = f"Nova looks at the sky. {SMOKE}"


def bank() -> FactBank:
    quote = {"source": "s1", "text": "drops of water", "found": True, "publisher": "nasa"}
    fact = Fact("f01", DROPS, [quote], "verified", rule=RULE_ONE)
    return FactBank("Weather", "grade 2", "now", [PAGE.summary()], [fact], [])


def false(sentence: str) -> bool:
    return "white smoke" in sentence or "thick smoke" in sentence


def models(other, **rules) -> FactModels:
    """The checks call a sentence about smoke false, on the evidence of f01."""
    says = {
        "claim": lambda item: "fact" if "loud" in item else "story",
        "judge": lambda item: "contradicted f01: not smoke" if false(item) else "supported f01",
        "confirm": lambda item: (
            "false: drops" if false(item.split(">>>")[1].split("<<<")[0]) else "fine"
        ),
    }
    return FactModels(other=other, **{**says, **rules})


@pytest.fixture(autouse=True)
def built(monkeypatch):
    asked = []
    monkeypatch.setattr(
        facts.stage, "build_bank", lambda *a: asked.append(a[1:]) or (bank(), [PAGE])
    )
    monkeypatch.setattr("facts.checks.fetch_article", lambda title: None)
    return asked


def go(provider, mode, *, extra=None, **kw):
    client = LLMClient(provider, env={**ENV, **(extra or {})}, sleep=lambda _s: None)
    args = dict(client=client, facts=mode, save=False, review="off", page_check="off")
    return author_week(TENANT, STUDENT, "Weather", STANDARDS, **{**args, **kw})


def scripted(*replies, **rules):
    return models(ScriptedProvider(text(good_plan()), text(mutate(smoky)), *replies), **rules)


def test_off_is_the_default_and_changes_nothing(env, built):
    assert facts_mode() == "off" and facts_mode("nonsense") == "off"
    provider = scripted()
    res = go(provider, None)
    assert res.ok and res.run.facts == {"mode": "off"} and not built
    assert len(provider.requests) == 2 and res.week_before_facts is None
    assert "FACT BANK" not in provider.requests[0].messages[1]["content"]


def test_flag_writes_from_the_bank_and_records_without_changing_the_week(env, built):
    provider = scripted()
    res = go(provider, "flag")
    assert res.ok and res.run.facts["status"] == "ran"
    assert built == [("Weather", "grade 2", [f"desc of {s}" for s in STANDARDS])]
    for request in provider.other.requests:  # the plan and the week
        assert DROPS in request.messages[1]["content"]
    assert SMOKE in res.week.days[0].worksheets[0].data["passage"]
    assert [f["sentence"] for f in res.run.facts["flags"]] == [SMOKE]
    assert any(SMOKE in w for w in res.run.warnings) and res.run.facts["repairs"] == []


def test_repair_replaces_only_the_failing_sentence(env):
    res = go(scripted(json.dumps(FIX)), "repair")
    assert res.ok, res.errors
    want = mutate(smoky)
    want["days"][0]["worksheets"][0]["data"]["passage"] = f"Nova looks at the sky. {DROPS}"
    got = res.week.model_dump(mode="json", exclude_unset=True)
    assert got["days"][0]["worksheets"][0]["data"] == want["days"][0]["worksheets"][0]["data"]
    assert SMOKE in res.week_before_facts.days[0].worksheets[0].data["passage"]
    f = res.run.facts
    assert [r["outcome"] for r in f["repairs"]] == ["kept"] and f["flags"] == []
    assert f["repairs"][0]["edits"] == [{"where": PASSAGE, "before": SMOKE, "after": DROPS}]
    assert [c["contradicted"] for c in f["checks"]] == [1, 0]
    assert f["cost_usd"]["checks"] > 0 and f["cost_usd"]["repairs"] == 0.001
    assert res.run.cost_usd == pytest.approx(sum(c["cost_usd"] for c in res.run.calls))


def test_repair_works_on_a_week_written_day_by_day(env, monkeypatch):
    monkeypatch.setenv("AUTHOR_REPAIR_SCOPE", "day")

    def answer(kind, day, n):
        return standard(kind, day, n, days={"Monday": lambda n: unit(0, mutate(smoky))})

    class Writer(Router):
        def complete(self, request):
            if "fact check against trusted sources" in request.messages[0]["content"]:
                return ScriptedProvider(json.dumps(FIX)).complete(request)
            return super().complete(request)

    res = go(models(Writer(answer)), "repair", pipeline="days")
    assert res.ok, res.errors
    assert res.run.pipeline == "days" and res.run.fallback == ""
    assert DROPS in res.week.days[0].worksheets[0].data["passage"]
    assert res.run.facts["flags"] == []


def breaks(week: dict) -> None:
    week["days"][0]["worksheets"][0]["data"]["passage"] = f"Nova looks at the sky. {DROPS}"


SUM = "/days/0/worksheets/1/answers/0/answer"
BREAK = {"edits": [*FIX["edits"], {"where": SUM, "old": "7", "new": "8"}]}


def test_an_edit_that_breaks_a_page_goes_through_that_days_repair(env):
    provider = scripted(json.dumps(BREAK), unit(0, mutate(breaks)))
    res = go(provider, "repair")
    assert res.ok and res.run.facts["repairs"][0]["structure"] == "an edit broke the structure"
    assert DROPS in res.week.days[0].worksheets[0].data["passage"]
    assert res.week.days[0].worksheets[1].answers[0].answer == "7"
    assert "REPAIR ONE DAY" in provider.other.requests[-1].messages[-1]["content"]
    assert res.run.facts["cost_usd"]["repairs"] == 0.002


def test_a_break_that_cannot_be_mended_is_undone_and_the_week_kept(env):
    still_wrong = unit(
        0, mutate(lambda w: w["days"][0]["worksheets"][1]["answers"][0].update(answer="8"))
    )
    provider = scripted(json.dumps(BREAK), still_wrong, still_wrong)
    res = go(provider, "repair")
    assert res.ok and "undone" in res.run.facts["repairs"][0]["outcome"]
    assert res.week == res.week_before_facts and len(res.run.facts["flags"]) == 1
    assert not provider.other.script  # two day repairs, and never the whole week


def test_two_rounds_at_most_then_flags(env):
    same = {"edits": [{"where": PASSAGE, "old": "Nova looks at the sky.", "new": "Nova looks up."}]}
    again = {"edits": [{"where": PASSAGE, "old": "Nova looks up.", "new": "Nova looks far up."}]}
    provider = scripted(json.dumps(same), json.dumps(again), json.dumps(FIX))
    res = go(provider, "repair")
    assert res.ok and len(res.run.facts["repairs"]) == 2 and len(provider.other.script) == 1
    assert [f["result"] for f in res.run.facts["flags"]] == ["contradicted"]


def test_a_repair_that_leaves_more_false_sentences_is_undone(env):
    worse = {
        "edits": [{"where": PASSAGE, "old": SMOKE, "new": f"{SMOKE} Big clouds are thick smoke."}]
    }
    res = go(scripted(json.dumps(worse)), "repair")
    assert res.ok and "more false" in res.run.facts["repairs"][0]["outcome"]
    assert res.week == res.week_before_facts


@pytest.mark.parametrize("bad", ["not json", LLMBadRequest("HTTP 400")])
def test_a_failed_repair_call_keeps_the_week(env, bad):
    res = go(scripted(bad, bad), "repair")
    assert res.ok and res.week == res.week_before_facts and len(res.run.facts["flags"]) == 1


def test_no_bank_still_writes_the_week(env, monkeypatch):
    def fail(*a):
        raise ValueError("no source could be fetched")

    monkeypatch.setattr(facts.stage, "build_bank", fail)
    provider = scripted()
    res = go(provider, "repair")
    assert res.ok and res.run.facts["status"].startswith("no bank") and len(provider.requests) == 2


def test_running_out_of_budget_in_the_checks_keeps_the_week(env):
    res = go(scripted(), "repair", max_cost_usd=0.002)
    assert res.ok and res.run.facts["status"].startswith("stopped: CostCapExceeded")
    assert res.week == res.week_before_facts


def test_a_kept_bank_is_reused_for_the_same_topic_grade_and_standards(env, built, monkeypatch):
    monkeypatch.setenv("FACT_BANK_DIR", str(env / "banks"))
    first, second = go(scripted(), "flag"), go(scripted(), "flag")
    assert len(built) == 1
    assert [r.run.facts["bank"]["reused"] for r in (first, second)] == [False, True]
    assert second.run.facts["bank"]["verified"] == 1
