# How a written week is checked

A week the author model writes goes through five checks before it is saved. The first three can
send it, or only the days with problems, back to the model with feedback; the fourth sends back
single sentences; the fifth only flags.

| Check | Where | What it catches | What happens |
|---|---|---|---|
| Plan shape | `src/authoring/plan.py` | Unknown or hidden kinds, fewer than 2 or more than 3 printed pages a day, missing `story_facts`, `watch_facts`, `responds_by` or `fills`; when the week is written one day at a time, also a standard no day teaches, a page the plan already makes too big, more than one card a day, and a missing style sheet | The plan goes back to the plan model for a rewrite |
| Gate | `src/authoring/gate.py` | Missing answers, wrong arithmetic and clock answers, matching rows that show their own answer, a page with no title or instructions, a drawing page whose labels have no clue, pages too big by count (reading words and answer lines, ten-frame problems), standards, prep checks, guide callouts, placeholder text | The days with problems go back for a rewrite, or the whole week (see below) |
| Page check | `src/authoring/page_check.py` | A sheet that runs past one Letter page or printed with no day bar or name line (measured in headless Chromium); sheets under 35% full are warnings | The days with overflow or missing heads go back for a rewrite, or the whole week (see below); how full each sheet is goes on the run record |
| Fact audit | `src/authoring/audit.py` | Statements that are false, misleading for the child's age, or contradict another part of the week; wrong answers in a key. A strong model that did not write the week reads all of its text | False statements, and others it is sure of, go back to the writer sentence by sentence; a week with a false statement left is held for an admin (see below). Doubts are warnings |
| Page review | `src/authoring/review.py` | From pictures of the sheets: labels that point at nothing, pictures that contradict the words, nowhere to write | Flags on the run record's warnings, which the admin review screen lists; the week is saved as written |

## Switches

| Setting | Values | Default |
|---|---|---|
| `AUTHOR_PAGE_CHECK` | `auto` (runs when Playwright and Chromium are installed, records `unavailable` otherwise), `off` | `auto` |
| `AUTHOR_AUDIT` | `repair` (find and fix), `flag` (find only; a false statement still holds the week), `off` | `repair` |
| `AUTHOR_REVIEW` | `flag` (page pictures), `off`. The old value `facts` now means `off`: the audit reads the facts | `flag` |
| `AUTHOR_REPAIR_SCOPE` | `day` (repair only the days with problems when it can), `week` (always repair the whole week) | `day` |
| `AUTHOR_PIPELINE` | `week` (one call writes the whole week), `days` (each day is written by its own call, side by side) | `week` |
| `AUTHOR_DAY_WORKERS` | how many calls of a `days` week run at once | `6` |
| `LLM_MODEL_PLAN` | any OpenRouter model id; plans the week in both pipelines (`LLM_MODEL_AUTHOR` and `--model` do not) | `openai/gpt-6.2-sol` (`src/llm/models.json`); after its retries run out on a rate limit, timeout, connection or server error, `z-ai/glm-5.3`. A refused request (4xx) does not fall back |
| `LLM_MODEL_AUDIT` | any OpenRouter model id with a zero-retention endpoint, which the hosted app requires | `google/gemini-4-hydrogen` (`src/llm/models.json`); after its retries run out, `anthropic/claude-opus-5.5` |
| `LLM_MODEL_REVIEW` | any OpenRouter model id that reads images | `anthropic/claude-haiku-5.5` (`src/llm/models.json`) |

The page check and the page pictures need Playwright with Chromium on the machine that writes
weeks: `pip install playwright && playwright install --with-deps chromium`. Neither is in the
production image yet. The run record says whether each check ran (`page_check`, `audit`,
`review`, `review_errors`).

Tests run with the page check, audit and review off, and with `AUTHOR_REPAIR_SCOPE=week`, unless a test
turns one on (`tests/conftest.py`). `AUTHOR_PIPELINE` is unset, so they use `week`.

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

## Why a week can be written one day at a time

Repairing one day at a time still starts from a week written in one long call: about 75,000
output tokens and five minutes before the first check can run. With `AUTHOR_PIPELINE=days` the
week is written coarse to fine instead, each step finished before the next starts.

First a stronger model plans the week. The plan is small, so a frontier model costs a few cents
there, and the plan is where a wrong choice costs most: a standard left out or a page planned too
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
fact. Its hook exists, but nothing drives it: facts are fixed after the fact audit, in
both pipelines (see below).

If the days cannot be written (a day or the week's own parts keep failing, the plan keeps its
faults, or the days do not make a valid week), the run writes the whole week in one call, as
`week` does, and the run record says why under `fallback`. The repair limit, the run's spending
cap and the family's monthly cap cover every call. Calls running side by side are each checked
against the cap before they start, so a run can pass its cap by the cost of the calls already in
flight.

The run record lists every call under `calls`, with its rung (`plan`, `plan-repair`, `day-2`,
`week-parts`, `repair-day-2`, `repair-week`), model, tokens, cached tokens, cost and seconds.

The days pipeline is not cheaper yet. In its first trial (a grade 2 week, December 2026) the
five days together wrote about 131,000 output tokens where one call writes about 75,000, because
each day's call reasons through the whole brief on its own; the run cost about two and a half
times a `week` run and finished nearly a third sooner. No input was served from a cache. The
calls start together, so no cache exists yet when they arrive, and on OpenRouter `z-ai/glm-5.3`
charges almost the same for a cached token as for a fresh one anyway. Models that discount
cached input heavily would gain from writing one day first and the rest after it.

## Why one strong model reads the finished week

A false fact reaching a child is the worst thing a week can do, and no rule in the gate can see
one. The writer can't be asked to check itself: it wrote the sentence because it believed it. So a
different, strong model reads the whole week once it is otherwise finished, with the week's text
and the grade and nothing else about the child. In trials on weeks with planted errors it found
all of them, and it raised no alarm on clean weeks from the current writer. It replaced a small
model's fact review, which only flagged.

A finding goes back to the writer when it says something is false, or when the auditor is sure
that something misleads or contradicts. The writer changes sentences, not pages: rewriting a page
to fix one fact would put every other checked sentence on it at risk. A wrong fact in a reading
usually comes back in a question, an answer key and the guide, so the writer is also shown the
other places that seem to say the same thing. It may keep a sentence it believes is right, and its
reason is recorded.

Then the week is checked as if it were new: the gate, the page check, and the auditor again, for
at most two rounds. A sentence that no longer fits its page gets the one-day repair described
above; if that fails too, the change is dropped. A finding counts as fixed only when its text
changed and the next audit didn't raise it. A contradiction can also be settled by changing its
other side.

### Why a week can be held

When a false statement is still open at the end, the auditor and the writer disagree, or the money
or the model ran out first. A person should decide, and the family shouldn't get the week in the
meantime. So the week is saved but held: its plan stays at the authoring step with the attention
flag up, the parent's card says someone is taking a closer look, and the week is missing from
their past weeks. The loop console shows an admin the statement, why it is false and what the
writer said, and the admin can release the week as it is.

An audit that can't run at all is different. Nothing is known to be wrong, and an outage at a
model provider shouldn't leave every family without a week. That week goes out, and its review in
the console opens with a warning that nobody checked its facts.

The audit counts toward the run's spending cap like any other call. A run that reaches the cap
still saves its week: without an audit it goes out with that warning, and with a false statement
found but not settled it is held.

The run record keeps all of it under `audit`: each finding with its outcome and the text before
and after, the rounds, the cost and the time.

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
