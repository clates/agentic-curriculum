# How a written week is checked

A week the author model writes goes through five checks before it is saved. The first three can
send it, or only the days with problems, back to the model with feedback; the fourth sends back
single sentences; the fifth only flags.

| Check | Where | What it catches | What happens |
|---|---|---|---|
| Plan shape | `src/authoring/plan.py` | Unknown or hidden kinds, fewer than 2 or more than 3 printed pages a day, missing `story_facts`, `watch_facts`, `responds_by` or `fills`; when the week is written one day at a time, also a standard no day teaches, a page the plan already makes too big, more than one card a day, and a missing style sheet | The plan goes back to the plan model for a rewrite |
| Gate | `src/authoring/gate.py` | Missing answers, wrong arithmetic and clock answers, matching rows that show their own answer, a page with no title or instructions, a drawing page whose labels have no clue, pages too big by count (reading words and answer lines, ten-frame problems), standards, prep checks, guide callouts, placeholder text | The days with problems go back for a rewrite, or the whole week (see below) |
| Page check | `src/authoring/page_check.py` | A sheet that runs past one Letter page or printed with no day bar or name line (measured in headless Chromium); sheets under 40% full are warnings | The days with overflow or missing heads go back for a rewrite, or the whole week (see below); how full each sheet is goes on the run record |
| Fact audit | `src/authoring/audit.py`, `audit_findings.py` | Statements that are false, misleading for the child's age, or contradict another part of the week; wrong answers in a key; readings that give away an answer the child should work out. A strong model that did not write the week reads all of its text | Wrong statements go back to the writer sentence by sentence; a week with one left can be held for an admin (see below). Doubts are warnings |
| Page review | `src/authoring/review.py` | From pictures of the sheets: labels that point at nothing, pictures that contradict the words, nowhere to write | Flags on the run record's warnings, which the admin review screen lists; the week is saved as written |

## Switches

| Setting | Values | Default |
|---|---|---|
| `AUTHOR_PAGE_CHECK` | `auto` (runs when Playwright and Chromium are installed, records `unavailable` otherwise), `off` | `auto` |
| `AUTHOR_AUDIT` | `repair` (find and fix), `flag` (find only; a wrong statement can still hold the week), `off` | `repair` |
| `AUTHOR_REVIEW` | `flag` (page pictures), `off`. The old value `facts` now means `off`: the audit reads the facts | `flag` |
| `AUTHOR_REPAIR_SCOPE` | `day` (repair only the days with problems when it can), `week` (always repair the whole week) | `day` |
| `AUTHOR_PIPELINE` | `week` (one call writes the whole week), `days` (each day is written by its own call, side by side) | `week` |
| `AUTHOR_DAY_WORKERS` | how many calls of a `days` week run at once | `6` |
| `LLM_MODEL_AUTHOR` | any OpenRouter model id; writes and repairs the week | `openai/gpt-6.2-sol` (`src/llm/models.json`); falls back to `z-ai/glm-5.3` on the same errors as the plan |
| `LLM_MODEL_PLAN` | any OpenRouter model id; plans the week in both pipelines (`LLM_MODEL_AUTHOR` and `--model` do not) | `openai/gpt-6.2-sol` (`src/llm/models.json`); after its retries run out on a rate limit, timeout, connection or server error, `z-ai/glm-5.3`. A refused request (4xx) does not fall back |
| `LLM_MODEL_AUDIT` | any OpenRouter model id with a zero-retention endpoint, which the hosted app requires | `google/gemini-4-hydrogen` (`src/llm/models.json`) |
| `LLM_FALLBACK_MODEL_AUDIT` | backup auditors, comma-separated, tried in order when the one before fails for any reason but the spending cap; empty for none | `google/gemini-4-neon`, then `mistralai/mistral-large-4-0` |
| `LLM_MODEL_REVIEW` | any OpenRouter model id that reads images | `anthropic/claude-haiku-5.5` (`src/llm/models.json`) |

The page check and the page pictures need Playwright with Chromium on the machine that writes
weeks: `pip install playwright && playwright install --with-deps chromium`. Neither is in the
production image yet. The run record says whether each check ran (`page_check`, `audit`,
`review`, `review_errors`).

Tests run with the page check, audit and review off, and with `AUTHOR_REPAIR_SCOPE=week`, unless a test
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

