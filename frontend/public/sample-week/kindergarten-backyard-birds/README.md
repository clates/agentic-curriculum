# Sample week: Backyard Birds (kindergarten)

A front-page sample: the week the app writes for a pre-reader who loves birds. A grown-up reads
everything aloud. The week covers what living things need (science), counting to 20 and picture
graphs (math), and first sounds (reading). The narrator is Kit, who watches birds from the
kitchen window.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (11 sheets; Thursday's hands-on card prints at the foot of a page) |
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
../venv/bin/python -m authoring --student-json child.json --topic "Backyard Birds" \
  --standards VA.SCIENCE.K.k.7.a,VA.MATH.K.k.1,VA.MATH.K.k.11,VA.ENGLISH.K.k.ffr.3.b --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Rosie", "grade": 0, "reading_level": "Pre-reader: knows most letter names and a few letter sounds; a grown-up reads everything aloud", "interests": ["birds", "drawing", "playing outside"], "parent_notes": "Loves counting things and watching the bird feeder from the kitchen window. Short attention span for sitting still."}
```

| | |
|---|---|
| Runs | One run with prompt `2026-12-24.3`. The version before it, from the same model and prompt `2026-12-24.2`, left too much of its sheets empty |
| Prompt | Written with `2026-12-24.3`, not the app's current `2026-12-24.5`. Three rules have been reworded since: when to say "go with a grown-up" (rule 23), how full a reading page may be and the longest reading in grades 6 to 8, now 270 words (rule 21), and one large drawing box to a page (rule 24) |
| This run | $0.18 on OpenRouter, 2 minutes 51 seconds, no repairs |
| Gate | `completeness_problems`: none |
| Page check | Ran. 11 sheets, each on one Letter page (57% to 97% full, 72% on average). No warnings |
| Fact audits | Claude Opus 5.6: 24 claims, no findings. Gemini 4 Hydrogen: 18 claims, no findings |
| Printed | 11 child's sheets, each one Letter sheet in Chromium's print to PDF; the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 24 December 2026.

| Claim | Status | Source |
|---|---|---|
| Birds need food, water, shelter, air and space | Correct | VA standard K.7.a wording |
| Birds crack seeds, sip from a shallow dish, and use thick shrubs to hide or get out of the wind | Correct | All About Birds (Cornell Lab) on feeder birds and cover |
| Most birds use nests mainly for eggs and chicks (guide) | Correct | All About Birds: nests are built for breeding |
| A count of landings is not a count of different birds, and no landings doesn't mean no birds nearby | Correct | Follows from how the week counts |
| First sounds: beak, bag, bell, bush, bath, bird /b/; seed, sock, sack, sip, sun, sit /s/ | Correct | VA standard K.ffr.3.b; standard letter-sound correspondences |
| Counting, table and graph answers | Correct | Checked by hand: 2, 3 and 3 dots; watches 4, 2, 0, 5, 3 in the notes, the table, the graph and the key; 5 − 3 = 2 more |
