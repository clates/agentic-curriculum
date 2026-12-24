# Remake the front page's sample weeks

The front page links four sample weeks in `frontend/public/sample-week/<slug>/`. Each holds
`week.json`, the three printed pages made from it (`pages.html`, `guide.html`, `prep.html`), an
`EDITS.md`, a `README.md` with a fact check, and `sheets/`, the pictures of its sheets that the front
page shows. Follow these steps when the renderer changes,
when the author model or prompt changes, or when a sample is wrong.

## After a renderer change

`tests/test_sample_weeks.py` fails when a sample's pages no longer match a fresh render.

1. Print the pages again from the committed weeks:

   ```bash
   venv/bin/python scripts/render_sample_weeks.py
   ```

2. Measure every sheet: `venv/bin/python scripts/check_pages.py` prints how full each sheet is and
   names any that runs past one Letter page or lost its day bar and name line (needs Playwright with
   Chromium; the script says how to install it). Then open the changed pages in a browser and
   check a 360px-wide window (no sideways scroll).
3. Take the front page's pictures again: `venv/bin/python scripts/shoot_sample_sheets.py` (needs
   Playwright with Chromium too).
4. Commit the new pages and pictures with the renderer change.

## After an author model or prompt change

The samples must show what families get, so write them again with the model and prompt the app
uses.

1. Make a standards database outside the repo:

   ```bash
   CURRICULUM_DB_PATH=/tmp/std.db venv/bin/python src/ingest_standards.py
   ```

2. Write the week with the made-up child, topic and standards listed in the sample's
   `README.md`. Never use a real child's profile. Don't pass `--model`, so the run uses the app's
   own author model. Set what the hosted app sets, so the week is audited as a family's is:

   ```bash
   cd src
   AGENTIC_HOSTED=1 AUTHOR_AUDIT=repair AUTHOR_REVIEW=off \
   CURRICULUM_DB_PATH=/tmp/std.db ../venv/bin/python -m authoring --student-json child.json \
     --topic "Backyard Birds" --standards <ids from README.md> --no-save --out-dir /tmp/birds
   ```

3. Copy `week.json` into the sample's folder and commit it unchanged, so the folder's history
   keeps the model's own version.
4. Review the week against the checklist in the front-page hand-off: grade fit, every factual
   sentence against a named source, answer keys, the gather list and scripts, nothing from the
   machinery, and one Letter page per sheet. Look at every sheet as a picture, too. The four narrators
   need four different names; a test checks it.
5. Fix only small things, in `week.json`, and list each one in `EDITS.md`. If a week needs more
   than about five edits, or a factual or answer-key error got past the gate, fix the cause in
   the pipeline and write the week again instead.
6. Update the fact-check table and the run details in `README.md`.
7. Run `venv/bin/python scripts/render_sample_weeks.py` and check the pages as above.
8. Change the front page's sheets as below, since the new week has new titles, and commit.

## Change which sheets the front page shows

1. Edit `frontend/lib/sampleSheets.json`. Each sheet is named by its sample's folder and the title
   printed on it: three under `hero` (the last one is in front), four under `row`, and the teacher guide.
2. Run `venv/bin/python scripts/shoot_sample_sheets.py`. It takes the pictures and removes the ones no
   longer listed.
3. Look at the front page at 390, 768 and 1440 px wide, and commit the list with the pictures.
   `tests/test_sample_weeks.py` fails when a title is no longer in its week or a picture is missing.

## Add or remove a sample

1. Add the folder as above, and its child's made-up first name to `NAMES` in
   `scripts/render_sample_weeks.py`.
2. Add the sample to `landing.samples` in `frontend/lib/copy.ts` and to the `samples` list in
   `frontend/e2e/auth/landing.spec.ts`.
3. Keep each sample's line on the front page to its grade, topic and subjects. The parent's time per day is stated once, in step two of "How a week works" (`landing.steps` in `copy.ts`), from the owner's own experience.
