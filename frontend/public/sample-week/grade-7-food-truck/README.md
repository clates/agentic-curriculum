# Sample week: Run a Food Truck (grade 7)

A front-page sample: the week the app writes for a seventh grader who works mostly on his own and
wants to run a business. It covers scarcity, opportunity cost and types of economies (civics and
economics), proportional reasoning and two-step equations (math), and persuasive writing
(English). The narrator is Chef Bea. Bea, her truck and every number are made up, and the first
reading says so.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (12 sheets; each hands-on card prints at the foot of a page) |
| `guide.html` | The teacher guide |
| `prep.html` | The prep sheet: what to gather, and ten quick checks |
| `EDITS.md` | Every change made after the model wrote the week |

## How it was made

Written on 21 December 2026 by the app's own author step (`python -m authoring`, prompt version
`2026-12-21.2`, hash `a8dedb86b06108ea`), with no model override. The run record names the model
as `z-ai/glm-5.3`, the app's live author model. Then it was reviewed against the checklist in
the front-page hand-off. Every change after generation is listed in [EDITS.md](EDITS.md); the
unedited week is the first version of `week.json` in this folder's git history. The three pages
are printed from `week.json` by the live renderer with
`venv/bin/python scripts/render_sample_weeks.py`, and `tests/test_sample_weeks.py` fails if
they drift from a fresh render.

```bash
cd src
../venv/bin/python -m authoring --student-json child.json --topic "Run a Food Truck" \
  --standards VA.MATH.7.7.3,VA.MATH.7.7.12,VA.HISTORY.7.ce.11,VA.ENGLISH.7.7.w.1.c --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Marcus", "grade": 7, "reading_level": "grade 7", "interests": ["cooking", "running a business", "basketball"], "parent_notes": "Works mostly on his own. Wants to start a small business one day."}
```

| | |
|---|---|
| Runs | Two runs. This is the second. The first ($0.47, three repairs) ran past one page on six sheets against four here |
| This run | $0.16 on OpenRouter, 15 minutes, no repairs |
| Gate | `completeness_problems`: none, against `standards_data/va_standards.json` |
| Printed | 12 child's sheets. Before the hands-on cards moved onto pages (23 December 2026) each page was one Letter sheet in Chromium's print preview (after edit 4); not checked again since; the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 21 December 2026.

| Claim | Status | Source |
|---|---|---|
| Scarcity; opportunity cost is the single best thing given up; producers and consumers | Correct | VA standard CE.11 wording and the VDOE Civics and Economics curriculum framework |
| What to make, how to make it, for whom: the basic economic questions | Correct | VDOE framework, CE.11 |
| Competition, innovation and productivity | Correct | VDOE framework, CE.11 and CE.12 |
| Free-market, command and mixed economies; most real countries, including the United States, are mixed | Correct | VDOE framework, CE.11 |
| Food trucks need permits and pass health inspections | Correct | Standard city and county rules |
| All prices, costs, quantities and the loan | Made up, and the page says so | Story numbers |
| Ratio, rate and equation answers | Correct | Checked by hand: 10 lb, 80 tortillas; $0.25 and $0.20; 10 tbsp; 45 ÷ 6 = 7.5; 80, 10, 15, $2.50, $3, 15 mpg, $0.02, 3; x = 40; 40 ÷ 3 = 13.33, so 14; a $10 loss at 10 tacos; 10, 20, 18, 15, 12, 13, 6; 60, 3 times, 15 more, 6 trays |
| Lemonade earns $0.50 a cup on Wednesday and $2 a cup on Thursday | **Was inconsistent, fixed** (edit 2) | Now $0.50 on both days; the Thursday answer is $10 |
| The pitch: 60 tacos at $3 profit is $180 a day; twelve busy days cover $2,000 | Correct | 12 x $180 = $2,160 |
