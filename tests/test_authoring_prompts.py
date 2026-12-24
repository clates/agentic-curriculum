"""M3.1 / M3.2: prompt assets, generated kind menu, student allowlist, standards grounding."""

import json
import sqlite3
from pathlib import Path

import pytest

from authoring import catalog
from authoring.context import ModelStudentContext
from authoring.gate import completeness_problems
from authoring.prompts_builder import build_prompts, prompt_hash, prompt_version, reference_block
from authoring.standards import UnknownStandardsError, load_standards, search_standards
from weekdoc import HOSTED_KINDS, WeekDoc, item_refs

ROOT = Path(__file__).resolve().parents[1]

STUDENT = ModelStudentContext(
    first_name="Ada",
    grade=2,
    reading_level="on grade level",
    interests=["space"],
    parent_notes="likes hands-on",
)


def _all_samples():
    from tests.test_weekdoc_kinds_blocks import CASES as BLOCKS
    from tests.test_weekdoc_kinds_classification import CASES as CLASSIFICATION
    from tests.test_weekdoc_kinds_comprehension import CASES as COMPREHENSION
    from tests.test_weekdoc_kinds_crafts import CASES as CRAFTS
    from tests.test_weekdoc_kinds_fractions import CASES as FRACTIONS
    from tests.test_weekdoc_kinds_graphs import CASES as GRAPHS
    from tests.test_weekdoc_kinds_handwriting import CASES as HANDWRITING
    from tests.test_weekdoc_kinds_math import CASES as MATH
    from tests.test_weekdoc_kinds_ordered import CASES as ORDERED
    from tests.test_weekdoc_kinds_pictures import CASES as PICTURES
    from tests.test_weekdoc_kinds_visual import SAMPLES as VISUAL

    samples = {
        **COMPREHENSION,
        **CLASSIFICATION,
        **ORDERED,
        **PICTURES,
        **MATH,
        **BLOCKS,
        **FRACTIONS,
        **HANDWRITING,
        **GRAPHS,
        **VISUAL,
        **CRAFTS,
    }
    samples["storyPanel"] = {"who": "Zara", "text": "A beat."}
    return samples


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "s.db"
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE standards (standard_id TEXT PRIMARY KEY, source TEXT, subject TEXT, "
        "grade_level INTEGER, description TEXT, json_blob TEXT)"
    )
    con.executemany(
        "INSERT INTO standards (standard_id, subject, grade_level, description) VALUES (?,?,?,?)",
        [
            ("VA.SCIENCE.2.2.6.a", "Science", 2, "Weather types"),
            ("VA.SCIENCE.2.2.6.b", "Science", 2, "Track weather"),
            ("VA.MATH.2.2.1", "Math", 2, "Count to 1000"),
        ],
    )
    con.commit()
    con.close()
    return str(path)


def test_every_offered_kind_has_a_menu_line_and_hidden_kinds_have_none():
    menu = catalog.kind_menu().splitlines()
    assert len(menu) == len(HOSTED_KINDS) - len(catalog.MENU_HIDDEN)
    for kind in HOSTED_KINDS:
        offered = any(line.startswith(f"- {kind} [") for line in menu)
        assert offered == (kind not in catalog.MENU_HIDDEN), kind
        assert catalog.purpose(kind)  # hidden kinds keep a purpose for stored weeks


def test_the_menu_hides_blocks_that_are_never_a_page_but_keeps_doing_cards():
    assert catalog.MENU_HIDDEN == {
        "noteBox",
        "storyPanel",
        "heartBar",
        "colorKey",
        "logoBadge",
        "calibrationRuler",
    }
    assert "- doingCard [" in catalog.kind_menu()


def test_purposes_file_has_no_stale_kinds():
    assert set(catalog._purposes()) == set(HOSTED_KINDS)


def test_a_kind_without_a_purpose_is_a_loud_error(monkeypatch):
    monkeypatch.setattr(catalog, "_purposes", lambda: {})
    with pytest.raises(catalog.CatalogError, match="readingWorksheet"):
        catalog.kind_menu(["readingWorksheet"])


def test_ref_patterns_file_matches_the_registry_samples():
    """prompts/kind_ref_patterns.json is derived from the kind sample data; keep it current."""
    import re

    samples = _all_samples()
    for kind, entry in HOSTED_KINDS.items():
        expected = (
            sorted({re.sub(r"\d+", "N", r.ref) for r in item_refs(kind, samples[kind])})
            if entry.enumerate
            else []
        )
        assert catalog._ref_patterns().get(kind, []) == expected, kind


