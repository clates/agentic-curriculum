# Replay a school term as a parent

1. Follow the [development setup](../../CONTRIBUTING.md) and install Chromium for Playwright.
   Leave ports 13751 and 18751 free. Run one term at a time, separately from the login E2E
   suite, which shares the Next.js build directory.
2. From the repository root, run the offline rehearsal with a synthetic child.

   ```sh
   venv/bin/python scripts/run_parent_term.py --weeks 13 --name Maya --math 2 --reading 2
   ```

   To change the dates, pass `--start YYYY-MM-DD` with a Monday early enough for the final
   Friday to have passed. For another child, change the name, grades and comma-separated
   `--interests`. Each run creates a new local family and database.
3. Open the printed `artifacts/terms/.../report.json` path. Check that `passed` is true,
   `completed` matches `requested` and each week has a choice and feedback. Inspect the
   screenshots and per-step JSON files if a week stalls. Keep the run directory private.
   It contains the test account, local mail and generation records.

   Use the offline run to check the browser workflow. It reuses worksheet fixtures, disables
   model audits, reviews and page measurement, and leaves prices blank.
4. For a paid measurement, set a spending limit on a dedicated OpenRouter key. Put
   `OPENROUTER_API_KEY=...` in a private file outside the repository. Use synthetic details
   only. Set `BUDGET_USD` to your chosen threshold and run with the same profile.

   ```sh
   venv/bin/python scripts/run_parent_term.py --weeks 13 --name Maya --math 2 --reading 2 \
     --key-file "$HOME/.otter-term.env" --live-usd "$BUDGET_USD"
   ```

   The application checks the threshold before calls. A call or concurrent calls can take
   spending past it. Reconcile the reported spend with the provider before rerunning.
5. Compare `generation.weekly_loop` and `generation.legacy_trio` in the live report.
   Check `completed` before quoting `projection_usd`. The projection multiplies the mean
   cost of fully priced, completed weeks by 1 or 30 students and 1 or 13 weeks. Charges
   from an incomplete week stay in the reported total. Hosting and test infrastructure
   are outside this estimate.
