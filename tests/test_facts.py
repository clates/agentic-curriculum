"""The fact bank, the checks and the sentence repair (src/facts), with stub models: no test makes
a paid call or fetches a page."""

from __future__ import annotations

import json

import pytest

from facts import sources
from facts.bank import (
    RULE_ONE,
    RULE_TWO,
    BankDraft,
    Fact,
    FactBank,
    Misconception,
    build_bank,
    check_and_vote,
    excerpt,
    pattern_matches,
)
from facts.checks import CONTRADICTED, OK, UNSUPPORTED, FactChecker, page_context, week_sentences
from facts.events import OutOfCredit, SpendCapReached
from facts.repair import Edit, apply_edits, related_places, repair_messages
from facts.sources import html_to_text, publisher_for
from facts.text import (
    normalise,
    numbers_conflict,
    overlaps,
    quantities,
    quote_in,
    sentences,
    unbacked_number,
)
from facts.votes import CLAIM_SYSTEM, GEMMA, HAIKU, PAIR, TIEBREAK, _parse, ask_batch, decide
from llm.errors import LLMBadRequest
from tests.authoring_fixtures import mutate
from tests.fact_stubs import FactModels, caller_for, src
from weekdoc import WeekDoc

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
        sources.fetch_source({"url": "https://www.britannica.com/animal/frog"}, source_id="s1")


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
    src = sources.fetch_source({"wikipedia": "Tadpole"}, source_id="s1")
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


def test_numbers_are_compared_only_for_the_same_thing():
    clutch = "A green frog lays 1,000 to 7,000 eggs."
    assert "hundreds" in numbers_conflict("She laid hundreds of eggs.", clutch)
    assert numbers_conflict("She laid thousands of eggs.", clutch) is None
    # a plain count, or a number of something else, says nothing about the fact's number
    assert numbers_conflict("A frog has two front legs.", clutch) is None
    assert numbers_conflict("The eggs hatch after four days.", clutch) is None
    assert numbers_conflict("It took a few weeks.", "Eggs hatch in 3 to 6 days.")


def test_an_amount_no_matched_fact_gives_is_unbacked():
    fact = "Frogs lay their eggs in water."
    assert unbacked_number("She laid hundreds of eggs in the water.", [fact])
    assert not unbacked_number("She laid hundreds of eggs.", [fact, "A clutch is 500 eggs."])
    assert not unbacked_number("Frogs have four legs.", [fact])


def test_words_that_only_look_like_amounts_are_not_read_as_one():
    assert quantities("A spring peeper is measured all at once.") == []


def test_a_half_before_a_scale_word_reads_as_one_number():
    got = q("four and a half billion years old")
    assert (got.low, got.unit_class) == (4.5e9 * 365.25, "time")


# ── bank ────────────────────────────────────────────────────────────────────────────────────


def quote(source, text):
    return {"source": source, "text": text}


PAGES = [
    src("s1", "wikipedia", "Females lay 1,000 to 7,000 eggs. Tadpoles eat algae. Frogs can fly."),
    src("s2", "adw", "A clutch holds 1,000 to 7,000 eggs. Frogs have four legs. Eggs are black."),
]


def test_the_bank_applies_one_or_two_publishers_by_kind_of_fact():
    facts = [
        (
            "f01",
            "A frog lays 1,000 to 7,000 eggs.",
            [
                quote("s1", "Females lay 1,000 to 7,000 eggs."),
                quote("s2", "A clutch holds 1,000 to 7,000 eggs."),
            ],
        ),
        (
            "f02",
            "A frog lays 1,000 to 7,000 eggs at once.",
            [quote("s1", "Females lay 1,000 to 7,000 eggs."), quote("s2", "Eggs are black.")],
        ),
        ("f03", "Frogs have four legs.", [quote("s2", "Frogs have four legs.")]),
        ("f04", "Frogs can fly.", [quote("s1", "Frogs can fly.")]),
        ("f05", "A frog lays 300 eggs.", [quote("s1", "Females lay 1,000 to 7,000 eggs.")]),
        ("f06", "Frogs eat insects.", [quote("s2", "Frogs eat bugs.")]),
        ("f07", "Tadpoles eat only algae.", [quote("s1", "Tadpoles eat algae.")]),
    ]
    wrong = {
        "id": "m01",
        "wrong": "Tadpoles eat insects.",
        "right": "Tadpoles eat algae.",
        "quotes": [quote("s1", "Tadpoles eat algae.")],
        "pattern": {"all": [["tadpole*"], ["insect*"]]},
    }
    loose = {**wrong, "id": "m02", "wrong": "Eggs.", "pattern": {"all": [["egg*"]]}}
    draft = BankDraft.model_validate(
        {
            "facts": [{"id": i, "statement": st, "quotes": qs} for i, st, qs in facts],
            "misconceptions": [wrong, loose, {"id": "m03", "wrong": "no quotes or pattern"}],
        }
    )
    stub = FactModels(
        support=lambda item: "no" if "only algae" in item else "yes",
        plain=lambda item: "surprising" if "fly" in item else "plain",
    )
    got, miscs = check_and_vote(caller_for(stub), draft, PAGES)
    by = {f.id: f for f in got}
    assert by["f01"].verified and by["f01"].rule == RULE_TWO
    assert by["f03"].verified and by["f03"].rule == RULE_ONE
    why = {i: f.reasons for i, f in by.items() if not f.verified}
    assert why == {
        "f02": ["one publisher only gives its number, and it needs two"],
        "f04": ["one publisher only, and it needs two"],
        "f05": ["number not in any quote: 300"],
        "f06": ["no quote is in its source page"],
        "f07": ["the pair did not agree that the quotes support it"],
    }
    assert [(m.id, m.status) for m in miscs] == [("m01", "kept"), ("m02", "rejected")]
    assert all(r.temperature == 0.0 for r in stub.requests)


