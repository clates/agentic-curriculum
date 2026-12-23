# Sample week: Backyard Birds (kindergarten)

A front-page sample: the week the app writes for a pre-reader who loves birds. A grown-up reads
everything aloud. The week covers what living things need (science), counting to 20 and picture
graphs (math), and first sounds (reading). The narrator is Pip, a chickadee.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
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
../venv/bin/python -m authoring --student-json child.json --topic "Backyard Birds" \
  --standards VA.SCIENCE.K.k.7.a,VA.MATH.K.k.1,VA.MATH.K.k.11,VA.ENGLISH.K.k.ffr.3.b --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Rosie", "grade": 0, "reading_level": "Pre-reader: knows most letter names and a few letter sounds; a grown-up reads everything aloud", "interests": ["birds", "drawing", "playing outside"], "parent_notes": "Loves counting things and watching the bird feeder from the kitchen window. Short attention span for sitting still."}
```

| | |
|---|---|
| Runs | Two runs. This is the second. The first ($0.15) gave the narrator a muddled home (sleeping "in the leaves" but nesting in a hole his parents found) and asked children to put out yarn for nesting, which can tangle birds |
| This run | $0.14 on OpenRouter, 18 minutes, no repairs |
| Gate | `completeness_problems`: none, against `standards_data/va_standards.json` |
| Printed | 13 child's sheets. Before the hands-on cards moved onto pages (23 December 2026) each page was one Letter sheet in Chromium's print preview (after edit 1); not checked again since; the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 21 December 2026.

| Claim | Status | Source |
|---|---|---|
| Living things need food, water, shelter, air and space | Correct | VA standard K.7.a wording |
| A chickadee is a small bird with a black cap; its call is "chick-a-dee-dee-dee" | Correct | Audubon Guide to North American Birds, Black-capped Chickadee |
| Chickadees eat seeds and bugs, and drink from puddles | Correct | Audubon guide; All About Birds (Cornell Lab), Black-capped Chickadee |
| A chickadee holds a seed with its foot | Correct | All About Birds: chickadees hold seeds with their feet and hammer them open |
| Pip sleeps in a bush or a tree; nests are mostly for eggs and babies (guide) | Correct | All About Birds: chickadees roost in cavities or dense vegetation; nests are built for breeding |
| Cardinals, blue jays, sparrows and chickadees visit seed feeders; sparrows often come several at a time | Correct | Audubon guide entries for each species (seed eaters; house sparrows feed in flocks) |
| A shallow water dish (an inch or two) is safer for small birds; a heated birdbath or fresh water helps in a freeze | Correct | Common bird-bath guidance (Audubon, winter bird care) |
| "Chickadee" starts with /ch/ (c and h); "cardinal" starts with /k/ (the letter c); robin /r/, sparrow /s/, blue jay /b/ | Correct | VA standard K.ffr.3.b; standard letter-sound correspondences |
| Counting, ten-frame and graph answers | Correct | Checked by hand: 5 seeds; 11 after ten; 20; 3 + 2 = 5 scoops; 5, 6, 10; 1 + 2 = 3 birds; graph 6 sparrows, most sparrows, fewest blue jays, 4 + 3 = 7 |
