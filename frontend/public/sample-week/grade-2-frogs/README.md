# Sample week: Frogs (grade 2)

A front-page sample: the week the app writes for a second grader who loves frogs and ponds. It
covers animal life cycles (science), measuring length to the nearest inch and weight to the
nearest pound (math), questions about a text, and narrative writing (English). The narrator is
Lily, a green frog. The week is not about trains, because the trains week is the example
inside the author prompt: a trains sample would show what the model copies rather than what it
writes.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (13 sheets; each hands-on card prints at the foot of a page) |
| `guide.html` | The teacher guide |
| `prep.html` | The prep sheet: what to gather, and ten quick checks |
| `EDITS.md` | Every change made after the model wrote the week |
| `thumbs/` | Pictures of one page from each day (the first page on Monday and Wednesday, the second on Tuesday, Thursday and Friday) and of the top of the teacher guide, for the front page's strip. Screenshots of `pages.html` and `guide.html` taken on 22 December 2026, 480 by 621 pixels. Take them again if the week changes |

## How it was made

Written on 22 December 2026 by the app's own author step (`python -m authoring`, prompt version
`2026-12-21.2`, hash `a8dedb86b06108ea`), with no model override. The run record names the model
as `z-ai/glm-5.3`, the app's live author model. Then it was reviewed against the checklist in
the front-page hand-off. Every change after generation is listed in [EDITS.md](EDITS.md); the
unedited week is the version of `week.json` committed just before the edits (`chore(samples): grade 2
frogs week as glm-5.3 wrote it (regenerated)`). The three pages
are printed from `week.json` by the live renderer with
`venv/bin/python scripts/render_sample_weeks.py`, and `tests/test_sample_weeks.py` fails if
they drift from a fresh render.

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
| Runs | Four runs in all. On 21 December two runs; the second, with a spring peeper named Puddle, was published but needed seven edits, so on 22 December the week was written twice more. This is the first of those two. The other ($0.18, two repairs) had the same gills and algae mistakes and "hundreds of eggs", and named its narrator Pip, the kindergarten sample's chickadee |
| This run | $0.16 on OpenRouter, 7 minutes, one repair |
| Gate | `completeness_problems`: none, against `standards_data/va_standards.json` |
| Printed | 13 child's sheets. Before the hands-on cards moved onto pages (23 December 2026) each page was one Letter sheet in Chromium's print preview; not checked again since; the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 22 December 2026.

| Claim | Status | Source |
|---|---|---|
| Lily is a green frog living in a pond with ducks, fish and tall grass | Correct | Green frogs live in ponds, lakes and streams with plants at the edge (Animal Diversity Web, *Lithobates clamitans*) |
| Each egg is tiny and dark, sits in a blob of jelly, and the jelly holds the eggs together in a raft that floats near the top of the water | Correct | Green frogs "lay eggs in a wide, floating mass on the water surface" (Missouri Department of Conservation, North American Green Frog); "a surface mass" (Herps of NC, Green Frog) |
| Lily was one of thousands of eggs in the raft | **Was wrong, fixed** (edit 4) | A clutch is 1,000 to 7,000 eggs (ADW); a female can lay 4,000 or more (Missouri Department of Conservation). The week said "hundreds" |
| Eggs get eaten by fish and birds, so frogs lay many | Correct | Standard; egg predation is heavy |
| Life cycle: egg, tadpole, froglet, grown frog | Correct | Standard frog metamorphosis |
| The eggs hatch after a few days | **Was wrong, fixed** (edit 3) | Green frog eggs hatch 3 to 6 days after laying (ADW). The week said "a few weeks" |
| A new tadpole is about as long as a grain of rice, with a long tail and no legs | Correct | Newly hatched ranid tadpoles are a few millimetres long |
| Gills take in oxygen mixed into the water, so a tadpole can stay under the water | **Was wrong, fixed** (edit 1) | Gills take in dissolved oxygen, not air, and ranid tadpoles also gulp air. The week said gills "take air out of the water" and a tadpole "never comes up for air" |
| A tadpole swims by wiggling its tail and eats algae | Correct | Green frog tadpoles eat mainly diatoms and other algae (ADW) |
| Algae are tiny green living things, a bit like plants | **Was loose, fixed** (edit 2) | Algae are plant-like but not plants (Encyclopaedia Britannica, "algae"). The week said "tiny green plants" |
| Lily was a tadpole for many weeks | Correct | Green frog tadpoles usually take about 3 months, and many spend the winter as tadpoles (ADW) |
| Back legs grow first, then front legs; the tail shrinks as the body absorbs it; lungs grow; a froglet has a little tail left | Correct | Standard developmental sequence |
| Lungs let Lily breathe at the top of the pond; a grown frog trapped under water could drown | Correct | Adult frogs breathe with lungs (and through the skin); frogs trapped in water with no way out can drown |
| The eyes move up, the mouth grows wide, the tongue is long and sticky and shoots out to catch a fly | Correct | At metamorphosis the eyes grow and bulge and the mouth widens; adult frogs catch prey with a sticky tongue |
| Grown frogs eat bugs and other small animals, not algae | Correct | Adults eat insects, snails, small fish and other animals (ADW) |
| Duck, lily pad, egg, frog are alive; rock, pond water, stick are not | Correct for grade 2 | The guide explains why an egg counts as alive and pond water does not |
| A caterpillar grows into a butterfly; a puppy grows into a dog | Correct | Standard |
| Measure from the 0 mark | **Guide was loose, fixed** (edit 5) | The guide said to line up "the ruler's very end"; on many rulers 0 is in from the end |
| Measuring and weighing answers | Correct | Checked by hand: the strips are cut to 3 and 6 inches, the bag is the size on its label, the child's own weight and jumps vary |
