# Sample week: Run a Food Truck (grade 7)

A front-page sample: the week the app writes for a seventh grader who works mostly on his own and
wants to run a business. It covers scarcity, opportunity cost and types of economies (civics and
economics), proportional reasoning and two-step equations (math), and persuasive writing
(English). The narrator is Rosa, who owns a bean taco truck. Rosa, the truck, the
town and every price are made up.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (12 sheets) |
| `guide.html` | The teacher guide |
| `prep.html` | The prep sheet: what to gather, and ten quick checks |
| `EDITS.md` | Every change made after the model wrote the week |
| `sheets/` | Pictures of the sheets the front page shows, taken by `scripts/shoot_sample_sheets.py` from the list in `frontend/lib/sampleSheets.json` |

## How it was made

Written on 24 December 2026 by the app's own author step (`python -m authoring`, prompt version
`2026-12-24.9`, hash `1eddafe1b0c7d3c3`), with no model override, set up as the hosted app is: the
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
../venv/bin/python -m authoring --student-json child.json --topic "Run a Food Truck" \
  --standards VA.MATH.7.7.3,VA.MATH.7.7.12,VA.HISTORY.7.ce.11,VA.ENGLISH.7.7.w.1.c --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Marcus", "grade": 7, "reading_level": "grade 7", "interests": ["cooking", "running a business", "basketball"], "parent_notes": "Works mostly on his own. Wants to start a small business one day."}
```

| | |
|---|---|
| Runs | One, with prompt `2026-12-24.9`. The app's current prompt, `2026-12-24.10`, changes how picture pages are planned up to grade 5 and asks for a story on the best part of the topic |
| This run | $0.30 on OpenRouter, 3 minutes 51 seconds, no repairs |
| Picture pages | The food truck beside each title, and Thursday's bar graph. In grades 6 to 8 a picture is used only where it carries information |
| Gate | `completeness_problems`: none. No warnings |
| Page check | Ran. 12 sheets, each on one Letter page (84% full on average, from 67% to 96%) |
| Fact audit | Google Gemini 4 Hydrogen, as in the app: 35 claims checked, passed, no findings |
| Printed | The teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Read by Claude Opus 5.6 on 24 December 2026, after the fact audit. The last column says what each
claim rests on or where to confirm it.

| Claim | Status | Rests on |
|---|---|---|
| Scarcity is having limited resources compared with what people want; opportunity cost is the value of the next-best option, not of every option passed up | Correct | VA standard CE.11 wording; standard economics definitions |
| Free-market, command and mixed ways to decide who gets the curb; one decision doesn't classify a whole economy (guide) | Correct | VA standard CE.11 |
| Productivity, innovation, human capital, and the difference between orders packed and orders sold | Correct | Standard definitions |
| Revenue is not profit; a variable cost changes with orders and a fixed cost doesn't; break-even covers all costs exactly | Correct | Standard definitions |
| Profit is 5n − 90 when an order sells for $8, costs $3 and fixed costs are $90 | Correct | Worked by hand |
| Recipe, equation and graph answers | Correct | Worked by hand: 48 tacos, 4, 12 cups, 3 bags; 9, 1.5, 32, 7.5, 8, 5; 18 orders, −$5; 21, 12, 23, 18, 20, 5 (22.5 rounds up to 23); 16, 4; 48, 12, 18, $30, 2 |