The days pipeline is not cheaper yet. In its first trial (a grade 2 week written by
`z-ai/glm-5.3`, December 2026) the
five days together wrote about 131,000 output tokens where one call writes about 75,000, because
each day's call reasons through the whole brief on its own; the run cost about two and a half
times a `week` run and finished nearly a third sooner. No input was served from a cache. The
calls start together, so no cache exists yet when they arrive, and on OpenRouter `z-ai/glm-5.3`
charges almost the same for a cached token as for a fresh one anyway. Models that discount
cached input heavily would gain from writing one day first and the rest after it.

## Why one strong model reads the finished week

A false fact reaching a child is the worst thing a week can do, and no rule in the gate can see
one. The writer can't be asked to check itself: it wrote the sentence because it believed it. So a
different, strong model reads the whole week once it is otherwise finished. It gets the week's
text and the grade. The child's first name is replaced by a placeholder first, because a
fact-checker has no use for it.

The auditor was chosen by trial, on weeks with planted errors and on clean ones. It found every
planted error and raised no alarm on clean weeks. It isn't perfect: on one week it read past a
real error and caught it only on the second read. The audit makes a false fact much less likely to
reach a child; it doesn't rule one out. Its backups are there for the day it fails: the
first is the better reader, and the second runs at another provider, so one outage can't take out
all three. An answer that found neither facts nor errors, or that lists more than 30 errors, is a
model that didn't do the job, and the next one is asked.

### What goes back to the writer

Everything the auditor calls false goes back, however unsure it is. So does anything misleading or
contradictory unless its confidence is low: in the trials, real errors were often called
"misleading" with medium confidence.

The writer changes sentences, not pages. Rewriting a page to fix one fact would put every other
checked sentence on it at risk. A wrong fact in a reading usually comes back in a question, an
answer key and the guide, so the writer is also shown the other places that seem to say the same
thing. It may keep a sentence it believes is right, and its reason is recorded.

Then the week is checked as if it were new: the gate, the page check, and the auditor again, for
at most two rounds. A sentence that no longer fits its page gets the one-day repair described
above; if that fails too, the changes on that day are dropped and the others stay.

### Why "fixed" is decided by the text

An auditor that finds an error once can miss it the next time, so its silence is not proof. A
finding counts as fixed only when the wrong words are gone from every place that had them and the
next audit didn't raise it. Whatever is unclear stays open. Changing the sentence beside it
doesn't count, nor does new punctuation, nor a longer sentence with the same words still in it.
Short answers such as "7" are the exception, since the same answer can be right on the next page:
those have to change only where the auditor pointed ("Thursday, answer key, question 2"). When it
is unclear which of several places it meant, the writer can change the wrong one and give a reason
for each it leaves. If the next audit then has nothing to add, that is a warning and not a hold.
Either way the writer is shown every other field with the same words, and a copy that still stands
on the same day is named in a warning for the admin to check. When the auditor describes a sentence instead of
quoting it, the field it named has to change. A guide note that names a wrong idea so the parent
can watch for it may stay.

A contradiction can be settled by changing its other side, and the writer can keep a sentence that
the next audit then passes over. Neither is proof, so both stay on the review as warnings.

A fix is a new sentence nobody has checked. If no auditor can read the changed week, the fix is
undone and the week goes back to the text that was last audited, with its findings still open.

### Why a week can be held

When something false is still open at the end, the auditor and the writer disagree, or the money
or the model ran out first. A person should decide, and the family shouldn't get the week in the
meantime. The same goes for something the child reads, or hears the parent read out, that the
auditor is sure is misleading. The one exception is a false finding the auditor had little confidence in and the
writer rejected with a reason: that is only a warning.

A held week is saved, but its plan stays at the authoring step with the attention flag up, the
parent's card says someone is taking a closer look, and the week is missing from their past weeks.
The loop console shows an admin the statement, why it is wrong and what the writer said. The admin
releases that week by name, after a confirmation, or dismisses it once a newer week has replaced
it.

A week no auditor could read is different. Nothing is known to be wrong, and an outage at a model
provider shouldn't leave every family without a week. That week goes out, but the console marks
it "facts not checked" on the child's card and in the list of weeks, and the worker logs a warning.
If one of the models did call something false, in an answer that couldn't be used as an audit, the
week is held instead and the review lists what it said.

The audit counts toward the run's spending cap like any other call. Two fifths of the cap is kept
for it, because a week that needed many repairs is the last one that should skip its fact check.
A run that reaches the cap during the audit still saves its week, under the rules above.

The run record keeps all of it under `audit`: which model read the week, each finding with its
outcome and the text before and after, the edits that were refused or undone, the rounds, the cost
and the time.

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