def test_build_bank_replaces_dead_pages_once_and_sends_only_topic_grade_and_standards(monkeypatch):
    pages = {p.id: p for p in PAGES}
    asked = []

    def fetch(ref, *, source_id):
        asked.append(ref)
        if ref.get("wikipedia") == "Frog":
            return src("", "wikipedia", pages["s1"].text)
        if ref.get("url") == "https://animaldiversity.org/accounts/Anura/":
            return src("", "adw", pages["s2"].text, url="https://x/2")
        raise sources.FetchError("404")

    monkeypatch.setattr("facts.bank.fetch_source", fetch)
    stub = FactModels(
        bank=[
            {
                "wikipedia": ["Frog"],
                "urls": ["https://animaldiversity.org/dead/"],
                "keywords": ["egg"],
            },
            {"urls": ["https://animaldiversity.org/accounts/Anura/"]},
            {
                "facts": [
                    {
                        "id": "f1",
                        "statement": "Frogs have four legs.",
                        "quotes": [quote("s2", "Frogs have four legs.")],
                    }
                ]
            },
        ]
    )
    bank, got = build_bank(caller_for(stub), "Frogs", "Grade 2", ["animals have life cycles"])
    assert [s.id for s in got] == ["s1", "s2"] and len(asked) == 3
    assert bank.stats()["verified"] == 1 and bank.stats()["publishers"] == ["adw", "wikipedia"]
    first = stub.requests[0]
    assert first.model == "openai/gpt-6.2-sol"
    assert first.extra_body == {"reasoning": {"effort": "low"}} and first.max_tokens == 30_000
    assert "animals have life cycles" in first.messages[0]["content"]


def test_pattern_matches_within_one_sentence_and_honours_none():
    p = {"all": [["gill*"], ["air"]], "none": [["oxygen"]]}
    assert pattern_matches(p, "My gills took that air in.")
    assert not pattern_matches(p, "My gills took that oxygen in.")
    assert not pattern_matches(p, "Fresh air is nice.")


def make_bank() -> FactBank:
    def found(source, text):
        return {"source": source, "text": text, "found": True}

    return FactBank(
        topic="Frogs",
        grade="Grade 2",
        built_at="now",
        sources=[{"id": "s1", "publisher": "wikipedia", "title": "Frog"}],
        facts=[
            Fact(
                "f01",
                "A green frog lays 1,000 to 7,000 eggs.",
                [found("s1", "1,000 to 7,000 eggs")],
                "verified",
            ),
            Fact(
                "f02",
                "A tadpole's gills take in oxygen from the water.",
                [found("s1", "Gills take in oxygen")],
                "verified",
            ),
            Fact("f03", "Frogs can fly.", [found("s1", "x")], "rejected", ["number"]),
        ],
        misconceptions=[
            Misconception(
                "m01",
                "Gills take in air.",
                "Gills take in oxygen.",
                [found("s1", "Gills take in oxygen")],
                {"all": [["gill*"], ["air"]], "none": [["oxygen"]]},
                "kept",
            )
        ],
    )


def test_bank_round_trips_and_its_prompt_lists_only_verified_facts():
    again = FactBank.from_dict(json.loads(json.dumps(make_bank().to_dict())))
    assert again.fact("f01").verified and not again.fact("f03").verified
    block = again.prompt_block()
    assert "A green frog lays" in block and "fly" not in block and "Gills take in air" in block


# ── the questions ───────────────────────────────────────────────────────────────────────────


