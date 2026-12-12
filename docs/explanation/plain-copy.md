# Plain copy: what the parent reads and why it reads that way

The parent screens are written for someone standing at a printer with a child nearby. Every line
should tell them what is true or what to do next, in their words. A short list of habits makes an
interface read as machine-made and generic, and this app avoids them on purpose. The list follows
the "LLM UI smells" checklist the project adopted in December 2026.

## The habits we keep out

- **Talking about the machinery.** The parent never reads "backend", "API", "the AI", a database
  status, an id or a commit hash. Those are true, but they give the parent nothing to do. Errors
  say what failed in the parent's terms and what to try (see `states` in `frontend/lib/copy.ts`).
  The build stamp lives on the admin page only.
- **Labels from the database.** A field is named for what the parent types ("First name"), not for
  the column it fills. Raw status values such as `generated` never reach the screen.
- **Decoration standing in for content.** No gradient buttons, hover lifts, blurred scrims,
  placeholder avatars or a large decorative "404". The Ruled Paper palette and two fonts carry the
  look; components add colour only where it means something (primary action, danger, done).
- **Invented numbers.** A count is only shown when it answers a question the parent has. "Active
  Students" implied tracking that doesn't exist, so it became "Students".
- **Hints that repeat the button.** If the button says "I've printed it", no line under it says
  "press when you've printed it".
- **Sales words and emoji in instructions.** "Unleash", "supercharge", "seamless" and the like say
  nothing a child does. Emoji appear on printed pages only where the child counts, sorts or reads
  them as pictures (ten-frame counters, pictographs, picture sequences), never in titles,
  headings, instructions or the teacher guide.

## Where the rules are enforced

| What | How |
| --- | --- |
| Words the parent screens may not use | `frontend/lib/bannedWords.ts`, checked by `npm run lint:copy` over the parent screens |
| All parent wording in one place | `frontend/lib/copy.ts` |
| Model-written week ideas (titles, hooks) | `_clean_text` in `src/outline_generator.py` rejects jargon, emoji and sales words, so the model is asked to try again |
| Model-written weeks | rule 2 in `src/authoring/prompts/rules.md` |

The older desktop screens (Dashboard, Students, Plans, Progress Map) are only reachable when the
login is off. They follow the same habits, but `lint:copy` doesn't cover them yet.

## Why a gate and not only a prompt

Prompts drift. A model told "no emoji" still produces one now and then, and the parent sees the
outline titles first. A deterministic check costs nothing, gives the model a specific reason to
retry, and makes the rule testable (`tests/test_outline_generator.py`).
