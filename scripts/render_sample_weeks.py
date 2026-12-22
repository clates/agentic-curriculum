"""Render the front page's sample weeks from their committed week.json.

Each sample lives in ``frontend/public/sample-week/<slug>/``: ``week.json`` (written by the live
author pipeline, then reviewed; edits logged in ``EDITS.md``) and the three pages printed from it
by the live renderer, ``pages.html``, ``guide.html`` and ``prep.html``. The pages are only ever
written by this script, and ``tests/test_sample_weeks.py`` fails when they differ from a fresh
render, so a renderer change shows up in the samples.

    venv/bin/python scripts/render_sample_weeks.py          # rewrite every sample's pages
    venv/bin/python scripts/render_sample_weeks.py --check  # exit 1 if any page is stale
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from weekdoc import WeekDoc  # noqa: E402
from weekdoc.render import render_packet, render_prep_sheet, render_teacher_guide  # noqa: E402

SAMPLES_DIR = ROOT / "frontend" / "public" / "sample-week"

# The made-up child each sample was written for. Never a real child's name.
NAMES = {
    "kindergarten-backyard-birds": "Rosie",
    "grade-2-frogs": "Theo",
    "grade-4-moon-base": "Ava",
    "grade-7-food-truck": "Marcus",
}

# The shared back link and phone scaling (see sample-page.js); screen only, print is untouched.
SAMPLE_HEAD = (
    '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
    '  <link rel="stylesheet" href="/sample-week/sample-page.css">\n'
    '  <script src="/sample-week/sample-page.js" defer></script>\n'
)
_CHARSET = '  <meta charset="UTF-8">\n'
# The app's packets open the print dialog on load; a visitor browsing a sample should not get one.
_AUTO_PRINT = '\n<script>window.addEventListener("load", () => window.print());</script>'


def _with_sample_head(html: str) -> str:
    if _CHARSET not in html:
        raise ValueError("rendered page has no charset line to put the sample head after")
    return html.replace(_AUTO_PRINT, "").replace(_CHARSET, _CHARSET + SAMPLE_HEAD, 1)


def sample_dirs() -> list[Path]:
    return sorted(p.parent for p in SAMPLES_DIR.glob("*/week.json"))


def render_sample(folder: Path) -> dict[str, str]:
    """The three pages for one sample folder, as the files they are saved as."""
    week = WeekDoc.model_validate(json.loads((folder / "week.json").read_text()))
    name = NAMES[folder.name]
    return {
        "pages.html": _with_sample_head(render_packet(week, name)),
        "guide.html": _with_sample_head(render_teacher_guide(week, name)),
        "prep.html": _with_sample_head(render_prep_sheet(week, name)),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="only report stale pages")
    args = ap.parse_args(argv)
    stale = []
    for folder in sample_dirs():
        for filename, html in render_sample(folder).items():
            path = folder / filename
            if path.exists() and path.read_text() == html:
                continue
            stale.append(path.relative_to(ROOT))
            if not args.check:
                path.write_text(html)
    for path in stale:
        print(f"{'stale' if args.check else 'wrote'}: {path}")
    return 1 if args.check and stale else 0


if __name__ == "__main__":
    raise SystemExit(main())
