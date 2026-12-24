"""The fact bank and fact checks (src/facts), with stub models: no test makes a paid call."""

from __future__ import annotations

import json
import re

import pytest

from facts import sources
from facts.bank import (
    BankDraft,
    Fact,
    FactBank,
    Misconception,
    check_and_vote,
    excerpt,
    pattern_matches,
)
from facts.checks import FactChecker, feedback_text, resolve, retro_check, week_sentences
from facts.events import Caller, EventLog, OutOfCredit, SpendCapReached
from facts.hook import WeekFactHook
from facts.sources import Source, html_to_text, publisher_for
from facts.text import normalise, overlaps, quantities, quote_in, sentences
from facts.votes import CLAIM_SYSTEM, MATCH_SYSTEM, SUPPORT_SYSTEM, ask_batch, SMALL_MODELS
from llm import Completion, CompletionRequest, LLMClient, Usage
from llm.errors import LLMBadRequest

PAIR = ("google/gemma-4-26b-a4b-it", "mistralai/mistral-5-nano")


# ── text ────────────────────────────────────────────────────────────────────────────────────


def q(text):
    return quantities(text)[0]


@pytest.mark.parametrize(
    "said, fact, fits",
    [
        ("hundreds and hundreds of eggs", "1,000 to 7,000 eggs", False),
        ("thousands of eggs", "1,000 to 7,000 eggs", True),
        ("about a week", "3 to 6 days", True),
        ("a few weeks", "3 to 6 days", False),
        ("about 29 and a half days", "27.3 days", False),
        ("about 29 and a half days", "29.5 days", True),
        ("about 3 inches", "5.4 to 10.2 cm", True),
        ("about 239,000 miles", "238,855 miles", True),
        ("more than 100 Earths", "109 Earths", True),
        ("one sixth", "one-sixth", True),
    ],
)
def test_quantities_compare_in_one_unit(said, fact, fits):
    assert overlaps(q(said), q(fact)) is fits


def test_quantities_skip_years_and_the_word_one_alone():
    assert quantities("In 1969 the crew landed.") == []
    assert quantities("one of the eggs") == []
    assert [x.unit_class for x in quantities("two high tides a day")] == ["count", "time"]


def test_normalise_and_quote_in_ignore_quotes_dashes_and_spacing():
    page = "Green frogs (Lithobates clamitans) lay eggs that hatch 3\u20136 days later."
    assert quote_in("green frogs ( Lithobates clamitans ) lay eggs that hatch 3-6 days later", page)
    assert not quote_in("hatch in a week", page)
    assert normalise("\u201cHi\u201d  there") == '"hi" there'


def test_sentences_keep_closing_quotes_and_abbreviations():
    got = sentences('Pip said, "Hi there." Then he hopped. Dr. Lee came!\nNext line.')
    assert got == ['Pip said, "Hi there."', "Then he hopped.", "Dr. Lee came!", "Next line."]


# ── sources ─────────────────────────────────────────────────────────────────────────────────


def test_only_allowlisted_hosts_and_wikipedia_counts_once():
    assert publisher_for("https://simple.wikipedia.org/wiki/Frog").id == "wikipedia"
    assert publisher_for("https://en.wikipedia.org/wiki/Frog").id == "wikipedia"
    assert publisher_for("https://animaldiversity.org/accounts/Anura/").id == "adw"
    assert publisher_for("https://www.britannica.com/animal/frog") is None
    with pytest.raises(sources.FetchError):
        sources.fetch_source(
            {"url": "https://www.britannica.com/animal/frog"}, "science", source_id="s1"
        )


def test_html_text_keeps_main_drops_furniture_and_line_wraps():
    html = (
        "<html><title>T</title><nav>Menu</nav><main><h1>Green Frog</h1><p>Green frogs live\n"
        " in <i>ponds</i>.</p><script>x()</script></main><footer>F</footer></html>"
    )
    title, text = html_to_text(html)
    assert title == "T" and text == "Green Frog\nGreen frogs live in ponds."


