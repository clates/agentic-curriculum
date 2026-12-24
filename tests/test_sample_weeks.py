"""The front page's sample weeks are what the live renderer prints from their committed week.json.

A renderer change that alters a sample's pages fails here; run
``venv/bin/python scripts/render_sample_weeks.py`` and commit the new pages.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "render_sample_weeks", ROOT / "scripts" / "render_sample_weeks.py"
)
samples = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(samples)
_spec = importlib.util.spec_from_file_location(
    "shoot_sample_sheets", ROOT / "scripts" / "shoot_sample_sheets.py"
)
pictures = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pictures)

from authoring.gate import completeness_problems  # noqa: E402
from weekdoc import WeekDoc, art  # noqa: E402

FOLDERS = samples.sample_dirs()
IDS = [f.name for f in FOLDERS]
FILES = ("week.json", "pages.html", "guide.html", "prep.html", "EDITS.md", "README.md")
KNOWN_STANDARDS = {
    s["id"] for s in json.loads((ROOT / "standards_data" / "va_standards.json").read_text())
}


def test_the_required_samples_are_there():
    assert {"kindergarten-backyard-birds", "grade-2-frogs"} <= set(IDS)


@pytest.mark.parametrize("folder", FOLDERS, ids=IDS)
def test_sample_pages_match_a_fresh_render(folder: Path):
    for filename, html in samples.render_sample(folder).items():
        assert (
            folder / filename
        ).read_text() == html, (
            f"{folder.name}/{filename} is stale: run scripts/render_sample_weeks.py"
        )


@pytest.mark.parametrize("folder", FOLDERS, ids=IDS)
def test_sample_has_every_file_and_passes_the_gate(folder: Path):
    assert [f for f in FILES if not (folder / f).exists()] == []
    week = WeekDoc.model_validate(json.loads((folder / "week.json").read_text()))
    assert completeness_problems(week, allowed_standards=KNOWN_STANDARDS) == []
    assert week.materials, "the prep sheet needs a gather list"


@pytest.mark.parametrize("folder", FOLDERS, ids=IDS)
def test_sample_pages_carry_the_back_link_and_no_real_name(folder: Path):
    for filename in ("pages.html", "guide.html", "prep.html"):
        html = (folder / filename).read_text()
        assert html.count("/sample-week/sample-page.js") == 1
        assert "{{student_name}}" not in html
        assert "window.print()" not in html  # no print dialog for a visitor just looking


@pytest.mark.parametrize("sheet", pictures.listed_sheets(), ids=lambda s: s["title"])
def test_each_picture_on_the_front_page_is_a_sheet_of_its_week(sheet: dict[str, str]):
    week = json.loads((pictures.SAMPLES_DIR / sheet["slug"] / "week.json").read_text())
    if sheet.get("file") == "guide.html":
        titles = [week["teacher_guide"]["title"]]
    else:
        titles = [w["data"].get("title") for d in week["days"] for w in d["worksheets"]]
    assert titles.count(sheet["title"]) == 1, "change lib/sampleSheets.json to a sheet of this week"
    assert pictures.picture_path(sheet).exists(), "run scripts/shoot_sample_sheets.py"


def test_no_picture_is_left_over_from_an_earlier_week():
    saved = set(pictures.SAMPLES_DIR.glob("*/sheets/*"))
    assert saved == {pictures.picture_path(s) for s in pictures.listed_sheets()}


def test_the_four_narrators_have_four_names():
    names = [json.loads((f / "week.json").read_text())["narrator"].split(",")[0] for f in FOLDERS]
    assert len(set(names)) == len(FOLDERS)


def test_the_front_page_credits_the_drawings_in_the_line_the_packets_print():
    copy = (ROOT / "frontend" / "lib" / "copy.ts").read_text()
    block = copy.split("pictureCredit: [", 1)[1].split("],", 1)[0]
    assert "".join(re.findall(r"text: '([^']*)'", block)) == art.CREDIT
