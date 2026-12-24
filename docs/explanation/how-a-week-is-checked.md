# How a written week is checked

A week the author model writes goes through four checks before it is saved. The first three can
send it, or only the days with problems, back to the model with feedback; the fourth only flags.

| Check | Where | What it catches | What happens |
|---|---|---|---|
| Plan shape | `src/authoring/plan.py` | Unknown or hidden kinds, fewer than 2 or more than 3 printed pages a day, missing `story_facts`, `watch_facts`, `responds_by` or `fills`; when the week is written one day at a time, also a standard no day teaches, a page the plan already makes too big, more than one card a day, and a missing style sheet | The plan goes back to the plan model for a rewrite |
| Gate | `src/authoring/gate.py` | Missing answers, wrong arithmetic and clock answers, matching rows that show their own answer, a page with no title or instructions, a drawing page whose labels have no clue, pages too big by count (reading words and answer lines, ten-frame problems), standards, prep checks, guide callouts, placeholder text | The days with problems go back for a rewrite, or the whole week (see below) |
| Page check | `src/authoring/page_check.py` | A sheet that runs past one Letter page or printed with no day bar or name line (measured in headless Chromium); sheets under 40% full are warnings | The days with overflow or missing heads go back for a rewrite, or the whole week (see below); how full each sheet is goes on the run record |
| Review | `src/authoring/review.py` | False or misleading facts, numbers that differ between pages, story events that can't happen, answer keys that don't answer their question, readings that give their answers away; and, from pictures of the sheets, labels that point at nothing, pictures that contradict the words, nowhere to write | Flags on the run record's warnings, which the admin review screen lists; the week is saved as written |

## Switches

| Setting | Values | Default |
|---|---|---|
| `AUTHOR_PAGE_CHECK` | `auto` (runs when Playwright and Chromium are installed, records `unavailable` otherwise), `off` | `auto` |
| `AUTHOR_REVIEW` | `flag` (facts and page pictures), `facts` (text only), `off` | `flag` |
| `AUTHOR_REPAIR_SCOPE` | `day` (repair only the days with problems when it can), `week` (always repair the whole week) | `day` |
| `AUTHOR_PIPELINE` | `week` (one call writes the whole week), `days` (each day is written by its own call, side by side) | `week` |
| `AUTHOR_DAY_WORKERS` | how many calls of a `days` week run at once | `6` |
| `LLM_MODEL_AUTHOR` | any OpenRouter model id; writes and repairs the week | `openai/gpt-6.2-sol` (`src/llm/models.json`); falls back to `z-ai/glm-5.3` on the same errors as the plan |
| `LLM_MODEL_PLAN` | any OpenRouter model id; plans the week in both pipelines (`LLM_MODEL_AUTHOR` and `--model` do not) | `openai/gpt-6.2-sol` (`src/llm/models.json`); after its retries run out on a rate limit, timeout, connection or server error, `z-ai/glm-5.3`. A refused request (4xx) does not fall back |
| `LLM_MODEL_REVIEW` | any OpenRouter model id that reads images | `anthropic/claude-haiku-5.5` (`src/llm/models.json`) |

The page check and the page pictures need Playwright with Chromium on the machine that writes
weeks: `pip install playwright && playwright install --with-deps chromium`. Neither is in the
production image yet. The run record says whether each check ran (`page_check`, `review`,
`review_errors`).

Tests run with the page check and review off, and with `AUTHOR_REPAIR_SCOPE=week`, unless a test
turns one on (`tests/conftest.py`). `AUTHOR_PIPELINE` is unset, so they use `week`.

## Why a fallback model gets a differently written request

The author and the plan model read the shape of their reply from the request itself
(`json_schema` mode). The fallback, `z-ai/glm-5.3`, needs `json_object` mode with the schema
written in the prompt. So when the first model's retries run out, the model layer
(`src/llm/client.py`) rewrites the request for the fallback before sending it: its mode, the
schema as one last message, its own sampling and its own output limit. This covers the plan, the
draft, each day of a `days` week and every repair. The next call starts with the first model
again.

## Why a rejected week is repaired one day at a time

