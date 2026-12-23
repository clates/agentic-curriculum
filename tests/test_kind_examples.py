"""The example pages shown to the author (prompts/kind_examples) are themselves good pages."""

from __future__ import annotations

import json

import pytest

from authoring import catalog
from authoring.gate import OPEN_RESPONSE_KINDS, _worksheet_problems
from weekdoc import HOSTED_KINDS, Worksheet, item_refs
from weekdoc.render import _render_worksheet

FILES = sorted(catalog.EXAMPLES_DIR.glob("*.json"))


def test_examples_cover_the_kinds_the_samples_lean_on_and_those_that_failed():
    have = {p.stem for p in FILES}
    assert {
        "taskList",
        "doingCard",
        "labeledDiagramWorksheet",
        "pictographWorksheet",
        "tenFrameWorksheet",
        "barGraphWorksheet",
        "fractionStrips",
        "matchingWorksheet",
        "wordSortWorksheet",
        "writingScaffoldWorksheet",
    } <= have


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_an_example_is_a_valid_complete_page_that_renders(path):
    raw = json.loads(path.read_text())
    assert raw["kind"] == path.stem and raw["kind"] in HOSTED_KINDS
    assert raw["kind"] not in catalog.MENU_HIDDEN
    ws = Worksheet.model_validate(raw)
    refs = [r.ref for r in item_refs(ws.kind, ws.data)]
    if ws.kind not in OPEN_RESPONSE_KINDS:
        assert sorted(a.item_ref for a in ws.answers) == sorted(refs)
    assert _worksheet_problems("Monday", ws) == []
    data = ws.data
    if ws.kind != "doingCard":  # every page names itself and says what to do
        assert data.get("title") and data.get("instructions")
    assert _render_worksheet(ws.kind, data, "Monday", ws.id).strip()


def test_the_schema_block_carries_the_example_only_for_kinds_that_have_one():
    block = catalog.kind_block("pictographWorksheet")
    assert "Example page (copy its shape and care" in block and "Our Class Pets" in block
    assert "Example page" not in catalog.kind_block("vennDiagramWorksheet")