def test_the_tiebreak_is_asked_only_where_the_pair_splits():
    def answer(item, model):
        if "same" in item:
            return "yes"
        return "yes" if model == GEMMA.id else "no"

    stub = FactModels(support=answer)
    got = decide(
        caller_for(stub),
        stub.SUPPORT,
        ["same", "split"],
        lambda a: a == "yes",
        step="t",
        question="q",
    )
    assert [ok for ok, _ in got] == [True, False]
    assert set(got[0][1]) == {m.id for m in PAIR} and TIEBREAK.id in got[1][1]
    assert sum(r.model == TIEBREAK.id for r in stub.requests) == 1


def test_an_unanswered_item_is_asked_once_more_on_its_own():
    replies = iter([{"1": "fact"}, {"1": "story"}])
    stub = FactModels(raw=lambda request: json.dumps(next(replies)))
    got = ask_batch(caller_for(stub), HAIKU, CLAIM_SYSTEM, ["a", "b"], step="t", question="claim")
    assert got == {1: "fact", 2: "story"} and "1. b" in stub.requests[1].messages[1]["content"]
    # in a sparse reply an absent item is an answer
    stub = FactModels(raw=lambda request: "{}")
    got = ask_batch(caller_for(stub), HAIKU, "x", ["a"], step="t", question="hunt", sparse=True)
    assert got == {1: ""} and len(stub.requests) == 1


def test_share_words_read_as_percent_and_line_answers_parse():
    assert overlaps(q("95 out of 100 frogs"), q("95%"))
    assert _parse("1. story\n2. fact", 2) == {1: "story", 2: "fact"}


def test_spend_cap_and_out_of_credit_stop_at_once():
    caller = caller_for(FactModels(), cap=0.00015)
    for _ in range(2):
        ask_batch(caller, GEMMA, CLAIM_SYSTEM, ["A sentence."], step="t", question="claim")
    assert caller.spend()["by_step"]["t"] == pytest.approx(0.0002)
    with pytest.raises(SpendCapReached):
        ask_batch(caller, GEMMA, CLAIM_SYSTEM, ["A sentence."], step="t", question="claim")
    broke = FactModels(fail=LLMBadRequest("HTTP 402: insufficient credits"))
    with pytest.raises(OutOfCredit):
        ask_batch(caller_for(broke), GEMMA, CLAIM_SYSTEM, ["A"], step="t", question="claim")
    assert len(broke.requests) == 1


# ── the checks ──────────────────────────────────────────────────────────────────────────────


def week_doc(passage: str) -> dict:
    page = {"id": "r1", "kind": "readingWorksheet", "data": {"title": "Eggs", "passage": passage}}
    return {
        "title": "Frogs",
        "narrator": "Pip the green frog",
        "days": [{"day": "Monday", "worksheets": [page]}],
        "prep_checks": [],
        "teacher_guide": {"days": []},
    }


def check(passage: str, stub: FactModels, pages=(), fetch=lambda title: None):
    checker = FactChecker(caller_for(stub), make_bank(), list(pages), fetch=fetch)
    report = checker.check(week_doc(passage))
    return {r.sentence: r for r in report.results}, report


def test_a_suspicion_needs_confirming_before_it_is_a_contradiction():
    said = "Gills take in air to breathe."
    fine = FactModels(claim="fact", judge="supported f02", confirm="fine")
    got, report = check(said, fine)
    assert got[said].result == OK and got[said].raised_by == ["C4"] and not report.failing
    false = FactModels(claim="fact", judge="supported f02", confirm="false: gills take oxygen")
    got, report = check(said, false)
    assert got[said].result == CONTRADICTED and got[said].reason == "gills take oxygen"
    assert "Gills take in oxygen." in got[said].evidence and report.failing


def test_a_number_that_misses_the_matched_fact_is_raised_even_if_both_models_pass_it():
    said = "She laid hundreds and hundreds of eggs."
    stub = FactModels(claim="fact", judge="supported f01", confirm="false: thousands")
    got, _ = check(said, stub)
    assert got[said].raised_by == ["C3"] and got[said].result == CONTRADICTED


@pytest.mark.parametrize(
    "judge, lookup, result, send",
    [
        ("common", None, UNSUPPORTED, False),  # ordinary knowledge passes, and is not looked up
        ("specific", "silent", UNSUPPORTED, True),  # checkable and nobody backs it
        ("specific", "supported", OK, False),  # the source pages back it
        ("supported f02", None, OK, False),
    ],
)
def test_claims_the_bank_does_not_contradict(judge, lookup, result, send):
    said = "Frogs sleep in the mud under ponds."
    stub = FactModels(claim="fact", judge=judge, lookup=lookup or "silent")
    got, _ = check(
        said, stub, [src("s1", "wikipedia", "Some frogs sleep in the mud under a pond.")]
    )
    assert (got[said].result, got[said].send) == (result, send)
    assert bool(stub.asked("lookup")) is (lookup is not None)


