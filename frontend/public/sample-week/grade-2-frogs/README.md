# Sample week: Frogs (grade 2)

A front-page sample: the week the app writes for a second grader who loves frogs and ponds. It
covers animal life cycles (science), measuring length to the nearest inch and weight to the
nearest pound (math), questions about a text, and narrative writing (English). The narrator is
Mara, who sketches wood frogs at Fern Pool with her aunt. The week is not about trains, because the trains week is the example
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
../venv/bin/python -m authoring --student-json child.json --topic "Frogs: from egg to tadpole to frog" \
  --standards VA.SCIENCE.2.2.4.a,VA.MATH.2.2.8,VA.ENGLISH.2.2.ri.1.a,VA.ENGLISH.2.2.w.1.a --no-save --out-dir <dir>
```

The child is made up. `child.json` held only the allowlisted fields:

```json
{"first_name": "Theo", "grade": 2, "reading_level": "grade 2", "interests": ["frogs", "ponds", "catching bugs", "drawing"], "parent_notes": "Reads short chapter books on his own. Likes hands-on things more than long writing."}
```

| | |
|---|---|
| Runs | One run with prompt `2026-12-24.3`. The version before it, from the same model and prompt `2026-12-24.2`, left too much of its sheets empty |
| Prompt | Written with `2026-12-24.3`, not the app's current `2026-12-24.5`. Three rules have been reworded since: when to say "go with a grown-up" (rule 23), how full a reading page may be and the longest reading in grades 6 to 8, now 270 words (rule 21), and one large drawing box to a page (rule 24) |
| This run | $0.20 on OpenRouter, 3 minutes 11 seconds, no repairs |
| Gate | `completeness_problems`: none |
| Page check | Ran. 11 sheets, each on one Letter page (78% full on average, none under 40%). No warnings |
| Fact audits | Claude Opus 5.6: 26 claims, one low-confidence finding, fixed (edit 1). Gemini 4 Hydrogen: 21 claims, no findings |
| Printed | 11 child's sheets, each one Letter sheet in Chromium's print to PDF; the teacher guide and prep sheet run over several pages |
| Phone | No sideways scroll at 360px on any of the three pages |

## Fact check

Checked on 24 December 2026.

| Claim | Status | Source |
|---|---|---|
| Wood frog eggs sit in clear jelly in a clump under the water in spring, each with a dark dot that grows into a frog | Correct | Animal Diversity Web (ADW), *Lithobates sylvaticus*: breeds in seasonal pools in early spring |
| A frog hatches as a tadpole that swims with its tail; gills take in oxygen from the water | Correct | Standard; the week never says gills take in air |
| A new tadpole "darts away" from the clump | **Was misleading, fixed** (edit 1) | New tadpoles usually rest by the eggs at first |
| Back legs show first, then front legs; the body breaks down and reuses the tail, which never drops off | Correct | Standard developmental sequence; the tail is absorbed at metamorphosis |
| Wood frogs make quacking sounds; adults come to pools to breed and the females lay eggs | Correct | ADW; Wikipedia, "Wood frog" |
| A frog that has just changed is not ready to breed; it needs time to grow up | Correct | ADW: males breed 1 to 2 years after the change, females 2 to 3 |
| Eggs and tadpoles can be in one pool on the same day | Correct | ADW: hatching takes 10 days to a month, depending on the water |
| Measuring from the ruler's 0 mark to the nearest inch, weighing to the nearest pound, halfway goes up | Correct | VA standard 2.8; standard rounding |
| Sort and stage-order answers | Correct | Checked by hand: four clues in each group; order 6, 2, 8, 4, 1, 7, 3, 5 |
