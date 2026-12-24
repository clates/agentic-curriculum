# Sample week: Frogs (grade 2)

A front-page sample: the week the app writes for a second grader who loves frogs and ponds. It
covers animal life cycles (science), measuring length to the nearest inch and weight to the
nearest pound (math), questions about a text, and narrative writing (English). The narrator is
Nell, who sketches what she sees at Ripple Pond with her Aunt Jo. The week is not about trains, because the trains week is the example
inside the author prompt: a trains sample would show what the model copies rather than what it
writes.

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
../venv/bin/python -m authoring --student-json child.json --topic "Frogs: from egg to tadpole to frog" \
  --standards VA.SCIENCE.2.2.4.a,VA.MATH.2.2.8,VA.ENGLISH.2.2.ri.1.a,VA.ENGLISH.2.2.w.1.a --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Theo", "grade": 2, "reading_level": "grade 2", "interests": ["frogs", "ponds", "catching bugs", "drawing"], "parent_notes": "Reads short chapter books on his own. Likes hands-on things more than long writing."}
```

| | |
|---|---|
| Runs | Two. The first, with prompt `2026-12-24.9`, had no page to work on with pictures from Monday to Thursday, so the prompt was changed to plan the picture pages first |
| This run | $0.34 on OpenRouter, 4 minutes 8 seconds, one repair (Thursday's sort ran past its sheet) |
| Picture pages | Monday: name the five stages of the frog's life cycle. Tuesday: match nine pond finds to their clues. Wednesday: name and compare four stages. Thursday: cut out and sort insects. Friday: put the life cycle in order. Each reading has a drawing to color |
| Gate | `completeness_problems`: none. No warnings |
| Page check | Ran. 12 sheets, each on one Letter page (90% full on average, from 74% to 95%) |
| Fact audit | Google Gemini 4 Hydrogen, as in the app: 24 claims checked, passed, no findings |
| Printed | The teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Read by Claude Opus 5.6 on 24 December 2026, after the fact audit. The last column says what each
claim rests on or where to confirm it. Outside pages it names were not opened again on the day.

| Claim | Status | Rests on |
|---|---|---|
| Frog eggs sit in a clump of clear jelly, each with a dark spot; many frogs lay eggs in water, not all (guide) | Correct | Animal Diversity Web (ADW); standard |
| A tadpole hatches from the egg and swims with its tail; tadpoles can have tail fins, so fins alone don't mean a fish (guide) | Correct | Standard |
| Back legs show first, then front legs; the body breaks down and reuses the tail | Correct | Standard developmental sequence; the tail is absorbed at metamorphosis |
| An adult female lays the eggs that start the next cycle; how long the change takes varies with the kind of frog and the water (guide) | Correct | ADW |
| A frog catches a fly with its tongue and swallows it | Correct | Standard |
| Insects have six legs as adults: grasshopper, fly, ant, beetle. Snail, worm, spider and leaf are not insects | Correct | Standard |
| Measuring from the ruler's 0 mark to the nearest inch, weighing to the nearest pound, halfway goes up | Correct | VA standard 2.8; standard rounding |
| Stage, match, sort and order answers | Correct | Checked by hand against the printed pages; order 4, 1, 5, 3, 2 |
