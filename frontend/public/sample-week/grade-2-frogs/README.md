# Sample week: Frogs (grade 2)

A front-page sample: the week the app writes for a second grader who loves frogs and ponds. It
covers animal life cycles (science), measuring length to the nearest inch and weight to the
nearest pound (math), questions about a text, and narrative writing (English). The narrator is
Kit, who sketches at Reed Pond. The week is not about trains, because the trains week is the example
inside the author prompt: a trains sample would show what the model copies rather than what it
writes.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (11 sheets) |
| `guide.html` | The teacher guide |
| `prep.html` | The prep sheet: what to gather, and ten quick checks |
| `EDITS.md` | Every change made after the model wrote the week |
| `thumbs/` | Pictures of one page from each day (the first page on Monday and Wednesday, the second on Tuesday, Thursday and Friday) and of the top of the teacher guide, for the front page's strip. Screenshots of `pages.html` and `guide.html` taken on 24 December 2026, 480 by 621 pixels. Take them again if the week changes |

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
../venv/bin/python -m authoring --student-json child.json --topic "Frogs: from egg to tadpole to frog" \
  --standards VA.SCIENCE.2.2.4.a,VA.MATH.2.2.8,VA.ENGLISH.2.2.ri.1.a,VA.ENGLISH.2.2.w.1.a --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Theo", "grade": 2, "reading_level": "grade 2", "interests": ["frogs", "ponds", "catching bugs", "drawing"], "parent_notes": "Reads short chapter books on his own. Likes hands-on things more than long writing."}
```

| | |
|---|---|
| Runs | One run with prompt `2026-12-24.2`. The version before it came from `z-ai/glm-5.3` and prompt `2026-12-23.6` |
| This run | $0.15 on OpenRouter, 2 minutes 19 seconds, no repairs |
| Gate | `completeness_problems`: none |
| Page check | Ran. 11 sheets, each on one Letter page (28% to 70% full). Warning: Thursday's "Mark the Tail and Legs" fills 28% of its sheet |
| Second-model fact audit | 17 claims, no findings |
| Printed | 11 child's sheets, each one Letter sheet in Chromium's print to PDF; the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 24 December 2026.

| Claim | Status | Source |
|---|---|---|
| Frog eggs sit in clear jelly and stick together in a clump; the dark dot inside grows into a frog | Correct | Green frogs lay jelly-coated eggs in a mass (Missouri Department of Conservation; Animal Diversity Web, *Lithobates clamitans*) |
| Many kinds of frogs lay eggs in water, and some lay them in other damp places | Correct | ADW, *Eleutherodactylus coqui*: lays eggs out of standing water |
| A frog hatches as a tadpole with a tail and no legs yet | Correct for the frogs in this week | ADW, *Lithobates clamitans*. A few kinds, such as the coqui, skip the free-swimming tadpole; the week describes the tadpoles Kit watches |
| Gills take in oxygen that is mixed into the water | Correct | Standard; the week never says gills take in air |
| The back legs show before the front legs; the body breaks down and reuses the tail bit by bit, so it never drops off | Correct | Standard developmental sequence; the tail is absorbed at metamorphosis |
| An adult frog has four legs and no tail, and eats flies | Correct | ADW: adults eat insects and other small animals |
| Timing varies with the kind of frog and the conditions; Kit's visits span more than one week | Correct | ADW: green frog tadpoles take about 3 months or a winter |
| Measuring from the ruler's 0 mark to the nearest inch, weighing to the nearest pound, halfway goes up | Correct | VA standard 2.8; standard rounding |
| Tail-and-legs grid and stage-order answers | Correct | Checked by hand: tail; tail, back, front; back, front; order 4, 1, 5, 2, 3 |
