# How a written week is checked

A week the author model writes goes through four checks before it is saved. The first three can
send it back to the model with feedback; the fourth only flags.

| Check | Where | What it catches | What happens |
|---|---|---|---|
| Plan shape | `src/authoring/plan.py` | Unknown or hidden kinds, fewer than 2 or more than 3 printed pages a day, missing `story_facts`, `watch_facts`, `responds_by` or `fills` | The plan goes back for a rewrite |
| Gate | `src/authoring/gate.py` | Missing answers, wrong arithmetic and clock answers, matching rows that show their own answer, a page with no title or instructions, a drawing page whose labels have no clue, pages too big by count (reading words and answer lines, ten-frame problems), standards, prep checks, guide callouts, placeholder text | The week goes back for a rewrite |
| Page check | `src/authoring/page_check.py` | A sheet that runs past one Letter page or printed with no day bar or name line (measured in headless Chromium); sheets under 35% full are warnings | Overflow and missing heads go back for a rewrite; how full each sheet is goes on the run record |
| Review | `src/authoring/review.py` | False or misleading facts, numbers that differ between pages, story events that can't happen, answer keys that don't answer their question, readings that give their answers away; and, from pictures of the sheets, labels that point at nothing, pictures that contradict the words, nowhere to write | Flags on the run record's warnings, which the admin review screen lists; the week is saved as written |

## Switches

| Setting | Values | Default |
|---|---|---|
| `AUTHOR_PAGE_CHECK` | `auto` (runs when Playwright and Chromium are installed, records `unavailable` otherwise), `off` | `auto` |
| `AUTHOR_REVIEW` | `flag` (facts and page pictures), `facts` (text only), `off` | `flag` |
| `LLM_MODEL_REVIEW` | any OpenRouter model id that reads images | `anthropic/claude-haiku-5.5` (`src/llm/models.json`) |

The page check and the page pictures need Playwright with Chromium on the machine that writes
weeks: `pip install playwright && playwright install --with-deps chromium`. Neither is in the
production image yet. The run record says whether each check ran (`page_check`, `review`,
`review_errors`).

Tests run with both switches off unless a test turns one on (`tests/conftest.py`).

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
