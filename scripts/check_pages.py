"""Print every sheet of a week in headless Chromium and report what the page check sees.

    venv/bin/python scripts/check_pages.py                      # the four front-page samples
    venv/bin/python scripts/check_pages.py path/to/week.json    # any stored week

For each sheet: how much of the Letter page it fills, and any problem (runs past one page, no day
bar or name line) or warning (mostly empty). Exits 1 when a sheet has a problem. Needs
Playwright with Chromium (`venv/bin/pip install playwright && venv/bin/playwright install
chromium`).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from authoring.page_check import check_pages, chromium_measurer  # noqa: E402
from weekdoc import WeekDoc  # noqa: E402


def main(paths: list[str]) -> int:
    measurer = chromium_measurer()
    if measurer is None:
        print("Playwright with Chromium is not installed; see this script's docstring.")
        return 2
    files = [Path(p) for p in paths] or sorted(
        (ROOT / "frontend" / "public" / "sample-week").glob("*/week.json")
    )
    failed = False
    for path in files:
        week = WeekDoc.model_validate(json.loads(path.read_text()))
        report = check_pages(week, measurer)
        print(f"\n{path.parent.name}")
        for sheet in report.sheets:
            print(f"  {sheet['filled']:>4.0%}  {sheet['sheet']}")
        for line in report.problems:
            print(f"  PROBLEM  {line}")
        for line in report.warnings:
            print(f"  warning  {line}")
        failed |= bool(report.problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
