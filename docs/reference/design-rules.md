# Design rules for screens and copy

The rules every parent screen, the front page, the admin screens and model-written text follow.
Why they exist, with examples from this app: [Plain copy](../explanation/plain-copy.md).

Credit: adapted from birep's "LLM UI Smells & How to Avoid Them"
(https://gist.github.com/birep/bb865b2799d3f86d55fde62d7911afbb), which the project adopted in
December 2026. The wording and the app-specific details below are ours; read the gist for the
original reasoning and examples.

## Screens and printed pages

These rules are for screens and for text. A child's printed page may be illustrated: the owner
approved that in December 2026. It does not carry over to screens, which stay as they are, or to
the teacher guide and the prep sheet.

On a child's printed page:

- Pictures come only from the [picture library](pictures.md): one line style, outlines to color.
- A picture on the page has a job: the child counts it, names it, sorts it, matches it, orders it,
  traces its word or colors it. It never contradicts the words.
- The page head is tinted with the day's color and may hold one color picture, for the page or the
  week's topic. That is the only full-color drawing on a sheet.
- The page still works in black and white: no answer depends on a color.
- Pages for grades 6 to 8 use a picture only where it carries information, with grown-up wording.

## The test for anything you add

Every colour, border, motion, badge and sentence has to tell the parent something: what state a
thing is in, or what to do next. If it is there because the screen "looked plain without it",
take it out.

## The rules

| #   | Rule                                                                                                                                            | In this app                                                                                                                                                                                                                                                                                          | Allowed exceptions                                                                                                                                                                                                    |
| --- | ----------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | No eyebrows: no small uppercase, letter-spaced or monospace labels above a heading or card                                                      | A heading says what the section is ("Invite requests"). Step numbers in an ordered list are fine                                                                                                                                                                                                     | Text that is a code someone copies or reads out, such as an invite code                                                                                                                                               |
| 2   | No machinery in the copy: don't tell the parent about the stack, the database, ids, prompts or how the page was built                           | Errors say what failed in the parent's words and what to try. Field labels name what the parent types, not the column                                                                                                                                                                                | Telling the parent what happens to their child's data, including that an AI service reads it, is required disclosure, not leakage                                                                                     |
| 3   | No pulsing dots, "live" or "verified" badges, or status pills for a normal, permanent state                                                     | A badge or status line appears only for a state the parent didn't expect or must act on ("Invite sent", an error)                                                                                                                                                                                    | Motion while work is actually in flight: a loading placeholder, a spinner on a pressed button                                                                                                                         |
| 4   | No purple or indigo accents, gradients, blurred blobs, glows or hover lifts                                                                     | The Cream and Slate palette: slate for actions and links, a cream page, reed ochre for the current step, river blue only for the keyboard focus ring, danger red, success green, flat fills. Hover changes colour, never position                                                                    | None                                                                                                                                                                                                                  |
| 5   | No cards inside cards, notched "fingernail" tabs or grids of identical boxes                                                                    | Separate sections with space, a thin rule (`border-t`) and heading size. Lists use dividers, not a box per item                                                                                                                                                                                      | One card per admin task; a raised shadow on a floating layer (toast, dialog)                                                                                                                                          |
| 6   | No emoji or decorative icons in headings, buttons, links or instructions                                                                        | Words carry the meaning. If an icon is ever needed, one consistent single-weight set                                                                                                                                                                                                                 | On a child's printed pages, drawings from the picture library (see above), and emoji the child counts, sorts or reads as a picture (ten-frame counters, pictographs). The OtterOtter mark beside the product name at the top of a screen (`BrandName`), hidden from screen readers |
| 7   | No sales or hype copy: literal nouns and verbs, one message per screen, no hint that repeats its button, no button labelled with an instruction | "Ask for an invite", not "Unlock your child's potential". Say a thing once per page                                                                                                                                                                                                                  | None                                                                                                                                                                                                                  |
| 8   | Don't overcorrect into the "tasteful" template: editorial serif headings, monospace body, terracotta or sage accents, `//` decorations          | Recursive for everything the parent reads, Andika for everything the child reads. Green is for success only. The cream page and slate ink are the OtterOtter brand, the two colours of the otters in the mark, chosen on purpose in December 2026; they are not licence for the rest of the template | None                                                                                                                                                                                                                  |

The summary rule: if a choice exists only to show that it could be made, delete it.

## Words

- Banned words (technical terms, internal names, sales words): `frontend/lib/bannedWords.ts`.
- All parent wording lives in `frontend/lib/copy.ts`, never inline in a component.
- Model-written text follows the same rules: rules 2 and 14 in `src/authoring/prompts/rules.md` (weeks)
  and `_clean_text` in `src/outline_generator.py` (week ideas).

## Checks

| Check | Command | Covers |
|---|---|---|
| Banned words | `cd frontend && npm run lint:copy` | `lib/copy.ts`, the parent screens and sign-in; a screen added to its target list is picked up by `lint:ui` too |
| Design rules | `cd frontend && npm run lint:ui` | The same files plus the admin screens: rules 1, 3, 4, 5 (heavy shadows) and 6 |
| Printed pages | `pytest tests/test_print_design_rules.py` | Rule 1 (uppercase labels) and rule 4 (purple) in the packet, teacher guide and prep sheet styles |
| Week ideas | `pytest tests/test_outline_generator.py` | Jargon, emoji and sales words in model-written titles and hooks |
| Accessibility, banned words on rendered pages | Playwright, `expectNoViolations` and `expectNoBannedWords` | Each parent screen in the browser tests |

`lint:ui` reads source line by line. It does not see class names built from strings or split across
lines. For a real exception, put a comment containing `design-rules: allow` and the reason on the
line or the line above (a toast or dialog with `shadow-lg` needs one). The older desktop screens
(Dashboard, Students, Plans, Progress Map) are not covered by either lint; they show only with the
login off, except the Progress Map, which opens in the parent shell when the login is on.