def test_fetch_wikipedia_stores_revision_and_hash(monkeypatch):
    body = {
        "query": {
            "pages": [
                {
                    "title": "Tadpole",
                    "fullurl": "https://en.wikipedia.org/wiki/Tadpole",
                    "extract": "A tadpole is the larva of a frog.\n\n== References ==\nx",
                    "revisions": [{"revid": 42}],
                }
            ]
        }
    }
    seen = []
    monkeypatch.setattr(
        sources, "http_get", lambda url: seen.append(url) or json.dumps(body).encode()
    )
    src = sources.fetch_source({"wikipedia": "Tadpole"}, "science", source_id="s1")
    assert src.revision == "42" and src.text == "A tadpole is the larva of a frog."
    assert len(src.sha256) == 64 and "titles=Tadpole" in seen[0]


def test_base_url_redirects_every_request(monkeypatch):
    monkeypatch.setenv("FACT_SOURCE_BASE_URL", "http://127.0.0.1:9/stub")
    assert (
        sources._redirect("https://en.wikipedia.org/w/api.php?a=1")
        == "http://127.0.0.1:9/stub/en.wikipedia.org/w/api.php?a=1"
    )


def test_excerpt_keeps_the_lead_and_the_paragraphs_about_the_topic():
    paras = (
        ["Lead about frogs."]
        + [f"Filler {i} " * 30 for i in range(40)]
        + ["Tadpoles hatch from eggs after a few days in the warm water of the pond."]
    )
    got = excerpt("\n".join(paras), ["tadpole", "egg"], budget=600)
    assert got.startswith("Lead about frogs.") and "Tadpoles hatch from eggs after" in got


# ── stub models ─────────────────────────────────────────────────────────────────────────────


class StubModels:
    """Answers the three small-model questions by rule; records every request."""

    def __init__(self, *, support=None, claim=None, match=None, fail=None):
        self.support = support or (lambda statement, quote, model: "yes")
        self.claim = claim or (lambda sentence, model: "story")
        self.match = match or (lambda sentence, model: "none")
        self.fail = fail
        self.requests: list[CompletionRequest] = []

    def complete(self, request: CompletionRequest) -> Completion:
        self.requests.append(request)
        if self.fail:
            raise self.fail
        system, user = request.messages[0]["content"], request.messages[-1]["content"]
        items = re.split(r"(?m)^(\d+)\. ", user.split("SENTENCES:")[-1])
        numbered = {int(items[i]): items[i + 1].strip() for i in range(1, len(items), 2)}
        out = {}
        for n, item in numbered.items():
            if system == SUPPORT_SYSTEM:
                st = re.search(r"STATEMENT: (.*)\n", item + "\n").group(1)
                qu = re.search(r'QUOTE: "(.*)"', item, re.S).group(1)
                out[str(n)] = self.support(st, qu, request.model)
            elif system == CLAIM_SYSTEM:
                out[str(n)] = self.claim(item, request.model)
            elif system == MATCH_SYSTEM:
                out[str(n)] = self.match(item, request.model)
        return Completion(
            text=json.dumps(out),
            model=request.model,
            usage=Usage(prompt_tokens=10, completion_tokens=5, total_tokens=15, cost_usd=0.0001),
            latency_s=0.0,
            finish_reason="stop",
        )


def caller_for(provider, tmp_path=None, cap=1.0):
    client = LLMClient(provider, env={}, sleep=lambda _s: None)
    return Caller(client, EventLog(tmp_path / "events.jsonl" if tmp_path else None), cap_usd=cap)


def src(id_, publisher, text):
    return Source(
        id_, publisher, publisher, "host", "T", "https://x/" + id_, None, "now", "h", text
    )


def make_bank() -> FactBank:
    quotes = [
        {
            "source": "s1",
            "text": "Females lay 1,000 to 7,000 eggs.",
            "found": True,
            "supported": True,
        },
        {
            "source": "s2",
            "text": "A clutch holds 1,000 to 7,000 eggs.",
            "found": True,
            "supported": True,
        },
    ]
    gills = [
        {
            "source": "s1",
            "text": "Gills take in oxygen dissolved in water.",
            "found": True,
            "supported": True,
        },
        {"source": "s2", "text": "Tadpoles breathe with gills.", "found": True, "supported": True},
    ]
    return FactBank(
        topic="Frogs",
        grade="grade 2",
        subject="science",
        built_at="now",
        sources=[
            {"id": "s1", "publisher": "wikipedia", "title": "Frog", "url": "u1"},
            {"id": "s2", "publisher": "adw", "title": "Green frog", "url": "u2"},
        ],
        facts=[
            Fact(
                "f01",
                "A green frog lays 1,000 to 7,000 eggs.",
                ["1,000 to 7,000"],
                quotes,
                "verified",
            ),
            Fact("f02", "A tadpole's gills take in oxygen from the water.", [], gills, "verified"),
            Fact("f03", "Frogs can fly.", [], quotes, "rejected", ["numbers"]),
        ],
        misconceptions=[
            Misconception(
                "m01",
                "Gills take air out of the water.",
                "Gills take in oxygen dissolved in water.",
                gills,
                {"all": [["gill*"], ["air"]], "none": [["oxygen"]]},
                "kept",
            )
        ],
        pair=list(PAIR),
        models=list(SMALL_MODELS),
    )


