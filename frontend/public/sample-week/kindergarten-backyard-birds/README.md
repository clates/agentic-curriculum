# Sample week: Backyard Birds (kindergarten)

A front-page sample: the week the app writes for a pre-reader who loves birds. A grown-up reads
everything aloud. The week covers what living things need (science), counting to 20 and picture
graphs (math), and first sounds (reading). The narrator is Pip, a chickadee.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (14 sheets; each hands-on card prints at the foot of a page) |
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
../venv/bin/python -m authoring --student-json child.json --topic "Backyard Birds" \
  --standards VA.SCIENCE.K.k.7.a,VA.MATH.K.k.1,VA.MATH.K.k.11,VA.ENGLISH.K.k.ffr.3.b --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Rosie", "grade": 0, "reading_level": "Pre-reader: knows most letter names and a few letter sounds; a grown-up reads everything aloud", "interests": ["birds", "drawing", "playing outside"], "parent_notes": "Loves counting things and watching the bird feeder from the kitchen window. Short attention span for sitting still."}
```

| | |
|---|---|
| Runs | One run with prompt `2026-12-23.6`. Earlier versions of this sample came from prompt `2026-12-21.2` |
| This run | $0.23 on OpenRouter ($0.19 writing, $0.03 review), 18 minutes, 3 repairs: one empty note block, and twice Friday's letter page running past one Letter sheet, both caught by the page check |
| Gate | `completeness_problems`: none |
| Page check | Ran. 14 sheets, each on one Letter page (27% to 80% full). Warning: Wednesday's "The Hiding Numbers" fills 27% of its sheet |
| Review | Ran, no errors. Five page-review notes, all "worth a look": no cut lines on the word tiles, no glue spaces, no answer lines on Tuesday's discussion question (by design), a "sunflower" tile it then judged readable, and the letter's single closing (edit 2). No fact findings |
| Printed | 14 child's sheets, each one Letter sheet in Chromium's print preview; the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 23 December 2026.

| Claim | Status | Source |
|---|---|---|
| Living things need food, water, shelter, air and space | Correct | VA standard K.7.a wording |
| A black-capped chickadee has a black cap, a black bib and white cheeks | Correct | All About Birds (Cornell Lab), Black-capped Chickadee |
| Chickadees eat seeds, berries, insects and spiders, and stay all winter | Correct | All About Birds: insects, spiders, seeds and berries; a year-round resident |
| A chickadee holds a seed with its feet and hammers it open with its bill, often after flying off to a branch | Correct | All About Birds: chickadees take one seed to a perch and hammer it open |
| Grown-up birds don't sleep in nests; nests are for eggs and babies; Pip puffs up her feathers at night | Correct | All About Birds: chickadees roost in dense vegetation or cavities and fluff their feathers against the cold; nests are built for breeding |
| Sparrows, cardinals, chickadees and doves come to a backyard feeder | Correct | Audubon guide entries (seed eaters; mourning doves feed on the ground under feeders) |
| Bread fills birds up but isn't good food for them; a shallow dish suits small birds; refill a frozen dish | Correct | Common backyard-bird guidance (Audubon, RSPB) |
| Most backyard birds have a weak sense of smell and keep caring for a chick a person touched (guide) | Correct | All About Birds and Audubon on the "touched baby bird" myth |
| First sounds: bird /b/, sunflower /s/, water /w/, nest /n/, tree /t/, feathers /f/ | Correct | VA standard K.ffr.3.b; standard letter-sound correspondences |
| Counting, ten-frame and graph answers | Correct | Checked by hand: 5, 7, 9, 8 seeds; hidden numbers 2, 3, 7, 8, 11, 14, 16, 19; graph 6 sparrows, 4 cardinals, most sparrows, fewest doves, 6 + 4 + 3 + 2 = 15 |
