# Sample week: Backyard Birds (kindergarten)

A front-page sample: the week the app writes for a pre-reader who loves birds. A grown-up reads
everything aloud. The week covers what living things need (science), counting to 20 and picture
graphs (math), and first sounds (reading). The narrator is Pip, a black-capped chickadee.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (11 sheets) |
| `guide.html` | The teacher guide |
| `prep.html` | The prep sheet: what to gather, and ten quick checks |
| `EDITS.md` | Every change made after the model wrote the week |

## How it was made

Written on 24 December 2026 by the app's own author step (`python -m authoring`, prompt version
`2026-12-24.2`, hash `099f0c7012f3907f`), with no model override, the page check on and the
second-model review off. The run record names the model as `openai/gpt-6.2-sol`, the app's author
model, for the plan and the week. Another model (`google/gemini-4-hydrogen`) then checked every
statement and sum without being told who wrote the week, and the whole week was read against the
checklist in the front-page hand-off. Every change after generation is listed in
[EDITS.md](EDITS.md); the unedited week is the version of `week.json` committed just before the
edits. The three pages are printed from `week.json` by the live renderer with
`venv/bin/python scripts/render_sample_weeks.py`, and `tests/test_sample_weeks.py` fails if they
drift from a fresh render.

```bash
cd src
../venv/bin/python -m authoring --student-json child.json --topic "Backyard Birds" \
  --standards VA.SCIENCE.K.k.7.a,VA.MATH.K.k.1,VA.MATH.K.k.11,VA.ENGLISH.K.k.ffr.3.b --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Rosie", "grade": 0, "reading_level": "Pre-reader: knows most letter names and a few letter sounds; a grown-up reads everything aloud", "interests": ["birds", "drawing", "playing outside"], "parent_notes": "Loves counting things and watching the bird feeder from the kitchen window. Short attention span for sitting still."}
```

| | |
|---|---|
| Runs | One run with prompt `2026-12-24.2`. The version before it came from `z-ai/glm-5.3` and prompt `2026-12-23.6` |
| This run | $0.15 on OpenRouter, 2 minutes 19 seconds, no repairs |
| Gate | `completeness_problems`: none |
| Page check | Ran. 11 sheets, each on one Letter page (29% to 57% full). Warnings: Monday's "Match Each Bird Need" (34%) and Tuesday's "Sort Words by First Sound" (29%) are mostly empty |
| Second-model fact audit | 18 claims, no findings |
| Printed | 11 child's sheets, each one Letter sheet in Chromium's print to PDF; the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 24 December 2026.

| Claim | Status | Source |
|---|---|---|
| Birds need food, water, shelter, air and space | Correct | VA standard K.7.a wording |
| A black-capped chickadee eats seeds and taps a seed to crack it open | Correct | All About Birds (Cornell Lab), Black-capped Chickadee: takes one seed at a time and hammers it open |
| A thick shrub blocks wind and is shelter; most birds use nests mainly for eggs and young (guide) | Correct | All About Birds: chickadees roost in dense vegetation or cavities; nests are built for breeding |
| Other birds may eat insects, fruit or nectar (guide) | Correct | Standard |
| First sounds: bird, boot, bug, beak, bush, box, bag /b/; seed, sock, sand, soil, sun /s/ | Correct | VA standard K.ffr.3.b; standard letter-sound correspondences |
| Counting and graph answers | Correct | Counted on the printed page: 0, 6 and 14 dots; the report names the feeder 3 times, the fence twice and the shrub never; graph rows 3, 2, 0 |