def week_doc(passage: str, claims: list[dict]) -> dict:
    return {
        "title": "Frogs",
        "days": [
            {
                "day": "Monday",
                "worksheets": [
                    {
                        "id": "r1",
                        "kind": "readingWorksheet",
                        "data": {"title": "Eggs", "passage": passage},
                    }
                ],
            }
        ],
        "prep_checks": [],
        "teacher_guide": {"days": []},
        "claims": claims,
    }


# ── bank ────────────────────────────────────────────────────────────────────────────────────


def test_bank_keeps_only_quoted_numbered_two_publisher_supported_facts(tmp_path):
    pages = [
        src("s1", "wikipedia", "Females lay 1,000 to 7,000 eggs. Tadpoles eat algae."),
        src("s2", "adw", "A clutch holds 1,000 to 7,000 eggs. Frogs eat insects."),
    ]
    draft = BankDraft.model_validate(
        {
            "facts": [
                {
                    "id": "f01",
                    "statement": "A frog lays 1,000 to 7,000 eggs.",
                    "numbers": ["1,000 to 7,000"],
                    "quotes": [
                        {"source": "s1", "text": "Females lay 1,000 to 7,000 eggs."},
                        {"source": "s2", "text": "A clutch holds 1,000 to 7,000 eggs."},
                    ],
                },
                {
                    "id": "f02",
                    "statement": "A frog lays 300 eggs.",
                    "numbers": ["300"],
                    "quotes": [
                        {"source": "s1", "text": "Females lay 1,000 to 7,000 eggs."},
                        {"source": "s2", "text": "A clutch holds 1,000 to 7,000 eggs."},
                    ],
                },
                {
                    "id": "f03",
                    "statement": "Tadpoles eat algae.",
                    "quotes": [{"source": "s1", "text": "Tadpoles eat algae."}],
                },
                {
                    "id": "f04",
                    "statement": "Frogs eat insects.",
                    "quotes": [
                        {"source": "s2", "text": "Frogs eat bugs and insects."},
                        {"source": "s1", "text": "Tadpoles eat algae."},
                    ],
                },
                {
                    "id": "f05",
                    "statement": "Tadpoles and frogs eat insects.",
                    "quotes": [
                        {"source": "s2", "text": "Frogs eat insects."},
                        {"source": "s1", "text": "Tadpoles eat algae."},
                    ],
                },
            ],
            "misconceptions": [
                {
                    "id": "m01",
                    "wrong": "Tadpoles eat insects.",
                    "right": "Tadpoles eat algae.",
                    "quotes": [{"source": "s1", "text": "Tadpoles eat algae."}],
                    "pattern": {"all": [["tadpole*"], ["insect*"]], "none": [["algae"]]},
                },
                {
                    "id": "m02",
                    "wrong": "Frogs lay eggs.",
                    "right": "Frogs lay eggs.",
                    "quotes": [{"source": "s1", "text": "Females lay 1,000 to 7,000 eggs."}],
                    "pattern": {"all": [["egg*"]]},
                },
            ],
        }
    )
    stub = StubModels(support=lambda st, qu, m: "no" if "Tadpoles and" in st else "yes")
    caller = caller_for(stub, tmp_path)
    facts, miscs = check_and_vote(caller, draft, pages, pair=PAIR, log=caller.log)
    status = {f.id: (f.status, f.reasons) for f in facts}
    assert status["f01"] == ("verified", [])
    assert status["f02"][0] == "rejected" and "'300' is not in any quote" in status["f02"][1][0]
    assert status["f03"] == ("rejected", ["quotes from 1 publisher(s), need 2"])
    assert status["f04"][1] == [
        "a quote is not in its source page",
        "quotes from 1 publisher(s), need 2",
    ]
    assert status["f05"] == (
        "rejected",
        ["the deciding pair did not both say the quotes support it"],
    )
    assert [(m.id, m.status) for m in miscs] == [("m01", "kept"), ("m02", "rejected")]
    assert "matches a true sentence" in miscs[1].reasons[0]
    # every model voted once per fact with a found quote (f04 has one), in batches
    assert {r.model for r in stub.requests} == set(SMALL_MODELS)
    assert all(r.temperature == 0.0 for r in stub.requests)
    events = [json.loads(x) for x in (tmp_path / "events.jsonl").read_text().splitlines()]
    assert {"fact_drafted", "fact_check", "fact_votes", "fact_verified", "fact_rejected"} <= {
        e["type"] for e in events
    }


