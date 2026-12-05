# AGENTS.md

Rules for coding agents working on https://github.com/schmave/demschooltools.

## Where work goes

- **Backend**: Django, under `django/`. Apps (`dst`, `custodia`, and any new ones made with `uv run manage.py startapp`) are registered in `django/demschooltools/settings.py` and routed in `django/demschooltools/urls.py`.
- **Frontend**: React, under `react/`, built by Vite (`react/vite.config.js`). Django templates in `django/*/templates/` load bundles with `django-vite`, mount them on `<div id="react-root">` and pass data in `window.initialData`. A new bundle goes in `rollupOptions.input` and in its template.
- **Legacy Play/Scala app**: `app/`, `conf/`, `project/`, `target/`, `authLibrary/`, `modelsLibrary/`, `lib/`, and the root `package.json`/webpack config. It is frozen: change it only with explicit human approval. It is still live in production and shares the database and logins with Django, so read it whenever Django behaviour has to match Play's.
  - **Exception: `conf/routes`.** Play receives every request and forwards Django's paths with `controllers.Proxy.proxy0` / `controllers.Proxy.proxy`. Until the migration to Django is complete, every new Django route gets a matching `Proxy` line in `conf/routes` in the same change, with no extra approval. Play must be deployed with that line before, or together with, the Django code that links to the route.

Follow the nearest existing pattern: views like `dst/manual_views.py`, React pages like `react/pages/SignInSheetPage`, shared helpers in `dst/utils.py`, `dst/org_config.py`, `dst/pdf_utils.py`, `demschooltools/form_renderer.py`.

## Auth: shared with Play

- **Logging in happens only in Play.** Play sets a signed `PLAY_SESSION` JWT cookie. `PlaySessionMiddleware` (`django/demschooltools/auth.py`) reads it, or falls back to an `AllowedIp`, to set `request.user`, and sets `request.org` from the request's host via `OrganizationHost`. Keep this as the only way users log in. Custodia's `LoginView` just forwards to Play's `/login`.
- **Passwords** live in `users.hashed_password` as bare jBCrypt hashes (`$2a$...`). Play checks them with jBCrypt 0.4, which accepts only the `$2a$` prefix. An empty value means password login is disabled for that user. Set passwords with `User.set_password()` (it uses `demschooltools/hashers.py`), never by writing `User.password` directly. Django's `PASSWORD_HASHERS` are not used for these.
- **Permissions**: filter every query by `organization=request.org`, and check roles with `User.hasRole()` / `UserRole` (or DRF permissions such as `RequireAdmin` in `custodia/views.py`) before reading or changing data. `AllowedIp` access is a convenience, not a security boundary.
- The Django admin is for staff and superusers. `User` has no `groups` or `user_permissions`.

## Database

- `django/dst/models.py` and `django/custodia/models.py` map onto tables that Play also uses (`users`, `user_role`, `linked_account`, `tag`, ...) through `db_table`. Keep column names, `db_table` mappings and constraints as they are; Play depends on them.
- Change the schema only through Django models and `uv run manage.py makemigrations <app>`. When a change touches tables in both `dst` and `custodia`, make the migrations in both apps work together. Leave SQL files such as `fix_case_numbers.sql` alone and run no raw DDL unless a human asks.
- Get written human approval before any migration or backfill that drops, truncates or rewrites data.
- Seed or fix reference data with management commands in `django/dst/management/commands/`.
- Keep the existing uniqueness constraints and partial indexes (e.g. on custodia swipes) intact.

## APIs

- JSON endpoints are DRF `APIView`s/`ViewSet`s returning `Response` (ORJSON), registered in `django/demschooltools/urls.py`, mostly under `/custodia-api/`. Shape output explicitly with a serializer or a helper like `custodia/views.student_to_dict`, so models are never exposed directly.
- HTML pages use `render_main_template` (`dst/utils.py`).
- Let exceptions propagate so Rollbar captures them.

## Running and testing the backend

Run commands from `django/`.

- **Environment**: `django/.venv` belongs to the developer's Mac. When working anywhere else (a Linux sandbox, a VM), set `UV_PROJECT_ENVIRONMENT` to a directory outside the repo, so `uv` leaves that venv alone. `psycopg2` builds from source and needs `pg_config` on the PATH. Settings read secrets such as `APPLICATION_SECRET` from `.env` at the repo root.
- **Database**: Postgres runs on the developer's Mac at `localhost:5432` (credentials in `settings.py`). If you cannot reach it, run the tests that don't need a database (`SimpleTestCase`, e.g. `uv run manage.py test dst.tests.PlayPasswordTests`), and say which tests you could not run.
- **Tests**: `uv run manage.py test --keepdb`, which reuses the test database instead of rebuilding it from every migration. Drop `--keepdb` after editing, renaming or deleting an existing migration, or when the test database looks stale: it applies new migrations but doesn't undo changed ones. Back every backend change with tests in the app's `tests.py`. For view and admin tests, use `dst/test_utils.py`: `create_test_org()` sets up the `testserver` host the middleware needs, and `log_in_as()` sets a `PLAY_SESSION` cookie. `client.force_login()` does not work, because the middleware logs out users without that cookie.
- **Lint**: prek does all linting and formatting (ruff, djhtml, eslint, prettier) as a pre-commit hook; see [Linting](#linting).
- **Server**: see `django/Procfile`.

## Frontend

- Use the MUI wrappers in `react/components/` (exported from `react/components/index.js`), not raw `@mui/material` imports. Wrap new screens in `ThemeProvider` and `PageWrapper`.
- `react/custodia/js/` is the older HashRouter app for `/custodia/*` pages; change it only when working on Custodia screens.
- There are no frontend tests yet. When adding a feature, add Vitest + React Testing Library tests and an `npm test` script; until then, write down the manual checks you did.
- Develop with `npm run watch` (Vite on port 8082). `npm run build` is for CI and deploys.

## Linting

prek runs every linter and formatter (ruff, djhtml, eslint, prettier) before each commit, configured in `.pre-commit-config.yaml`. It is a prek workspace: `django/` and `react/` each have their own config, whose hooks run from that folder. From the repo root, install it once with `uv run --project django prek install` (the JS hooks need `npm install` in `react/`), and run it by hand with `uv run --project django prek run --all-files`. Formatters rewrite files; stage their changes and commit again. Leave no lint warnings.

## Dependencies, secrets and data

- Ask before adding Python packages, npm packages or system tools. The exception is an npm package a React change truly needs: add it to `react/package.json` and say why.
- Keep secrets (`APPLICATION_SECRET`, Rollbar tokens, `.env`) out of code, commits and logs.
- People data (addresses, birthdays, attendance, swipes) is sensitive: keep it out of logs and show it only to users with the right roles. Swipes and attendance overrides are regulatory records; never invent entries in production.
- Escape user content in Playwright-rendered PDFs (`dst/pdf_utils.py`).

## Agent skills

### Issue tracker

Issues are tracked in Linear (workspace `demschooltools`, team `DEM`) via the Linear connector. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: one `CONTEXT.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Before you finish

Run the backend tests and `uv run --project django prek run --all-files` (from the repo root), and list any checks you could not run. When a requirement is unclear or would break a rule above, ask.
