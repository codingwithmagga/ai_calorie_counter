# Architecture

This document describes the current Phase 0 implementation separately from
the target design. The [project specification](./PROJECT_SPEC.md) is the
planning baseline for product scope and future requirements; the
[development notes](./development.md) describe local commands, and the [Phase 1 decisions](./decisions.md) record decided and proposed rules for accounts, nutrition, dates and errors (not implemented yet).

## Implemented today

```text
Expo Router app                    HTTP client (not used by the screen)
  app/_layout.tsx -> app/index.tsx   createApiClient(baseUrl)
                                            |
                                            | may call API when used
                                            v
                                   FastAPI GET /health -> {"status": "ok"}

OpenAPI: FastAPI -> backend/openapi.json -> mobile/src/api/schema.d.ts
Local migrations: Alembic + DATABASE_URL -> PostgreSQL (Compose)
```

- **Mobile:** Expo Router renders a static placeholder screen. The
  `openapi-fetch` client accepts a caller-provided base URL and uses generated
  TypeScript types, but the screen does not instantiate it or call the API.
  Generated types do not validate response bodies at runtime.
- **Backend:** `app/main.py` defines the FastAPI application and its only
  application endpoint, `GET /health`, with a Pydantic response model. FastAPI
  exposes its interactive API documentation at `/docs`.
- **Persistence:** Compose provides a local PostgreSQL service, bound to
  `127.0.0.1`, with a named volume and development-only credentials. Alembic
  requires `DATABASE_URL` and uses `app.database.Base` metadata.
  `app.database.get_db` is a session dependency whose engine is created on first
  use, so importing the app needs no database. There are no application models
  or migration revisions; the health endpoint does not connect to or check the
  database.
- **Contract and checks:** `app.export_openapi` exports the FastAPI schema;
  `openapi-typescript` generates mobile types from the snapshot. Backend tests
  cover the health response and snapshot consistency, and the test foundation (migrated PostgreSQL, per-test isolation, migration drift check, fake Open Food Facts, strict type checking) described in the development notes. CI also checks generated
  mobile types, typechecking, lint, formatting and an Android bundle export.

## Current trust boundaries

The mobile app and any API caller are outside the backend trust boundary.
The health endpoint is public and returns only a fixed status; there is no
authentication, authorization, user data or server-side user isolation yet.
The generated types do not authenticate callers or validate network data.
Local HTTP and Compose credentials are for development, not a production
security configuration. No production transport, deployment or encryption
configuration is implemented here.

## Planned target and invariants

The following are requirements for future work, **not implemented features**:

```text
Mobile app -> HTTPS/JSON -> FastAPI -> PostgreSQL
                               |
                               -> Open Food Facts adapter and server cache
                               (BLS imported into PostgreSQL)
```

- Authenticate users and derive identity from validated credentials, never
  from a request body or another client-controlled user ID. Enforce ownership
  on the server for all reads and writes of user-owned records. Diary,
  profile and goals stay private. Custom foods and recipes are shared between
  all signed-in accounts of the installation and must not reveal who logged them.
- Store calorie and nutrient snapshots on diary entries. They must remain
  unchanged when the source food or recipe changes, preserving historical
  totals. Test both snapshot preservation and cross-user isolation.
- Use OpenAPI as the contract across backend and mobile. Validate untrusted
  input at boundaries, handle failures explicitly, and keep generated
  artifacts and consumers synchronized.
- Minimize health-adjacent data collection and logging. Plan HTTPS, appropriate
  encryption at rest, account deletion and export; do not commit secrets or
  real user data. Respect Open Food Facts and BLS attribution and licensing;
  re-check the BLS licence when importing it.
- Diary, local food search, shared foods and recipes, barcode scanning, profile
  and goals are planned for the MVP. Local SQLite caching and offline
  synchronization, statistics, AI recognition and wearables are later plans,
  not current capabilities.

## Open decisions

Platform (Expo, Android), authentication, food sources, sharing and hosting are
decided in the [Phase 1 plan](./PHASE_1_PLAN.md#decisions); the rules for
accounts, nutrition, dates, errors and backups are in
[decisions](./decisions.md); none of it is implemented yet. The effect of ODbL on mixed data, and name and branding remain
open.
