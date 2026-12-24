# How a written week is checked

A week the author model writes goes through four checks before it is saved. The first three can
send it, or only the days with problems, back to the model with feedback; the fourth only flags.

| Check | Where | What it catches | What happens |
|---|---|---|---|
| Plan shape | `src/authoring/plan.py` | Unknown or hidden kinds, fewer than 2 or more than 3 printed pages a day, missing `story_facts`, `watch_facts`, `responds_by` or `fills` | The plan goes back for a rewrite |
| Gate | `src/authoring/gate.py` | Missing answers, wrong arithmetic and clock answers, matching rows that show their own answer, a page with no title or instructions, a drawing page whose labels have no clue, pages too big by count (reading words and answer lines, ten-frame problems), standards, prep checks, guide callouts, placeholder text | The days with problems go back for a rewrite, or the whole week (see below) |
| Page check | `src/authoring/page_check.py` | A sheet that runs past one Letter page or printed with no day bar or name line (measured in headless Chromium); sheets under 35% full are warnings | The days with overflow or missing heads go back for a rewrite, or the whole week (see below); how full each sheet is goes on the run record |
| Review | `src/authoring/review.py` | False or misleading facts, numbers that differ between pages, story events that can't happen, answer keys that don't answer their question, readings that give their answers away; and, from pictures of the sheets, labels that point at nothing, pictures that contradict the words, nowhere to write | Flags on the run record's warnings, which the admin review screen lists; the week is saved as written |

## Switches

| Setting | Values | Default |
|---|---|---|
| `AUTHOR_PAGE_CHECK` | `auto` (runs when Playwright and Chromium are installed, records `unavailable` otherwise), `off` | `auto` |
| `AUTHOR_REVIEW` | `flag` (facts and page pictures), `facts` (text only), `off` | `flag` |
| `AUTHOR_REPAIR_SCOPE` | `day` (repair only the days with problems when it can), `week` (always repair the whole week) | `day` |
| `LLM_MODEL_REVIEW` | any OpenRouter model id that reads images | `anthropic/claude-haiku-5.5` (`src/llm/models.json`) |

The page check and the page pictures need Playwright with Chromium on the machine that writes
weeks: `pip install playwright && playwright install --with-deps chromium`. Neither is in the
production image yet. The run record says whether each check ran (`page_check`, `review`,
`review_errors`).

Tests run with the page check and review off, and with `AUTHOR_REPAIR_SCOPE=week`, unless a test
turns one on (`tests/conftest.py`).

## Why a rejected week is repaired one day at a time

The week is written in one call: five days, the teacher guide and the prep checks, about 46,000
characters of JSON. A whole-week repair sends the brief and that entire week back and asks for
the entire week again. When the only problem is a Friday sheet that runs long, the model still
rewrites Monday to Thursday, and its hidden reasoning with them. The author model's output costs
about twenty times its input, so that rewrite is most of a repair's cost and time.

So each problem the gate and the page check find says where it is: on one day, or on the week
as a whole. When every problem is on a day, each of those days is sent back alone. A day here is
its `days` entry, its `teacher_guide` day and the prep checks on it, because a fix to a page
often needs its answer key, its guide notes and its check to change with it. The repair call
starts with the original brief unchanged, so a provider can serve that part from its cache, then
adds the plan for that day, the story and watch facts, a one-line outline of each other day, the
day as written and its problems. The model returns only that day, which is checked on its own
and swapped in. Then the whole week is checked again, because a fix to one day can break the
week: dropping a day's prep checks can leave the week with too few.

Some problems belong to no one day: too few prep checks in all, days or guide days out of order,
placeholder text in the week's title. Those, a draft that is not valid JSON or does not match the
schema, a day that has already had two repairs, and more failing days than repairs left all go
to the whole-week repair, as before. Every call counts toward the step's repair limit and the
run's spending cap.

The run record lists every call of the week step under `attempts`, with its scope (`draft`,
`repair-day-4` for `days[4]`, or `repair-week`), tokens, cost and seconds. `AUTHOR_REPAIR_SCOPE=week`
turns the day repair off without a deploy.

## Trying a lower author temperature

The author model runs at its maker's recommended temperature (1.0 for `z-ai/glm-5.3`). For long
structured output a lower one may need fewer repairs and fewer hand edits. To compare, write the
same sample week five or more times at each setting and count repairs (run record) and the
review's flags:

```bash
cd src
LLM_TEMPERATURE_AUTHOR=0.6 CURRICULUM_DB_PATH=/tmp/std.db ../venv/bin/python -m authoring \
  --student-json child.json --topic "Frogs: from egg to tadpole to frog" \
  --standards <ids from the sample's README> --no-save --out-dir /tmp/frogs-t06
```

Keep the default unless the lower setting is clearly better over those runs.