The week is written in one call: five days, the teacher guide and the prep checks, about 46,000
characters of JSON. A whole-week repair sends the brief and that entire week back and asks for
the entire week again. When the only problem is a Friday sheet that runs long, the model still
rewrites Monday to Thursday, and its hidden reasoning with them. The author model's output costs
about five times its input, so that rewrite is most of a repair's cost and time.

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

## Why a week can be written one day at a time

Repairing one day at a time still starts from a week written in one long call: about 12,000
output tokens and two and a half minutes with the default author (about 75,000 and five with
`z-ai/glm-5.3`, the author when this was built) before the first check can run. With `AUTHOR_PIPELINE=days` the
week is written coarse to fine instead, each step finished before the next starts.

First the plan model plans the week. The plan is small, so a frontier model costs a few cents
there (it is now the default author too), and the plan is where a wrong choice costs most: a standard left out or a page planned too
big shows up in every day written from it. Besides the days and pages, the plan holds a short
style sheet (the narrator's voice, person and tense, reading level, recurring phrases, the names
of everyone in the story) and the callbacks between days. Those let five writers who never see
each other's days write one week. The plan is checked before any day is written, and a fault
goes back to the plan model, not to the days.

Then each day is written by its own call to the author model, all at once. Every call opens with
the same messages, byte for byte: the brief, the plan with its style sheet, and the schemas. Only
a last short message names the day. A provider that caches prompts can serve that opening from
its cache for the second day onward. Each reply is one day, checked on its own against its plan,
and a day that fails is written again alone. One more small call writes what belongs to no day
(the title and the guide's summary). Code joins the rest: a thing two days gather goes on the
week's list, and the narrator, the arc and the guide's details come from the plan.

The repairs run from the coarsest to the finest. A standard that no written day teaches is a
fault of the plan, so the plan model revises the plan and only the days whose plan changed are
written again. If that revision or rewrite fails, the written week is kept and the
standard is listed as uncovered, as a one-call week would list it; only the spending cap ends
the run there. Then the gate and the page check run, and their problems go to the days they are
on, as above (or, with `AUTHOR_REPAIR_SCOPE=week`, to a whole-week repair). A problem of the whole week that days can fix goes to those days: too few prep
checks in all goes to each day with fewer than two. Last comes the fact repair, which runs only
on a week whose structure is clean, so a later structural rewrite can never undo a corrected
fact. Its hook exists; the fact bank that will drive it does not yet.

If the days cannot be written (a day or the week's own parts keep failing, the plan keeps its
faults, or the days do not make a valid week), the run writes the whole week in one call, as
`week` does, and the run record says why under `fallback`. The repair limit, the run's spending
cap and the family's monthly cap cover every call. Calls running side by side are each checked
against the cap before they start, so a run can pass its cap by the cost of the calls already in
flight.

The run record lists every call under `calls`, with its rung (`plan`, `plan-repair`, `day-2`,
`week-parts`, `repair-day-2`, `repair-week`), model, tokens, cached tokens, cost and seconds.

The days pipeline is not cheaper yet. In its first trial (a grade 2 week written by
`z-ai/glm-5.3`, December 2026) the
five days together wrote about 131,000 output tokens where one call writes about 75,000, because
each day's call reasons through the whole brief on its own; the run cost about two and a half
times a `week` run and finished nearly a third sooner. No input was served from a cache. The
calls start together, so no cache exists yet when they arrive, and on OpenRouter `z-ai/glm-5.3`
charges almost the same for a cached token as for a fresh one anyway. Models that discount
cached input heavily would gain from writing one day first and the rest after it.

## Trying a lower author temperature

The default author, `openai/gpt-6.2-sol`, takes no temperature, so none is sent. An author that
takes one runs at its maker's recommended temperature (1.0 for `z-ai/glm-5.3`). For long
structured output a lower one may need fewer repairs and fewer hand edits. To compare, write the
same sample week five or more times at each setting and count repairs (run record) and the
review's flags:

```bash
cd src
LLM_MODEL_AUTHOR=z-ai/glm-5.3 LLM_TEMPERATURE_AUTHOR=0.6 CURRICULUM_DB_PATH=/tmp/std.db \
  ../venv/bin/python -m authoring \
  --student-json child.json --topic "Frogs: from egg to tadpole to frog" \
  --standards <ids from the sample's README> --no-save --out-dir /tmp/frogs-t06
```

Keep the default unless the lower setting is clearly better over those runs.
