# Sample week: Moon Base (grade 4)

A front-page sample: the week the app writes for a fourth grader who loves space and reads on
her own. It covers the Moon's phases and the tides, and the sizes and makeup of the Sun, Earth
and Moon (science). It also covers comparing fractions, fractions as division, and elapsed time
(math). The narrator is Mira, an engineer at Crater Base. It has no reading or writing skill, because the
standards data has no Virginia grade 4 English standards yet.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (13 sheets) |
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
../venv/bin/python -m authoring --student-json child.json --topic "Moon Base" \
  --standards VA.SCIENCE.4.4.6.c,VA.SCIENCE.4.4.6.d,VA.MATH.4.4.2,VA.MATH.4.4.9 --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Ava", "grade": 4, "reading_level": "grade 4", "interests": ["space", "astronauts", "building with blocks"], "parent_notes": "Reads on her own and likes to know how things work. Fractions are new this year."}
```

| | |
|---|---|
| Runs | One run with prompt `2026-12-24.2`. The version before it came from `z-ai/glm-5.3` and prompt `2026-12-23.6` |
| This run | $0.19 on OpenRouter, 3 minutes, no repairs |
| Gate | `completeness_problems`: none |
| Page check | Ran. 13 sheets, each on one Letter page (29% to 87% full after the edits). Warnings: Tuesday's "Match Each Moon Phase to Its Clue" (29%) and Wednesday's "Compare Fraction Pairs Without Drawing" (30%) are mostly empty |
| Second-model fact audit | 35 claims, one finding, fixed (edit 1): Wednesday's block strips need 12 blocks and the gather list said 8 |
| Printed | 13 child's sheets, each one Letter sheet in Chromium's print to PDF; the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 24 December 2026.

| Claim | Status | Source |
|---|---|---|
| The Sun is about 109 Earths wide; Earth is almost four times as wide as the Moon | Correct | NASA Sun facts; NASA Moon facts: radius about 1,080 miles, 27% of Earth's |
| The Moon orbits Earth while Earth orbits the Sun | Correct | NASA |
| The Sun formed about 4.6 billion years ago, Earth about 4.5 billion, and the Moon after Earth | Correct | NASA: solar system formation about 4.6 billion years ago, Earth about 4.5 billion |
| Earth and the Moon are rocky; the Sun is mostly very hot hydrogen and helium with no solid surface | Correct | NASA Sun facts |
| Phases: sunlight usually lights half the Moon, and we see different amounts of that half; new, first quarter, full, third quarter | Correct | NASA Moon phases |
| Earth's shadow on the Moon is a lunar eclipse, not a phase (guide) | Correct | NASA Moon phases |
| The Moon and the Sun both pull on the oceans; the tidal range is larger at new and full moon (spring tides, any season) and smaller at the quarters (neap tides) | Correct | NOAA, "What are spring and neap tides?" |
| The phase doesn't give the time of high tide; a local tide table predicts times and heights | Correct | NOAA tide predictions are made for each place |
| Fractions, comparisons and elapsed-time answers | Correct | Worked by hand: 1/2 = 3/6 = 4/8; 2 ÷ 3 = 2/3, 1 ÷ 3 = 1/3, 2 ÷ 4 = 1/2, 3 ÷ 4 = 3/4; the eight comparisons; plans C, A, B; 25 min, 10:05, 15 min; 25, 9:15, 8:45, 85, 9:45; 10:15 and 5 min |
