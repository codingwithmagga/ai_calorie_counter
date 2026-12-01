# Development

The current monorepo contains a placeholder Expo Router screen, a FastAPI health endpoint, a PostgreSQL Compose service, an empty Alembic environment and a backend test foundation. Authentication, user data and food integrations are not implemented.

Follow the [README](../README.md) to start the services and run checks. The Compose database is for local development only and persists in a Docker volume. `docker compose down -v` deletes that local data.

Backend dependencies are declared in `backend/pyproject.toml` and locked in `backend/uv.lock`; install with `uv sync` and run tools with `uv run`. Change a dependency with `uv add` or `uv remove` (or edit `pyproject.toml` and run `uv lock`) and commit the lockfile; CI uses `uv sync --locked` and fails when the lockfile is out of date. Type checking is `uv run mypy` (strict, for `app`, `tests` and `migrations/env.py`).

Run migrations from `backend` with `DATABASE_URL` set. Define future SQLAlchemy models using `app.database.Base`, import those models in `migrations/env.py` before autogenerating a revision, then review the generated migration before applying it. There are currently no application tables or migrations.

## Backend tests

Database tests use a separate database on the Compose PostgreSQL, never the development database:

```sh
docker compose up -d db
docker compose exec db psql -U nutrilog -c 'CREATE DATABASE nutrilog_test'   # once
export TEST_DATABASE_URL="postgresql+psycopg://nutrilog:localdev@localhost:5432/nutrilog_test"
cd backend
uv run pytest
```

- The database name must end in `_test`; otherwise the tests refuse to run, because a run drops and recreates the `public` schema.
- Tests that need the database **fail** with a clear message when `TEST_DATABASE_URL` is missing. They are never skipped, so CI cannot pass without them. Tests that need no database still run.
- The schema is migrated from empty with Alembic once per test session. Each test runs in a transaction that is rolled back (using savepoints, so the code under test may commit). The `db_session` fixture provides the session; `db_client` is a client for the real app with the `get_db` dependency overridden. There are no application tables yet, so isolation is proven with a table in a scratch schema.
- `tests/test_migrations.py` runs `alembic check` semantics (models against migrated schema) and shows with throwaway metadata that drift is detected. Create a migration whenever a model changes.
- `tests/identities.py` has two placeholder identities (`user_a`, `user_b` fixtures); issue #9 replaces them with real users.
- `tests/fakes/off.py` is a deterministic Open Food Facts fake based on `httpx2.MockTransport` (found, not found as 404 or status 0, 429, 503, timeout, malformed). An autouse fixture fails any test that tries a real HTTP request. The tests use `httpx2`, which Starlette's test client requires.

Generate the OpenAPI snapshot with `uv run python -m app.export_openapi` in `backend`, then run `npm run generate-api` in `mobile`. Commit both outputs; CI checks the snapshot and generated types. For a JavaScript bundle smoke build, run `npx expo export --platform android` in `mobile`; real device builds and distribution require the Expo/EAS tooling and platform configuration.

The scoped `minimatch` overrides in `mobile/package.json` address GHSA-g3hv-75wg-m249 in development tooling. Revisit them when upstream dependencies support a patched version; verify lint, generation and Expo export when changing them.

Use Node 22 (`.nvmrc`; Expo needs at least 22.13). If the local Node is older, run npm in a container with the repository root mounted, so that `../backend/openapi.json` resolves: `docker run --rm -u $(id -u):$(id -g) -e HOME=/tmp -v "$PWD":/work -w /work/mobile node:22 npm ci`. For `npm audit` findings, update only the affected package (for example `npm update cross-spawn`) and check that the lockfile diff is small; do not use `npm audit fix --force`.
