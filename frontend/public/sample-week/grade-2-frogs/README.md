# Sample week: Frogs (grade 2)

A front-page sample: the week the app writes for a second grader who loves frogs and ponds. It
covers animal life cycles (science), measuring length to the nearest inch and weight to the
nearest pound (math), questions about a text, and narrative writing (English). The narrator is
Pip, a green frog. The week is not about trains, because the trains week is the example
inside the author prompt: a trains sample would show what the model copies rather than what it
writes.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (12 sheets; each hands-on card prints at the foot of a page) |
| `guide.html` | The teacher guide |
| `prep.html` | The prep sheet: what to gather, and ten quick checks |
| `EDITS.md` | Every change made after the model wrote the week |
| `thumbs/` | Pictures of one page from each day (the first page on Monday and Wednesday, the second on Tuesday, Thursday and Friday) and of the top of the teacher guide, for the front page's strip. Screenshots of `pages.html` and `guide.html` taken on 23 December 2026, 480 by 621 pixels. Take them again if the week changes |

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
../venv/bin/python -m authoring --student-json child.json --topic "Frogs: from egg to tadpole to frog" \
  --standards VA.SCIENCE.2.2.4.a,VA.MATH.2.2.8,VA.ENGLISH.2.2.ri.1.a,VA.ENGLISH.2.2.w.1.a --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Theo", "grade": 2, "reading_level": "grade 2", "interests": ["frogs", "ponds", "catching bugs", "drawing"], "parent_notes": "Reads short chapter books on his own. Likes hands-on things more than long writing."}
```

| | |
|---|---|
| Runs | One run with prompt `2026-12-23.6`. The four earlier runs (21 and 22 December, prompt `2026-12-21.2`) made the same gills, algae and "hundreds of eggs" mistakes; one of them also named its narrator Pip |
| This run | $0.58 on OpenRouter ($0.55 writing, $0.04 review), 14 minutes, 3 repairs: schema slips (an empty card, made-up kind names, malformed vocabulary and answers), none from the page check |
| Gate | `completeness_problems`: none |
| Page check | Ran. 12 sheets, each on one Letter page (31% to 93% full after the edits). Warning: Friday's "Match Each Stage to What It Can Do" fills 31% of its sheet |
| Review | Ran, no errors, no fact findings. Three page-review notes: Tuesday's discussion question has no answer lines (by design: it is talked through); "the tail falls off" on Tuesday's "Tadpole or Not?" comes before Wednesday's reading explains it; Wednesday's can of food is not in that day's materials (it is in the week's list) |
| Printed | 12 child's sheets, each one Letter sheet in Chromium's print preview; the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 23 December 2026.

| Claim | Status | Source |
|---|---|---|
| Pip is a green frog living in a pond with cattails and lily pads | Correct | Green frogs live in ponds, lakes and streams with plants at the edge (Animal Diversity Web, *Lithobates clamitans*) |
| Each egg is a tiny dark dot in jelly, and the eggs stick together in a raft that floats near the plants | Correct | Green frogs lay eggs in a floating surface mass among vegetation (Missouri Department of Conservation, North American Green Frog) |
| A mother frog lays thousands of eggs | **Was wrong, fixed** (edit 3) | A clutch is 1,000 to 7,000 eggs (ADW). The week said "hundreds and hundreds" |
| The eggs hatch in about a week | Correct | Green frog eggs hatch 3 to 6 days after laying (ADW) |
| A grown frog's story began "a few springs ago" | **Was wrong, fixed** (edit 4) | Tadpoles often overwinter, and green frogs mature a year or more after they change (ADW). The week said "last spring" |
| A new tadpole has a round head, a long tail, gills and no lungs yet; gills take in oxygen mixed into the water | **Was wrong, fixed** (edit 1) | Gills take in dissolved oxygen, not air, and ranid tadpoles gulp air once their lungs grow. The week said gills take in "air" and Pip "never popped up for air" |
| A tadpole eats algae | **Was loose, fixed** (edit 2) | Green frog tadpoles eat mainly algae (ADW); algae are plant-like but not plants (Encyclopaedia Britannica, "algae"). The week said "soft green plants" |
| Back legs grow first, then front legs; the tail is taken back into the body and used as food, not dropped; the change takes weeks | Correct | Standard developmental sequence; the tail is resorbed at metamorphosis |
| Lungs grow and the gills close; a froglet has four legs and a short tail stub | Correct | Standard metamorphosis |
| A heron eats frogs and tadpoles | Correct | Great blue herons eat frogs, fish and other small animals (All About Birds) |
| A grown green frog is about 3 inches long; a bullfrog about 6 inches, twice as long | Correct | Green frogs 2.2 to 4 in; bullfrogs 3.5 to 8 in (ADW) |
| Grown frogs catch flies, beetles and grasshoppers with a sticky tongue, and keep their skin wet | Correct | Adults eat insects and other small animals (ADW); frog skin must stay moist |
| A fish can't live on the lily pad because it breathes with gills | Correct | Standard |
| Measure from the 0 mark | **Guide was loose, fixed** (edit 5) | On many rulers 0 is in from the end |
| Measuring and weighing answers | Correct | Checked by hand: the 3 and 6 inch lines differ by 3 inches; a one-pound can weighs about 1 pound; the child's own lengths vary |
