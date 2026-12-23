# Sample week: Run a Food Truck (grade 7)

A front-page sample: the week the app writes for a seventh grader who works mostly on his own and
wants to run a business. It covers scarcity, opportunity cost and types of economies (civics and
economics), proportional reasoning and two-step equations (math), and persuasive writing
(English). The narrator is Chef Rosa. Rosa, her truck, the towns and every number are made up,
and the first reading says so.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (12 sheets; each hands-on card prints at the foot of a page) |
| `guide.html` | The teacher guide |
| `prep.html` | The prep sheet: what to gather, and ten quick checks |
| `EDITS.md` | Every change made after the model wrote the week |

## How it was made

Written on 23 December 2026 by the app's own author step (`python -m authoring`, prompt version
`2026-12-23.6`, hash `d663c8b741ee0c37`), with no model override, the page check and the
second-model review on. The run record names the model as `z-ai/glm-5.3`, the app's live author
model. Then it was reviewed against the checklist in the front-page hand-off. Every change after
generation is listed in [EDITS.md](EDITS.md); the unedited week is the version of `week.json`
committed just before the edits. The three pages are printed from `week.json` by the live
renderer with `venv/bin/python scripts/render_sample_weeks.py`, and `tests/test_sample_weeks.py`
fails if they drift from a fresh render.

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
| Runs | One run with prompt `2026-12-23.6`. Earlier versions of this sample came from prompt `2026-12-21.2` |
| This run | $0.33 on OpenRouter ($0.30 writing, $0.04 review), 12 minutes, 2 repairs: a plan missing its fields, and Wednesday's and Thursday's readings running past one Letter page, caught by the page check |
| Gate | `completeness_problems`: none |
| Page check | Ran. 12 sheets, each within one Letter page by its measure (32% to 100% full). Warning: Thursday's "The Town Grid" fills 32% of its sheet. Tuesday's reading measured 100% yet printed a second sheet in Chromium's print to PDF (edit 2) |
| Review | Ran, no errors, no findings |
| Printed | 12 child's sheets, each one Letter sheet in Chromium's print preview (after edit 2); the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 23 December 2026.

| Claim | Status | Source |
|---|---|---|
| Scarcity means not enough for everyone who wants it; every choice has an opportunity cost, the next-best thing given up | Correct | VA standard CE.11 wording; standard economics definitions |
| Producers make and sell; consumers buy and use | Correct | Standard definitions |
| A free market leaves most choices to buyers and sellers, a command economy to a government plan; the United States is a mixed economy | Correct | VA standard CE.11; standard definitions |
| Innovation is a new idea that makes something better; productivity is more output for the same effort | Correct | Standard definitions |
| A fixed cost stays the same however much you sell; a variable cost grows with each unit; break-even is no profit and no loss | Correct | Standard definitions |
| A claim, reasons, evidence and answering the listener's concern make a persuasive pitch | Correct for grade 7 | VA standard 7.W.1.c |
| Doubling a recipe and cooking time (guide) | **Was loose, fixed** (edit 1) | Cooking time can change with batch size; the guide said it stays the same |
| Ratio, unit-rate, equation and graph answers | Correct | Checked by hand: 10 batches, 80 tacos, $320; 3 batches; 12 tacos and tortillas; $8; 20 and 30 cups, $50, 24-pack at $0.375 against $0.50, 5 tacos, 5 hours; 18 and 30 tacos to break even, 15 bowls, $7.50 short; n = 18, 4, 4, 8, 36; courts, 42, 66, $150; 10 cups, $2.50, 18, 60 |