def test_pattern_matches_within_one_sentence_and_honours_none():
    p = {"all": [["gill*"], ["air"]], "none": [["oxygen"]]}
    assert pattern_matches(p, "My gills took that air in.")
    assert not pattern_matches(p, "My gills took that oxygen in.")
    assert not pattern_matches(p, "Fresh air is nice.")


def test_bank_round_trips_and_its_prompt_lists_only_verified_facts():
    bank = make_bank()
    again = FactBank.from_dict(json.loads(json.dumps(bank.to_dict())))
    assert again.fact("f01").verified and not again.fact("f03").verified
    block = again.prompt_block()
    assert "f01: A green frog" in block and "f03" not in block and "Gills take air" in block


# ── week checks ─────────────────────────────────────────────────────────────────────────────


def test_week_checks_catch_each_kind_of_failure(tmp_path):
    passage = (
        "A mother frog lays hundreds of eggs. My gills took that air in. "
        "A green frog lays thousands of eggs. Frogs sleep in the mud all winter. Pip smiled at me."
    )
    p = "/days/0/worksheets/0/data/passage"
    claims = [
        {"where": p, "sentence": "A mother frog lays hundreds of eggs.", "fact": "f01"},
        {"where": p, "sentence": "A green frog lays thousands of eggs.", "fact": "f01"},
        {"where": p, "sentence": "Pip smiled at me.", "fact": "f03"},
        {"where": p, "sentence": "Not in the passage at all.", "fact": "f02"},
    ]
    stub = StubModels(claim=lambda s, m: "fact" if "mud" in s else "story")
    checker = FactChecker(caller_for(stub, tmp_path), make_bank(), pair=PAIR, escalate=None)
    report = checker.check_week(week_doc(passage, claims))
    by = {r.sentence: r for r in report.results}
    assert by["A mother frog lays hundreds of eggs."].check == "C3"
    assert by["A green frog lays thousands of eggs."].ok
    assert by["Pip smiled at me."].check == "C1"
    assert by["Not in the passage at all."].check == "C2"
    assert by["My gills took that air in."].check == "C4"
    assert by["Frogs sleep in the mud all winter."].check == "M1"
    assert report.counts["failed"] == 5 and not report.ok
    text = feedback_text(report)
    assert "hundreds" in text and "1,000 to 7,000" in text and "no claims entry" in text


def test_m2_rejects_unsupported_sentences_and_escalates_splits(tmp_path):
    p = "/days/0/worksheets/0/data/passage"
    passage = "A tadpole's gills take in oxygen from the water. A tadpole's gills work like lungs."
    claims = [{"where": p, "sentence": s, "fact": "f02"} for s in sentences(passage)]

    def support(st, qu, model):
        if "lungs" not in st:
            return "yes"
        return "no" if model in (PAIR[0], "anthropic/claude-haiku-5.5") else "yes"

    stub = StubModels(support=support)
    checker = FactChecker(caller_for(stub, tmp_path), make_bank(), pair=PAIR)
    report = checker.check_week(week_doc(passage, claims))
    good, bad = report.results
    assert good.ok and good.checks == {"C1": "pass", "C2": "pass", "C3": "pass", "M2": "pass"}
    assert bad.check == "M2" and "escalated" in bad.reason
    assert "anthropic/claude-haiku-5.5" in bad.votes["M2"]
    # a second check asks nothing new: answers are cached by sentence
    asked = len(stub.requests)
    checker.check_week(week_doc(passage, claims))
    assert len(stub.requests) == asked


