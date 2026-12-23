# Sample week: Moon Base (grade 4)

A front-page sample: the week the app writes for a fourth grader who loves space and reads on
her own. It covers the Moon's phases and the tides, and the sizes and makeup of the Sun, Earth
and Moon (science). It also covers comparing fractions, fractions as division, and elapsed time
(math). The narrator is Commander Nova. It has no reading or writing skill, because the
standards data has no Virginia grade 4 English standards yet.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edit in `EDITS.md` |
| `pages.html` | The child's pages (13 sheets; each hands-on card prints at the foot of a page) |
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
../venv/bin/python -m authoring --student-json child.json --topic "Moon Base" \
  --standards VA.SCIENCE.4.4.6.c,VA.SCIENCE.4.4.6.d,VA.MATH.4.4.2,VA.MATH.4.4.9 --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Ava", "grade": 4, "reading_level": "grade 4", "interests": ["space", "astronauts", "building with blocks"], "parent_notes": "Reads on her own and likes to know how things work. Fractions are new this year."}
```

| | |
|---|---|
| Runs | Two runs. This is the first. Both were sound; this one needed only one edit (who watches the Moon), and the second ran out of output tokens on its first try and cost $0.98 |
| This run | $0.16 on OpenRouter, 10 minutes, no repairs |
| Gate | `completeness_problems`: none, against `standards_data/va_standards.json` |
| Printed | 13 child's sheets. Before the hands-on cards moved onto pages (23 December 2026) each page was one Letter sheet in Chromium's print preview; not checked again since; the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 21 December 2026.

| Claim | Status | Source |
|---|---|---|
| The Sun is a star, a huge ball of very hot gas that makes its own light and heat; about a million Earths could fit inside it | Correct | NASA Science, "Sun Facts" (about 1.3 million Earths by volume) |
| The Sun, Earth and Moon all formed about 4.5 billion years ago | Correct | NASA Science: Sun about 4.6 billion years, Moon about 4.5 billion |
| The Moon is about one-fourth as wide as Earth, made of rock and dust, with craters, no air and no liquid water | Correct | NASA Science, "Moon Facts" (radius 1,740 km against 6,371 km; a thin exosphere) |
| There is ice in craters near the Moon's poles that never see sunlight | Correct | NASA "Moon Facts": "high concentrations of ice water in the permanently shadowed regions of the lunar poles" |
| The Moon orbits Earth about once a month; Earth orbits the Sun once a year | Correct | NASA Science |
| The Moon reflects sunlight; half is always lit; four major phases about a week apart; first quarter lit on the right, third on the left (seen from Virginia) | Correct | NASA Science, "Moon Phases" |
| The Moon's phases are watched from a window at the base on the Moon | **Was wrong, fixed** (edit 1) | Phases are seen from Earth; the watcher is now at Mission Control on Earth |
| A day on the Moon lasts about one Earth month: about two weeks of light, two of dark | Correct | NASA Science (a lunar day is about 29.5 Earth days) |
| In sunlight the ground gets hot enough to boil water; in the dark it is colder than anywhere on Earth | Correct | NASA: about 250 °F in daylight and about -208 °F at night, colder in shadowed polar craters |
| The Moon's gravity raises two tidal bulges; most shores get two highs and two lows a day | Correct | NOAA Ocean Service, "What causes tides?" and "the lunar day" |
| Spring tides (extra high) at new and full moon; smaller tides at the quarters | Correct | NOAA Ocean Service, "What is a spring tide?" and neap tides |
| The Moon has about one-sixth of Earth's gravity (guide) | Correct | NASA |
| Time, fraction and division answers | Correct | Checked by hand: 7:40 to 9:00 is 1 h 20 min; 9:55 a.m.; 35 min; 3:05 p.m.; 9:30 a.m.; 45 min; 9:20 p.m.; 12:15 p.m.; all twelve comparisons; 1/2, 2/3, 3/4 shaded; 1/2 = 2/4; 3 ÷ 4 = 3/4 |
