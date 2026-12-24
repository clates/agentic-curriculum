"""Take the front page's pictures of sheets from the rendered sample weeks.

``frontend/lib/sampleSheets.json`` lists every sheet the front page shows, by sample and by the
title printed on it (the teacher guide by its heading, with ``"file": "guide.html"``). Each picture
is one Letter sheet, margins included, as a WebP file in the sample's ``sheets/`` folder. Pictures
no longer on the list are removed. ``tests/test_sample_weeks.py`` fails when a listed title is no
longer in its week or a picture is missing.

    venv/bin/python scripts/render_sample_weeks.py    # first, when a week changed
    venv/bin/python scripts/shoot_sample_sheets.py

Needs Playwright with Chromium (``venv/bin/pip install -r requirements-dev.txt && venv/bin/playwright
install chromium``).
"""

from __future__ import annotations

import base64
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLES_DIR = ROOT / "frontend" / "public" / "sample-week"
SHEETS_LIST = ROOT / "frontend" / "lib" / "sampleSheets.json"

# A Letter sheet in CSS pixels, taken at 1.5 times that: twice the widest size on the front page.
WIDTH, HEIGHT, SCALE, QUALITY = 816, 1056, 1.5, 88
_LETTER = f"""
  html, body {{ margin: 0 !important; padding: 0 !important; background: #fff !important; }}
  .page {{ box-sizing: border-box; width: {WIDTH}px !important; max-width: none !important;
           height: {HEIGHT}px; min-height: 0 !important; margin: 0 !important;
           padding: 0.45in 0.5in !important; overflow: hidden; box-shadow: none !important; }}
"""

# A guide's day can run past one sheet. Its picture ends where a printer would break the page: after
# the last block that fits, and never on a heading.
_BREAK = """
(page, foot) => {
  const end = page.getBoundingClientRect().top + foot;
  const blocks = [...page.children].filter((e) => e.tagName !== 'STYLE');
  let keep = blocks.findIndex((e) => e.getBoundingClientRect().bottom > end);
  if (keep < 0) return;
  while (keep > 0 && /^H[1-6]$/.test(blocks[keep - 1].tagName)) keep--;
  blocks.slice(keep).forEach((e) => (e.style.display = 'none'));
}
"""


def listed_sheets() -> list[dict[str, str]]:
    places = json.loads(SHEETS_LIST.read_text())
    return [*places["hero"], *places["row"], places["guide"]]


def picture_path(sheet: dict[str, str]) -> Path:
    """Where a sheet's picture is saved; ``sheetPicture`` in Landing.tsx builds the same path."""
    name = re.sub(r"[^a-z0-9]+", "-", sheet["title"].lower()).strip("-")
    return SAMPLES_DIR / sheet["slug"] / "sheets" / f"{name}.webp"


def main() -> int:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright is not installed; see this script's docstring.")
        return 2
    sheets = listed_sheets()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(
            viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=SCALE
        )
        page.emulate_media(media="print")
        devtools = page.context.new_cdp_session(page)
        for sheet in sheets:
            html = (SAMPLES_DIR / sheet["slug"] / sheet.get("file", "pages.html")).read_text()
            page.set_content(html, wait_until="load")
            page.add_style_tag(content=_LETTER)
            page.evaluate("document.fonts.ready")
            found = page.locator(".page").filter(has=page.get_by_text(sheet["title"], exact=True))
            if found.count() == 0:
                print(f"no sheet titled {sheet['title']!r} in {sheet['slug']}")
                return 1
            found.first.evaluate(_BREAK, HEIGHT - 43)
            box = found.first.bounding_box()
            clip = {"x": 0, "y": box["y"], "width": WIDTH, "height": HEIGHT, "scale": 1}
            shot = devtools.send(
                "Page.captureScreenshot",
                {
                    "format": "webp",
                    "quality": QUALITY,
                    "clip": clip,
                    "captureBeyondViewport": True,
                },
            )
            path = picture_path(sheet)
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(base64.b64decode(shot["data"]))
            print(f"{path.stat().st_size / 1024:>5.0f} KB  {path.relative_to(ROOT)}")
        browser.close()
    kept = {picture_path(s) for s in sheets}
    for old in set(SAMPLES_DIR.glob("*/sheets/*.webp")) - kept:
        old.unlink()
        print(f"removed   {old.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