def test_kind_block_carries_schema_and_ref_shapes():
    block = catalog.kind_block("matchingWorksheet")
    assert "left_items" in block and "left_items.N" in block
    assert "no answers" in catalog.kind_block("storyPanel")
    assert "mode" in catalog.kind_block("shapeIdWorksheet")


def test_prompt_records_version_and_hash():
    prompts = build_prompts(STUDENT, "Weather", [])
    assert prompts.version == prompt_version() and prompts.hash == prompt_hash()
    assert prompts.version and len(prompts.hash) == 16


def _reference_week():
    return json.loads((catalog.PROMPTS_DIR / "reference_example.json").read_text(encoding="utf-8"))


def test_reference_example_is_a_complete_week_that_passes_the_gate():
    week = WeekDoc.model_validate(_reference_week())
    allowed = {s["id"] for s in json.loads((ROOT / "standards_data/va_standards.json").read_text())}
    assert completeness_problems(week, allowed_standards=allowed) == []
    # What to gather is data, and each day's script is a say block, not an answer box.
    assert week.materials
    for day in week.teacher_guide.days:
        styles = [b.style for b in day.blocks if b.style]
        assert "say" in styles
        say = next(b for b in day.blocks if b.style == "say")
        assert all(p.split(":")[0] != "Reading" for p in say.paragraphs)
    headings = [b.heading for d in week.teacher_guide.days for b in d.blocks if b.heading]
    assert "Gather for the whole week" not in headings


def test_reference_block_shows_an_excerpt_of_the_reference_week():
    ref = _reference_week()
    block = reference_block()
    for day in ref["days"]:
        first = day["worksheets"][0]["id"]
        assert f"{day['day']}: {day['title']}  [{first}=readingWorksheet" in block
    assert ref["days"][0]["worksheets"][0]["data"]["passage_title"] in block
    assert json.dumps(ref["prep_checks"][0], ensure_ascii=False) in block
    assert ref["teacher_guide"]["summary"]["heading"] in block
    assert json.dumps(ref["materials"], ensure_ascii=False) in block
    assert '"style": "say"' in block
    assert "weather" not in block.lower() and "K-1" not in block
    # The whole week is about 40 KB; the prompt carries one page and one guide day of it.
    assert len(block) < 12_000


def test_prompts_carry_only_allowlisted_student_fields(db):
    profile = {
        "first_name": "Ada",
        "grade": "2",
        "reading_level": "grade 2",
        "interests": ["space"],
        "parent_notes": "likes hands-on",
        "last_name": "Lovelace-Quux",
        "email": "a@secret.example",
        "birthday": "2019-03-04",
        "student_id": "stu_abc123",
        "family_id": "fam_zzz",
    }
    student = ModelStudentContext.from_profile(profile)
    stds = load_standards(["VA.SCIENCE.2.2.6.a"], db)
    p = build_prompts(student, "Weather", stds)
    text = json.dumps([p.plan_messages(), p.week_messages("{}", ["storyPanel"], student)])
    for leaked in ("Lovelace", "secret.example", "2019-03-04", "stu_abc123", "fam_zzz"):
        assert leaked not in text
    assert '"first_name": "Ada"' in p.common and "likes hands-on" in p.common


def test_context_rejects_extra_fields_and_bad_names():
    with pytest.raises(ValueError):
        ModelStudentContext(first_name="Ada", grade=2, reading_level="x", last_name="L")
    with pytest.raises(ValueError):
        ModelStudentContext(first_name="ada@example.com", grade=2, reading_level="x")
    assert ModelStudentContext(first_name="Ada", grade="K", reading_level="x").grade_label == "K"


def test_standards_load_from_db_and_unknown_ids_raise(db):
    got = load_standards(["VA.SCIENCE.2.2.6.b", "VA.SCIENCE.2.2.6.a", "VA.SCIENCE.2.2.6.b"], db)
    assert [s.standard_id for s in got] == ["VA.SCIENCE.2.2.6.b", "VA.SCIENCE.2.2.6.a"]
    assert got[0].description == "Track weather"
    with pytest.raises(UnknownStandardsError) as exc:
        load_standards(["VA.SCIENCE.2.2.6.a", "VA.NOPE.1"], db)
    assert exc.value.missing == ["VA.NOPE.1"]


def test_search_standards_filters(db):
    assert [s.standard_id for s in search_standards(grade=2, subject="science", db_path=db)] == [
        "VA.SCIENCE.2.2.6.a",
        "VA.SCIENCE.2.2.6.b",
    ]
    assert len(search_standards(grade=2, keyword="count", db_path=db)) == 1
