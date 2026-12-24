# Sample week: Run a Food Truck (grade 7)

A front-page sample: the week the app writes for a seventh grader who works mostly on his own and
wants to run a business. It covers scarcity, opportunity cost and types of economies (civics and
economics), proportional reasoning and two-step equations (math), and persuasive writing
(English). The narrator is Rosa Vega, who owns the Corner Wrap Truck. Rosa, the truck, the
city and every price are made up.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (11 sheets) |
| `guide.html` | The teacher guide |
| `prep.html` | The prep sheet: what to gather, and ten quick checks |
| `EDITS.md` | Every change made after the model wrote the week |

## How it was made

Written on 24 December 2026 by the app's own author step (`python -m authoring`, prompt version
`2026-12-24.3`, hash `9d437d00a87bda5b`), with no model override, the page check on and the
second-model review off. The run record names the model as `openai/gpt-6.2-sol`, the app's author
model, for the plan and the week. Two other models then checked every statement and sum of the
unedited week without being told who wrote it, and the whole week was read against the checklist
in the front-page hand-off. Every change after generation is listed in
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
| Runs | One run with prompt `2026-12-24.3`. The version before it, from the same model and prompt `2026-12-24.2`, left too much of its sheets empty |
| Prompt | Written with `2026-12-24.3`, not the app's current `2026-12-24.5`. Three rules have been reworded since: when to say "go with a grown-up" (rule 23), how full a reading page may be and the longest reading in grades 6 to 8, now 270 words (rule 21), and one large drawing box to a page (rule 24) |
| This run | $0.30 on OpenRouter, 4 minutes 26 seconds, 2 repairs: one of the plan, and one of Thursday alone |
| Gate | `completeness_problems`: none |
| Page check | Ran. 11 sheets, each on one Letter page (82% full on average, none under 40%). No warnings |
| Fact audits | Claude Opus 5.6: 26 claims, no findings. Gemini 4 Hydrogen: 35 claims, no findings |
| Printed | 11 child's sheets, each one Letter sheet in Chromium's print to PDF; the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 24 December 2026.

| Claim | Status | Source |
|---|---|---|
| Scarcity is not having enough of a resource to meet every want at once; opportunity cost is the value of the next-best option, not of every option passed up | Correct | VA standard CE.11 wording; standard economics definitions |
| Free-market, command and mixed ways to assign vending spots | Correct for grade 7 | VA standard CE.11; the guide says the balance in a mixed economy can vary |
| Technology, innovation, human capital, and productivity as output per labor hour | Correct | Standard definitions |
| Revenue is not profit; a variable cost changes with sales and a fixed cost doesn't; break-even covers all costs exactly | Correct | Standard definitions |
| Profit is 4x − 96 when a wrap sells for $6, costs $2 and fixed costs are $96 | Correct | Worked by hand |
| Capacity limits sales, and an estimate is not a promise | Correct | Standard definitions |
| Recipe, cost, equation and rate answers | Correct | Worked by hand: 3 cups, 20 wraps, 6 cups; 6, 10, 28, 1.5, 5, 4 packages; $54, −$56; 24, 32, 30, 30, 36 wraps; 27 wraps in 45 minutes; 36 wraps, 9 cups, 24 wraps, −$16, $64 |
