# Plain copy: what the parent reads and why it reads that way

The parent screens are written for someone standing at a printer with a child nearby. Every line
should tell them what is true or what to do next, in their words. A short list of habits makes an
interface read as machine-made and generic, and this app avoids them on purpose. The list follows
the "LLM UI smells" checklist the project adopted in December 2026. The rules themselves, with
their exceptions and checks, are in [Design rules](../reference/design-rules.md).

## The habits we keep out

- **Talking about the machinery.** The parent never reads "backend", "API", "the AI", a database
  status, an id or a commit hash. Those are true, but they give the parent nothing to do. Errors
  say what failed in the parent's terms and what to try (see `states` in `frontend/lib/copy.ts`).
  The build stamp lives on the admin page only.
- **Labels from the database.** A field is named for what the parent types ("First name"), not for
  the column it fills. Raw status values such as `generated` never reach the screen.
- **Decoration standing in for content.** No gradient buttons, hover lifts, blurred scrims,
  placeholder avatars or a large decorative "404". The Cream and Slate palette and two fonts carry the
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

Four places hold these rules. The words the parent screens may not use sit in
`frontend/lib/bannedWords.ts`, and `npm run lint:copy` checks the parent screens against them;
`npm run lint:ui` checks the same screens and the admin screens for decoration. All
parent wording lives in one file, `frontend/lib/copy.ts`. Model-written week ideas (titles and
hooks) go through `_clean_text` in `src/outline_generator.py`, which rejects jargon, emoji and
sales words so the model is asked to try again. Model-written weeks follow rules 2 and 14 in
`src/authoring/prompts/rules.md`.

The sales-word list is short on purpose. It leaves out words that are ordinary in a child's topic
("unlocking ciphers", "streamlined boats"). It still refuses "seamless", so "Seamless patterns"
costs one retry and the model says "repeating patterns" instead.

The older desktop screens (Dashboard, Students, Plans, Progress Map) are only reachable when the
login is off, except the Progress Map, which How it's going links to. They follow the same habits,
but `lint:copy` doesn't cover them yet.

Some rules no check can read: nesting, hype copy, repeated hints and the overall feel. So before
merging a change to a screen, read each new string as a parent on a phone would, and look at the
screen at 360px wide.

## Why a gate and not only a prompt

Prompts drift. A model told "no emoji" still produces one now and then, and the parent sees the
outline titles first. A deterministic check costs nothing, gives the model a specific reason to
retry, and makes the rule testable (`tests/test_outline_generator.py`).
