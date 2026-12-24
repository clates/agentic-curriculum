# Sample week: Moon Base (grade 4)

A front-page sample: the week the app writes for a fourth grader who loves space and reads on
her own. It covers the Moon's phases and the tides, and the sizes and makeup of the Sun, Earth
and Moon (science). It also covers comparing fractions, fractions as division, and elapsed time
(math). The narrator is Commander Kit, an astronaut at Crater Rim Base who wants to send a live view
of Earth. It has no reading or writing skill, because the
standards data has no Virginia grade 4 English standards yet.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (13 sheets) |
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
../venv/bin/python -m authoring --student-json child.json --topic "Moon Base" \
  --standards VA.SCIENCE.4.4.6.c,VA.SCIENCE.4.4.6.d,VA.MATH.4.4.2,VA.MATH.4.4.9 --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Ava", "grade": 4, "reading_level": "grade 4", "interests": ["space", "astronauts", "building with blocks"], "parent_notes": "Reads on her own and likes to know how things work. Fractions are new this year."}
```

| | |
|---|---|
| Runs | Two. The first, with prompt `2026-12-24.9`, had one day of picture pages and a story about storage trays, so the prompt was changed to plan the picture pages first and to keep the story on the best part of the topic |
| This run | $0.36 on OpenRouter, 4 minutes 41 seconds, one repair of the plan (a line too long) |
| Picture pages | Tuesday: shade the Moon as seen from Earth at four places on its orbit. Wednesday: a picture graph of battery cells. Friday: put six jobs in order. Each reading has a drawing to color |
| Gate | `completeness_problems`: none. No warnings |
| Page check | Ran. 13 sheets, each on one Letter page (90% full on average, from 74% to 98%) |
| Fact audit | Google Gemini 4 Hydrogen, as in the app: 33 claims checked, passed, no findings |
| Printed | The teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Read by Claude Opus 5.6 on 24 December 2026, after the fact audit. The last column says what each
claim rests on or where to confirm it. NASA's Moon facts page was opened on the day; the other pages named were not.

| Claim | Status | Rests on |
|---|---|---|
| The Sun is by far the widest; Earth is almost four times as wide as the Moon | Correct | NASA Sun, Earth and Moon facts (12,742 km and 3,475 km: 3.7 times) |
| The Sun formed about 4.6 billion years ago; Earth and the Moon about 4.5 billion, the Moon after Earth began to form | Correct | NASA |
| Earth is mostly rock and metal, the Moon mostly rock, the Sun very hot gas, mostly hydrogen and helium | Correct | NASA; “gas” is the usual word at this grade, plasma the exact one |
| One side of the Moon generally faces Earth, and the far side still gets sunlight | Correct | NASA Moon facts |
| Phases: we see different amounts of the lit half; new, first quarter, full, third quarter, as shaded on the printed page | Correct | NASA Moon phases |
| The tidal range is larger near new and full moon and smaller at the quarters; high-tide times need a local tide table | Correct | NOAA, “What are spring and neap tides?” |
| Fraction, division and picture-graph answers | Correct | Worked by hand: 7/12, 3, 2/3; 10, 2/12, 8/12, 6/12 > 4/12; 1/2 < 2/3, 3/4 < 1 1/4 < 1 1/2, 1/4 < 2/3 < 3/4, 1 5/6 < 2 1/6, 3/4, 3 ÷ 4 = 3/4 |
| Elapsed-time answers | Correct | Worked by hand: 15 min, 10:45, 11:25; 35 min, 1 h 35 min, 11:35, 10:25, 12:25, 1:55 and 2:10; 11:55 and 12:10 |
