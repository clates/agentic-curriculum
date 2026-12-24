# Sample week: Backyard Birds (kindergarten)

A front-page sample: the week the app writes for a pre-reader who loves birds. A grown-up reads
everything aloud. The week covers what living things need (science), counting to 20 and picture
graphs (math), and first sounds (reading). The narrator is Meg, who watches birds from the
kitchen window.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (11 sheets) |
| `guide.html` | The teacher guide |
| `prep.html` | The prep sheet: what to gather, and ten quick checks |
| `EDITS.md` | Every change made after the model wrote the week |
| `sheets/` | Pictures of the sheets the front page shows, taken by `scripts/shoot_sample_sheets.py` from the list in `frontend/lib/sampleSheets.json` |

## How it was made

Written on 24 December 2026 by the app's own author step (`python -m authoring`, prompt version
`2026-12-24.10`, hash `a014d46fac55102a`), with no model override, set up as the hosted app is: the
page check and the fact audit on (`AUTHOR_AUDIT=repair`), the page review off. The run record names
the model as `openai/gpt-6.2-sol`, the app's author model, for the plan and the week. The whole
week was then read by Claude Opus 5.6, as printed pages and as data, for facts, sums, counts
against what is drawn, answer keys, reading level and safety. Every change after generation is listed in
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
| Runs | Two. The first, with prompt `2026-12-24.9`, had no page to work on with pictures on Monday and Tuesday, so the prompt was changed to plan the picture pages first |
| This run | $0.31 on OpenRouter, 4 minutes 1 second, one repair of the plan (a line too long) |
| Picture pages | Monday: link the bird to food, water and shelter. Tuesday: cut out eight pictures and sort them by first sound. Wednesday: count four groups of birds. Thursday: a picture graph. Friday: a yard to search, count and graph. Each reading has a drawing to color |
| Gate | `completeness_problems`: none. No warnings |
| Page check | Ran. 11 sheets, each on one Letter page (88% full on average, from 73% to 92%) |
| Fact audit | Google Gemini 4 Hydrogen, as in the app: 18 claims checked, passed, no findings |
| Printed | The teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Read by Claude Opus 5.6 on 24 December 2026, after the fact audit. The last column says what each
claim rests on or where to confirm it. Outside pages it names were not opened again on the day.

| Claim | Status | Rests on |
|---|---|---|
| Birds need food, water, shelter, air and space | Correct | VA standard K.7.a wording |
| An evergreen keeps its needles in winter and gives a bird cover from wind | Correct | All About Birds (Cornell Lab) on cover; standard |
| Some songbirds eat worms, others seeds or fruit; what a bird eats depends on its kind | Correct | All About Birds |
| Nests are mostly for eggs and young, not a year-round bed (guide) | Correct | All About Birds: nests are built for breeding |
| First sounds: ball, bell, book, bird /b/; snail, spoon, sun, seed, songbird /s/ | Correct | VA standard K.ffr.3.b; standard letter-sound correspondences |
| A bird seen in two looks counts once in each; no birds in view doesn't mean none nearby | Correct | Follows from how the week counts |
| Counting and graph answers | Correct | Checked by hand against the printed pages: groups of 12, 4, 7 and 9; looks of 2, 4, 0, 3, 1; 3 songbirds, 2 evergreen trees, 4 worms |
