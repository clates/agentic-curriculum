"""Measure how much of its square each library drawing fills: ``src/weekdoc/art/ink.json``.

A drawing sits in a 72 by 72 square, often with a wide margin: a battery fills the middle third of
it. Graph rows use the measured box to print it as large as the row allows (``art.trimmed``).

    venv/bin/python scripts/measure_art.py    # after a drawing is added or redrawn

Needs Playwright with Chromium (``requirements-dev.txt``).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ART = Path(__file__).resolve().parents[1] / "src" / "weekdoc" / "art"

# The painted pixels, at four to the unit, so strokes count.
_INK_JS = """
async (svg) => {
  const img = new Image();
  img.src = 'data:image/svg+xml;utf8,' + encodeURIComponent(svg);
  await img.decode();
  const n = 288, c = new OffscreenCanvas(n, n).getContext('2d');
  c.drawImage(img, 0, 0, n, n);
  const d = c.getImageData(0, 0, n, n).data;
  let l = n, t = n, r = 0, b = 0;
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if (d[(y * n + x) * 4 + 3] > 20) {
    l = Math.min(l, x); r = Math.max(r, x + 1); t = Math.min(t, y); b = Math.max(b, y + 1);
  }
  return [l / 4, t / 4, (r - l) / 4, (b - t) / 4];
}
"""


def measure() -> dict[str, list[float]]:
    """id -> [x, y, width, height] of the outline's ink, in the drawing's own units."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        out = {
            f.stem: page.evaluate(
                _INK_JS,
                f.read_text(encoding="utf-8").replace("<svg ", '<svg width="288" height="288" ', 1),
            )
            for f in sorted((ART / "outline").glob("*.svg"))
        }
        browser.close()
    return out


def main() -> int:
    boxes = measure()
    lines = ",\n".join(f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in boxes.items())
    (ART / "ink.json").write_text("{\n" + lines + "\n}\n", encoding="utf-8")
    print(f"measured {len(boxes)} drawings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
