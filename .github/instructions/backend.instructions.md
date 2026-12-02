---
description: "Use when changing the FastAPI backend, Python tests, database models, migrations, or OpenAPI contract."
applyTo: "backend/**"
---

# Backend guidance

- Follow the existing Python, FastAPI, Pydantic, SQLAlchemy and Alembic
  patterns. Validate requests and define explicit response schemas; keep
  failures visible and avoid broad catches or silent fallbacks.
- For future private resources, derive identity from validated authentication
  and enforce ownership in server-side queries and mutations. Custom foods and
  recipes are shared with signed-in users. Test access by another user and
  account deletion; neither auth nor user-owned data exists yet.
- When diary entries are implemented, persist immutable calorie and nutrient
  snapshots and test that later food edits do not rewrite history.
- Follow [development notes](../../docs/development.md) for `DATABASE_URL`,
  `TEST_DATABASE_URL`, model registration, migration review and OpenAPI
  generation. There are no application models or migrations yet. Product rules
  (nutrition, dates, errors, sessions) are in [decisions](../../docs/decisions.md).
- Dependencies live in `backend/pyproject.toml` and `uv.lock`; commit lockfile
  changes. Database tests must fail, not skip, without `TEST_DATABASE_URL`.
- From `backend/`, run `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run mypy` and `uv run pytest` for relevant changes. For API changes also
  regenerate both contract files and run the mobile checks in the
  [README](../../README.md#checks-and-api-contract); test affected endpoints
  and consumers.
- Settings come from `app/settings.py`; production must refuse unsafe values (test it). Deployment files are in `deploy/` and described in
  [deployment](../../docs/deployment.md); keep them in sync with the settings.
- Update relevant documentation and instructions whenever behavior, commands,
  or architecture changes.