def test_an_amount_is_looked_up_even_when_the_models_call_it_common():
    said = "Most ponds are ninety feet deep."
    stub = FactModels(
        claim="fact", judge="common", lookup="contradicted a: ponds are shallow", confirm="false"
    )
    got, _ = check(said, stub, [src("s1", "wikipedia", "Most ponds are under 12 feet deep.")])
    assert got[said].result == CONTRADICTED and "under 12 feet" in got[said].evidence


def test_an_expert_doubt_about_any_sentence_is_settled_by_the_article_it_names():
    said, quiet = "My story starts last spring.", "Pip smiled at the round moon."
    fetched = []

    def fetch(title):
        fetched.append(title)
        return src("w", "wikipedia", "Green frogs start breeding after two years, not one spring.")

    stub = FactModels(
        claim="story",
        hunt=lambda item: (
            "a frog takes two years to grow || Green frog" if "spring" in item else None
        ),
        confirm="false: it takes two years",
    )
    got, report = check(f"{said} {quiet}", stub, fetch=fetch)
    assert list(got) == [said] and got[said].result == CONTRADICTED
    assert fetched == ["green frog"] and "two years" in got[said].evidence
    assert report.counts["claims"] == 0 and report.counts["suspected"] == 1


def test_a_doubt_with_no_evidence_changes_nothing():
    stub = FactModels(claim="story", hunt="that is wrong || Nowhere", confirm="false")
    got, report = check("Pip smiled at the round moon.", stub)
    assert not report.failing and not stub.asked("confirm")


def test_a_second_check_asks_only_about_what_changed():
    stub = FactModels(claim="fact", judge="common")
    checker = FactChecker(caller_for(stub), make_bank(), [])
    checker.check(week_doc("Frogs like ponds a lot. Ponds are wet places indeed."))
    before = len(stub.requests)
    checker.check(week_doc("Frogs like ponds a lot. Ponds are wet places indeed."))
    assert len(stub.requests) == before
    checker.check(week_doc("Frogs like ponds a lot. Ponds are small wet places."))
    new = stub.requests[before:]
    assert new and all(
        "Frogs like ponds a lot" not in r.messages[1]["content"].split("1. ")[-1].split("(after")[0]
        for r in new
    )


def test_week_sentences_keep_print_order_context_and_mark_questions():
    doc = week_doc("One two three four. Why does it do that? Five.")
    doc["arc"] = "The arc is not printed so it is skipped."
    got = [s for s in week_sentences(doc) if s.label != "narrator"]
    assert [(s.text, s.asks) for s in got] == [
        ("One two three four.", False),
        ("Why does it do that?", True),
    ]
    assert got[0].label == "Monday · Eggs" and got[1].before == "One two three four."
    assert "four. >>>Why does it do that?<<< Five." in page_context(doc, got[1])


# ── the repair ──────────────────────────────────────────────────────────────────────────────


def smoky(week: dict) -> None:
    week["days"][0]["worksheets"][0]["data"]["passage"] = "Nova looks up. Clouds are made of smoke."
    week["days"][0]["worksheets"][0]["answers"][1]["answer"] = "Clouds are smoke."


PASSAGE = "/days/0/worksheets/0/data/passage"


def test_edits_change_only_their_text_and_bad_ones_are_refused():
    week = WeekDoc.model_validate(mutate(smoky))
    fixed, applied = apply_edits(
        week,
        [
            Edit(where=PASSAGE, old="Clouds are made of smoke.", new="Clouds are tiny drops."),
            Edit(where=PASSAGE, old="not there", new="x"),
            Edit(where="/days/0/worksheets/0/kind", old="readingWorksheet", new="x"),
            Edit(where="/days/0/worksheets/0/answers/1/answer", old="Clouds are smoke.", new=""),
        ],
    )
    assert fixed.days[0].worksheets[0].data["passage"] == "Nova looks up. Clouds are tiny drops."
    assert len(applied.done) == 1 and applied.done[0]["before"] == "Clouds are made of smoke."
    assert [r["why"] for r in applied.refused] == [
        "the old text is not in that field",
        "not a text field of the week",
        "it would leave the field empty",
    ]


def test_the_writer_sees_the_evidence_and_the_other_places_that_say_it():
    from facts.checks import SentenceResult

    doc = mutate(smoky)
    bad = SentenceResult(
        PASSAGE,
        "Monday · reading",
        "Clouds are made of smoke.",
        CONTRADICTED,
        True,
        "they are water",
        'Cloud: "tiny drops of water"',
    )
    places = [p for p, _ in related_places(doc, bad)]
    assert places[0] == "/days/0/worksheets/0/answers/1/answer"
    text = repair_messages(doc, [bad], make_bank())[0]["content"]
    assert "tiny drops of water" in text and "/days/0/worksheets/0/answers/1/answer" in text
    assert "FALSE" in text and "A green frog lays" in text
