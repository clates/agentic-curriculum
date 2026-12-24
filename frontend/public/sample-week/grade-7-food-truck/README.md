# Sample week: Run a Food Truck (grade 7)

A front-page sample: the week the app writes for a seventh grader who works mostly on his own and
wants to run a business. It covers scarcity, opportunity cost and types of economies (civics and
economics), proportional reasoning and two-step equations (math), and persuasive writing
(English). The narrator is Jules, who owns the truck Backboard Bites. Jules, the truck, the
town and every price are made up.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (12 sheets) |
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
../venv/bin/python -m authoring --student-json child.json --topic "Run a Food Truck" \
  --standards VA.MATH.7.7.3,VA.MATH.7.7.12,VA.HISTORY.7.ce.11,VA.ENGLISH.7.7.w.1.c --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Marcus", "grade": 7, "reading_level": "grade 7", "interests": ["cooking", "running a business", "basketball"], "parent_notes": "Works mostly on his own. Wants to start a small business one day."}
```

| | |
|---|---|
| Runs | One run with prompt `2026-12-24.2`. The version before it came from `z-ai/glm-5.3` and prompt `2026-12-23.6` |
| This run | $0.18 on OpenRouter, 3 minutes, no repairs |
| Gate | `completeness_problems`: none |
| Page check | Ran. 12 sheets, each on one Letter page (45% to 85% full). No warnings |
| Second-model fact audit | 26 claims, no findings |
| Printed | 12 child's sheets, each one Letter sheet in Chromium's print to PDF; the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 24 December 2026.

| Claim | Status | Source |
|---|---|---|
| Scarcity is having less of a resource than people want to use; opportunity cost is the value of the next-best option, not of every option passed up | Correct | VA standard CE.11 wording; standard economics definitions |
| Producers make or sell goods and services; consumers buy or use them | Correct | Standard definitions |
| Free-market, command and mixed ways to assign vending spots | Correct for grade 7 | VA standard CE.11; the guide says they are simplified examples |
| Technology, innovation, human capital and productivity | Correct | Standard definitions |
| Revenue is not profit; a fixed cost stays the same as sales change; break-even covers costs exactly | Correct | Standard definitions |
| Profit is 4x − 36 when a wrap sells for $7, costs $3 and the fee is $36 | Correct | The week states what the model leaves out: every wrap made is sold, and only ingredients and the fee count |
| Recipe, cost, equation and rate answers | Correct | Worked by hand: 4 cups, $12; 6 cups, $3, $60, 36 wraps, 16 wraps; $4, 20 cups; 9, 24, 14 wraps, $56; 12, 16 and 4 orders per hour; 6 cups, $12, $60, 24 wraps; guide: $4 loss at 8 sales, $46 with two unsold wraps |