def test_retro_check_matches_untagged_claims_to_facts(tmp_path):
    passage = "A mother frog lays hundreds of eggs. Frogs sleep in the mud. Pip smiled."
    stub = StubModels(
        claim=lambda s, m: "fact" if ("eggs" in s or "mud" in s) else "story",
        match=lambda s, m: "f01" if "eggs" in s else "none",
    )
    checker = FactChecker(caller_for(stub, tmp_path), make_bank(), pair=PAIR, escalate=None)
    results = {r.sentence: r for r in retro_check(checker, week_doc(passage, []))}
    assert results["A mother frog lays hundreds of eggs."].check == "C3"
    assert results["Frogs sleep in the mud."].check == "unsourced"
    assert "Pip smiled." not in results


def test_week_sentences_skip_machinery_and_resolve_pointers():
    doc = week_doc("One two three four. Five.", [])
    doc["arc"] = "The arc is not printed so it is skipped."
    got = week_sentences(doc)
    assert [s.text for s in got] == ["One two three four."]
    assert got[0].label == "Monday · Eggs"
    assert resolve(doc, got[0].where) == "One two three four. Five."


def test_hook_feeds_failures_back_and_checks_plan_ids(tmp_path):
    stub = StubModels(claim=lambda s, m: "fact")
    hook = WeekFactHook(
        FactChecker(caller_for(stub, tmp_path), make_bank(), pair=PAIR, escalate=None)
    )
    assert "FACT BANK" in hook.prompt_block() and '"claims"' in hook.prompt_block()

    class Plan:
        facts = ["f01", "f03"]

    assert "f03" in hook.check_plan(Plan())
    Plan.facts = ["f01"]
    assert hook.check_plan(Plan()) is None
    problem = hook.check_week(week_doc("Frogs sleep in the mud all winter long.", []))
    assert problem and "no claims entry" in problem and hook.reports[-1].counts["M1"] == 1


# ── spend and errors ────────────────────────────────────────────────────────────────────────


def test_caller_counts_spend_and_refuses_past_its_cap(tmp_path):
    caller = caller_for(StubModels(), tmp_path, cap=0.00015)
    m = SMALL_MODELS[PAIR[0]]
    ask_batch(caller, m, CLAIM_SYSTEM, ["A sentence here."], step="t", question="claim")
    ask_batch(caller, m, CLAIM_SYSTEM, ["A sentence here."], step="t", question="claim")
    assert caller.spend()["calls"] == 2 and caller.spend()["by_step"]["t"] == pytest.approx(0.0002)
    with pytest.raises(SpendCapReached):
        ask_batch(caller, m, CLAIM_SYSTEM, ["A sentence here."], step="t", question="claim")


def test_out_of_credit_stops_at_once(tmp_path):
    stub = StubModels(fail=LLMBadRequest("HTTP 402: insufficient credits"))
    caller = caller_for(stub, tmp_path)
    with pytest.raises(OutOfCredit):
        ask_batch(
            caller, SMALL_MODELS[PAIR[0]], CLAIM_SYSTEM, ["x y z w"], step="t", question="claim"
        )
    assert len(stub.requests) == 1  # not retried


def test_small_model_requests_carry_reasoning_control(tmp_path):
    stub = StubModels()
    caller = caller_for(stub, tmp_path)
    ask_batch(
        caller,
        SMALL_MODELS["deepseek/deepseek-v4.1-flash-1214"],
        CLAIM_SYSTEM,
        ["a b c d"],
        step="t",
        question="claim",
    )
    assert stub.requests[0].extra_body == {"reasoning": {"effort": "low", "exclude": True}}


def test_c2_corrects_a_wrong_pointer_and_c4_skips_corrections(tmp_path):
    passage = "A green frog lays thousands of eggs. Children often think gills take in air."
    claims = [
        {
            "where": "/days/0/worksheets/0/data/title",
            "sentence": "A green frog lays thousands of eggs.",
            "fact": "f01",
        }
    ]
    checker = FactChecker(caller_for(StubModels(), tmp_path), make_bank(), pair=PAIR, escalate=None)
    report = checker.check_week(week_doc(passage, claims))
    tagged = report.results[0]
    assert (
        tagged.ok
        and tagged.where == "/days/0/worksheets/0/data/passage"
        and "corrected" in tagged.note
    )
    assert report.ok  # the "often think ... air" sentence names the mistake to correct it


def test_share_words_read_as_percent_and_line_answers_parse():
    assert overlaps(q("95 out of 100 frogs"), q("95%"))
    from facts.votes import _parse

    assert _parse("1. story\n2. fact", 2) == {1: "story", 2: "fact"}
