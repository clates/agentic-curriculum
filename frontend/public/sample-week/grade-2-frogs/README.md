# Sample week: Frogs (grade 2)

A front-page sample: the week the app writes for a second grader who loves frogs and ponds. It
covers animal life cycles (science), measuring length to the nearest inch and weight to the
nearest pound (math), questions about a text, and narrative writing (English). The narrator is
Puddle, a spring peeper. The week is not about trains, because the trains week is the example
inside the author prompt: a trains sample would show what the model copies rather than what it
writes.

| File | What it is |
|---|---|
| `week.json` | The week as data, as the author model wrote it, with the edits in `EDITS.md` |
| `pages.html` | The child's pages (15 sheets) |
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
../venv/bin/python -m authoring --student-json child.json --topic "Frogs: from egg to tadpole to frog" \
  --standards VA.SCIENCE.2.2.4.a,VA.MATH.2.2.8,VA.ENGLISH.2.2.ri.1.a,VA.ENGLISH.2.2.w.1.a --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Theo", "grade": 2, "reading_level": "grade 2", "interests": ["frogs", "ponds", "catching bugs", "drawing"], "parent_notes": "Reads short chapter books on his own. Likes hands-on things more than long writing."}
```

| | |
|---|---|
| Runs | Two runs. This is the second. The first ($0.30) made its narrator a spring peeper but described peeper eggs as a floating clump (peepers lay eggs one at a time on plants), and that mistake ran through several pages |
| This run | $0.16 on OpenRouter, 13 minutes, one repair |
| Gate | `completeness_problems`: none, against `standards_data/va_standards.json` |
| Printed | 15 child's pages, each one Letter sheet in Chromium's print preview; the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 21 December 2026.

| Claim | Status | Source |
|---|---|---|
| A spring peeper is a very small frog, about one inch long | Correct | Animal Diversity Web, *Pseudacris crucifer* (19 to 35 mm); Missouri Department of Conservation, Spring Peeper |
| The mother lays her eggs in shallow, still water; each egg sits in its own blob of jelly, held on a plant | Correct after edit 2 | ADW and Fairfax County field guide: peeper eggs are laid singly, attached to plants, sticks or leaves in shallow water. The week first said the eggs "float" |
| The jelly keeps each egg wet | Correct | Standard; frog eggs have no shell |
| The eggs hatch after about two weeks | Correct for cool water | Sources give 3 to 4 days in warm water and 10 to 14 days in cold water (ADW, Missouri Department of Conservation) |
| A tadpole has a tail and no legs, swims by pushing water with its tail, and eats algae | Correct | ADW, spring peeper and green frog accounts |
| Algae are tiny green plants | **Was loose, fixed** (edit 6) | Algae are plant-like living things but not plants (Encyclopaedia Britannica, "algae"); now "tiny green living things, a bit like plants" |
| A peeled grape floats in water like a frog egg (Monday warm-up) | **Was wrong, fixed** (edit 5) | A grape usually sinks in plain water, and peeper eggs don't float; the warm-up now sticks a model egg to a leaf |
| Gills take in air from the water; a tadpole never has to come up for a breath | **Was wrong, fixed** (edit 1) | Gills take in dissolved oxygen, not air, and many tadpoles do gulp air at the surface. Now "Gills take in oxygen, a gas that is mixed into the water" |
| Back legs first, then front legs; the tail shrinks as the body uses it up; lungs grow; a froglet has a bit of tail left | Correct | ADW, green frog metamorphosis; standard developmental sequence |
| A frog's eyes sit on top of its head; its sticky tongue is attached at the front of the mouth; frogs wait for prey | Correct | Standard frog anatomy and behaviour (ADW) |
| Typical adult lengths: peeper 1 in, wood frog 2 in, green frog 3 in, leopard frog 3 in, bullfrog 6 in | Correct as "about" | ADW species accounts (peeper 0.75 to 1.4 in; wood frog 1.4 to 2.75 in; green frog 2 to 4 in; northern leopard frog 2 to 4.5 in; bullfrog 3.5 to 6 in, up to 8) |
| A big bullfrog weighs about one pound; a peeper weighs far less | Correct | Bullfrogs reach about 0.5 kg (1.1 lb); peepers weigh 3 to 5 g (ADW) |
| A duck, snapping turtle, muskrat and beaver weigh more than a pound; a dragonfly, pond snail, peeper and minnow less | Correct | Typical adult weights (mallard about 2.5 lb, muskrat 1.5 to 4 lb) |
| Measure from the 0 mark | **Guide was wrong, fixed** (edit 4) | The guide said to line up the 1-inch mark |
| Graph and measuring answers | Correct | Checked by hand: bullfrog longest, peeper shortest, green frog 3, 6 - 1 = 5, green and leopard frogs equal |
