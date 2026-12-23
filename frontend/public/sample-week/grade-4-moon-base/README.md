# Sample week: Moon Base (grade 4)

A front-page sample: the week the app writes for a fourth grader who loves space and reads on
her own. It covers the Moon's phases and the tides, and the sizes and makeup of the Sun, Earth
and Moon (science). It also covers comparing fractions, fractions as division, and elapsed time
(math). The narrator is Commander Nova. It has no reading or writing skill, because the
standards data has no Virginia grade 4 English standards yet.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (15 sheets; each hands-on card prints at the foot of a page) |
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
../venv/bin/python -m authoring --student-json child.json --topic "Moon Base" \
  --standards VA.SCIENCE.4.4.6.c,VA.SCIENCE.4.4.6.d,VA.MATH.4.4.2,VA.MATH.4.4.9 --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Ava", "grade": 4, "reading_level": "grade 4", "interests": ["space", "astronauts", "building with blocks"], "parent_notes": "Reads on her own and likes to know how things work. Fractions are new this year."}
```

| | |
|---|---|
| Runs | One run with prompt `2026-12-23.6`. Earlier versions of this sample came from prompt `2026-12-21.2` |
| This run | $0.23 on OpenRouter ($0.19 writing, $0.04 review), 17 minutes, 2 repairs: a table figure the renderer doesn't have, and Wednesday's reading over the 360-word limit |
| Gate | `completeness_problems`: none |
| Page check | Ran. 15 sheets, each on one Letter page (29% to 98% full). Warnings: Monday's "Tick What Is True" (30%), Tuesday's "How Much of the Moon Is Lit?" (29%) and Thursday's "Compare the Supply Loads" (34%) are mostly empty |
| Review | Ran, no errors, no fact findings. One page-review note, "blocks the child": the fraction circles have no line to write each fraction on. That is how the renderer draws fraction circles; the child writes under each caption |
| Printed | 15 child's sheets, each one Letter sheet in Chromium's print preview; the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 23 December 2026.

| Claim | Status | Source |
|---|---|---|
| The Sun is a star, a ball of hot gas that makes its own light; more than 100 Earths fit across it | Correct | NASA Sun facts: the Sun is about 109 Earths wide |
| Earth is a rocky planet with air and liquid water | Correct | NASA Earth facts |
| The Moon is rock with a dusty, cratered surface, about one fourth as wide as Earth, and makes no light of its own | Correct | NASA Moon facts: 2,159 miles across, 27% of Earth's width; moonlight is reflected sunlight |
| The Moon is about 239,000 miles away; a rocket crosses in about three days | Correct | NASA: average distance 238,855 miles; Apollo crews took about three days |
| The Sun, Earth and Moon are each about four and a half billion years old | Correct | NASA: Sun about 4.6 billion years, Earth 4.54, Moon about 4.5 |
| Phases: the Sun always lights half the Moon; we see more or less of that half; new, first quarter, full, third quarter; Earth's shadow makes eclipses, not phases | Correct | NASA Moon phases |
| The phases repeat about every 29 and a half days | **Was wrong, fixed** (edit 1) | The synodic month is 29.5 days; one orbit (sidereal month) is 27.3 days (NASA). The week called 29.5 days "one full trip" around Earth |
| The Moon's pull on Earth is weak, and makes two tidal bulges, one on each side of Earth | Correct for grade 4 | NOAA Tides and Currents tutorial |
| The Moon's pull is "one sixth as strong as Earth's" | **Was wrong, fixed** (edit 2) | One sixth is the Moon's surface gravity compared with Earth's (NASA), not its pull on Earth's oceans |
| Most shores get two high and two low tides a day; spring tides come at new and full moon, about twice a month in every season; neap tides at the quarters | Correct | NOAA: semidiurnal tides; spring and neap tides |
| No air, black sky by day, ice in permanently shadowed polar craters | Correct | NASA Lunar Reconnaissance Orbiter findings on polar ice |
| About two weeks of daylight and two weeks of night; hotter than boiling water by day, colder than any Earth winter at night | Correct | NASA: lunar day about 29.5 Earth days; surface about 250°F by day and -208°F at night |
| Fractions, comparisons and elapsed-time answers | Correct | Checked by hand: 0/4, 2/4, 4/4, 2/4, 1/2; the ten comparisons; 2/4 = 4/8; 7:20, 6 h 5 min, 3:35, 1 h 45 min, 12:10, 6:55; 10:15, 1:00, 5:00, 45 min, 3, 6, 12 |
