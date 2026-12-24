# CLAUDE.md

Homeschool curriculum app: FastAPI backend (`src/`) + Next.js frontend (`frontend/`) + offline
worksheet generators (`scripts/`). SQLite DB at `curriculum.db`.

## Environment bootstrap

Always use `venv/bin/python` — never system python. The E2E suite hard-codes `venv/bin/uvicorn`
(`frontend/global-setup.ts`), so the venv must live at the repo root.

```bash
# Python 3.12+ required; CI and production use 3.15 (networkx 3.7 needs >= 3.12).
# Use uv to get the same version as CI:
uv venv --python 3.15 --seed venv
venv/bin/pip install -r requirements-dev.txt

cd frontend && npm install && npx playwright install chromium
venv/bin/python src/ingest_standards.py   # creates curriculum.db (one-time)
```

## Commands

| What | Command | Notes |
|------|---------|-------|
| Backend dev server | `cd src && ../venv/bin/uvicorn main:app --reload` | port 8000 |
| Frontend dev server | `cd frontend && npm run dev` | port 3000 |
| Backend tests | `venv/bin/python -m pytest tests/ -v --tb=short` | fast (~3s) |
| E2E tests | `cd frontend && npm run test:e2e` | self-contained, see below |
| Type check | `cd frontend && npm run type-check` | |
| Format check | `cd frontend && npm run format:check` | Prettier |
| Copy and design checks | `cd frontend && npm run lint:copy && npm run lint:ui` | banned words; decoration the design rules keep out |
| Python lint/format | ruff + black, 100-char lines | pre-commit enforces |
| Generate a week packet | `venv/bin/python scripts/generate_<theme>_week_series.py` | see /generate-week skill |

The E2E suite spawns its own backend on port 8182 with an isolated DB (`/tmp/playwright-test.db`)
and a production-build frontend on port 3002 (`next build` + `next start`, not `next dev`) — it never
touches `curriculum.db` or the dev servers. Override ports/DB with `E2E_BACKEND_PORT`,
`E2E_FRONTEND_PORT`, `E2E_LLM_STUB_PORT`, `PLAYWRIGHT_DB_FILE` to run several worktrees at once.
Coverage and stability notes: `frontend/e2e/COVERAGE.md`.

## Login (off by default)

`AUTH_REQUIRED=1` turns on username/password login: `src/auth/` (scrypt, sessions, progressive
lockout; accounts from `python -m auth create-user` or invite-only email-verified signup
(`src/mailer.py`); the loop console audits cross-family looks), a global gate in `src/main.py`
with a small public allowlist (`auth.web.PUBLIC_PATHS`; a route-inventory test fails if a new
route is left open), `frontend/proxy.ts` (page redirect; public pages in `PUBLIC_PAGES`,
`frontend/lib/auth.ts`), `/login`, `/signup` and the front page `/`. `SIGNUP_MODE=open` (backend
only) drops the invite code. Docs:
`docs/how-to/turn-on-login.md`, `docs/reference/login.md`. E2E: the `auth` Playwright project has
its own backend and frontend (ports 8184/3003, `AUTH_BACKOFF_SCALE` shortens lockouts); the main
suite keeps login off. `E2E_SKIP_AUTH=1` leaves the auth project and its two servers out (CI
always runs them).

## Architecture map

- `src/main.py` — FastAPI app; students, weekly packets, feedback, artifacts endpoints
- `src/llm/` — model layer (OpenRouter provider, per-task models in `models.json`, retry/fallback, structured output, usage ledger and caps, key redaction)
- `src/agent.py` — LLM-driven weekly plan generation through `src/llm` (needs `OPENROUTER_API_KEY`)
- `src/trio_generator.py` — generates 3 plans per student post-feedback
- `src/worksheet_html_renderer.py` — HTML print-packet engine (preferred for printables)
- `src/worksheet_html_renderer.py` — HTML engine (all 24 types, browser-printable)
- `src/weekdoc/art/`, `src/picture_pages.py` — picture library and picture pages (`docs/reference/pictures.md`)
- `src/worksheets/` — 22 worksheet types; `factory.py` is the unified entry point
- `tests/` — pytest; fixtures in `conftest.py`, builders in `factories.py` (temp DBs, never `curriculum.db`)
- `frontend/e2e/` — Playwright specs; seeding helpers in `fixtures/api.ts` (backed by `scripts/e2e_seed.py`)

## Conventions

- **Read `docs/reference/design-rules.md` before changing a screen or reader-facing text**; parent
  wording goes in `frontend/lib/copy.ts`; run `lint:copy` and `lint:ui`.
- **Read `AGENTS.md` before any worksheet/lesson work** — worksheet-type table, pedagogy patterns,
  renderer selection, and git workflow rules live there. Do not duplicate them here.
- **Never commit to `main`** — branch from `origin/main`, open a PR (AGENTS.md §7).
- Conventional commits: `feat:` / `fix:` / `docs:`.
- **Week output rule**: a generated week's assets go in its own `<theme>_week_series/` directory at
  the repo root — `<theme>_week.html` (student packet) and `<theme>_week_teacher_guide.html`
  (teacher guide), both emitted by the generator script. Output dirs are gitignored: the script is
  the only tracked artifact and must fully reproduce the week.
- **`examples/` is the one exception**: curated, shareable output lives in `examples/<theme>-week/`
  and is intentionally tracked. Use hyphens — the `*_series/` ignore pattern would swallow an
  underscored name. Only add output fit for a stranger to read, and only when its generator script
  is committed too.
- **`student_profile.json` is gitignored and describes a real child.** Never commit it, echo it into
  a PR body, or paste it into an issue. `student_profile.example.json` is the tracked template;
  `/generate-week` bootstraps the real file by asking the user when it's missing.
- `scripts/reference/` (gitignored, may be absent) holds bespoke one-off generator scripts kept as
  local reference — not canonical patterns.
- Audience docs split by reader: `README.md` for non-technical users (printing and authoring weeks),
  `CONTRIBUTING.md` for developers (setup, tests, Docker, PR workflow), `AGENTS.md` for worksheet
  and pedagogy internals. Keep dev detail out of `README.md`.
- **Docs follow [Diátaxis](https://diataxis.fr/)**: every page under `docs/` is one of tutorial,
  how-to, reference or explanation, in the matching folder. Read `docs/README.md` before adding or
  moving a page; don't mix kinds in one page, link between them.

## Skills

- `/feature <request>` — full pipeline: explore → plan → implement on a branch → tests → PR
- `/generate-week <theme>` — author a themed 5-day printable week offline (no OpenAI key)
- `/test` — run/interpret the pytest and Playwright suites, including single-test invocations
