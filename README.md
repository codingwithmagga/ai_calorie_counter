# NutriLog

NutriLog is an Android-first calorie and nutrition tracker for one family with individual accounts. This repository currently contains a Phase 0 foundation, **not** the MVP. See the [architecture overview](docs/architecture.md) for implemented and planned boundaries, the [project specification](docs/PROJECT_SPEC.md) for scope and roadmap, the [Phase 1 plan](docs/PHASE_1_PLAN.md) for MVP milestones, and the [Phase 1 decisions](docs/decisions.md) for decided and proposed MVP rules.

## Prerequisites

Python 3.12, [uv](https://docs.astral.sh/uv/), Node.js 22 (see `.nvmrc`, at least 22.13), Docker Compose, and an Android emulator or device. Android is the target platform.

## Local development

From the repository root:

```sh
docker compose up -d
cd backend
uv sync
export DB_PASSWORD=localdev
export DATABASE_URL="postgresql+psycopg://nutrilog:${DB_PASSWORD}@localhost:5432/nutrilog"
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

The database credentials above are **local development only**. Never use them in production. The API is at `http://localhost:8000`, with interactive documentation at `/docs` and a health endpoint at `/health`.

In another terminal:

```sh
cd mobile
npm ci
npm start
```

Follow Expo's instructions to launch on a device or simulator. The start screen calls `/health` and `/app-info` (set `EXPO_PUBLIC_API_URL`, for example `http://<your-laptop-ip>:8000`; plain http works only in development builds) and links to a barcode scanning spike. It is not a diary yet.

## Checks and API contract

```sh
cd backend
export TEST_DATABASE_URL="postgresql+psycopg://nutrilog:localdev@localhost:5432/nutrilog_test"
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
uv run python -m app.export_openapi
cd ../mobile
npm run generate-api
npm run typecheck
npm run lint
npm run format:check
npm test
```

Regenerate and commit `backend/openapi.json` and `mobile/src/api/schema.d.ts` whenever the API changes. The mobile app uses `openapi-fetch` with these generated types. The tests need the separate `nutrilog_test` database described in the [development notes](docs/development.md#backend-tests), which also cover migrations and builds. Production deployment, backups and the Android release are in [deployment](docs/deployment.md).
