# Sample week: Moon Base (grade 4)

A front-page sample: the week the app writes for a fourth grader who loves space and reads on
her own. It covers the Moon's phases and the tides, and the sizes and makeup of the Sun, Earth
and Moon (science). It also covers comparing fractions, fractions as division, and elapsed time
(math). The narrator is Rook, an astronaut at Crater Base. It has no reading or writing skill, because the
standards data has no Virginia grade 4 English standards yet.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (12 sheets) |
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
../venv/bin/python -m authoring --student-json child.json --topic "Moon Base" \
  --standards VA.SCIENCE.4.4.6.c,VA.SCIENCE.4.4.6.d,VA.MATH.4.4.2,VA.MATH.4.4.9 --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Ava", "grade": 4, "reading_level": "grade 4", "interests": ["space", "astronauts", "building with blocks"], "parent_notes": "Reads on her own and likes to know how things work. Fractions are new this year."}
```

| | |
|---|---|
| Runs | One run with prompt `2026-12-24.3`. The version before it, from the same model and prompt `2026-12-24.2`, left too much of its sheets empty |
| Prompt | Written with `2026-12-24.3`, not the app's current `2026-12-24.5`. Three rules have been reworded since: when to say "go with a grown-up" (rule 23), how full a reading page may be and the longest reading in grades 6 to 8, now 270 words (rule 21), and one large drawing box to a page (rule 24) |
| This run | $0.21 on OpenRouter, 3 minutes 19 seconds, no repairs |
| Gate | `completeness_problems`: none |
| Page check | Ran. 12 sheets, each on one Letter page (84% full on average, none under 40%). No warnings |
| Fact audits | Claude Opus 5.6: 35 claims, no findings. Gemini 4 Hydrogen: 30 claims, no findings |
| Printed | 12 child's sheets, each one Letter sheet in Chromium's print to PDF; the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 24 December 2026.

| Claim | Status | Source |
|---|---|---|
| The Sun is by far the largest of the three, and Earth is larger than the Moon | Correct | NASA Sun, Earth and Moon facts |
| Earth orbits the Sun; the Moon orbits Earth and travels with it | Correct | NASA |
| Earth and the Moon are rocky; the Sun is mostly hydrogen and helium, mostly as plasma | Correct | NASA Sun facts |
| The Sun formed first; Earth and the Moon are both about 4.5 billion years old, and the Moon formed early in Earth's history | Correct | NASA Sun, Earth and Moon facts |
| Phases: sunlight lights about half the Moon, except in a lunar eclipse, and we see different amounts of that half; new, first quarter, full, third quarter | Correct | NASA Moon phases |
| The Moon's gravity is the main cause of tides and the Sun's affects them too; the range tends to be larger at new and full moon and smaller at the quarters | Correct | NOAA, "What are spring and neap tides?" |
| The phase doesn't give the time of high tide; each town checks its own tide chart | Correct | NOAA tide predictions are made for each place |
| Fractions, comparisons and elapsed-time answers | Correct | Worked by hand, with the shaded plans checked on the printed page: 1/2, 2/4, 3/8, 6/16, 3/4, 4/8; 5/8 open; 2/3, 3/4 and 3/5 of a roll; 25 min, 10:30, 12:10; 35 min, 1 h 20 min, 11:33, 12:05, 1 h 5 min, 12:22; 12:19 |
