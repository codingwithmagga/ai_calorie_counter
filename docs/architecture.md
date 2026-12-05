# Architecture

This document describes the current Phase 0 implementation separately from
the target design. The [project specification](./PROJECT_SPEC.md) is the
planning baseline for product scope and future requirements; the
[development notes](./development.md) describe local commands, and the [Phase 1 decisions](./decisions.md) record decided and proposed rules for accounts, nutrition, dates and errors (not implemented yet).

## Implemented today

```text
Expo Router app                    API client + Zod validation
  app/index.tsx (start screen) ----> GET /health, GET /app-info
  app/scan.tsx (expo-camera spike)         |
                                           v
                                   FastAPI (/health, /app-info, /auth/*,
                                            /foods/search, /data-sources,
                                            /diary, /diary/totals,
                                            /diary/entries)

OpenAPI: FastAPI -> backend/openapi.json -> mobile/src/api/schema.d.ts
Local migrations: Alembic + DATABASE_URL -> PostgreSQL (Compose)
```

- **Mobile:** the start screen calls `/health` and `/app-info` through the
  `openapi-fetch` client and validates both responses at runtime with Zod
  (`src/api`). It shows loading, ok, network error, timeout, HTTP error and
  malformed-response states, an "outdated" screen with the APK link when the
  app version is below `min_app_version`, and says so when the check itself
  fails. The UI texts are German (see [decisions](./decisions.md#app-language)). The base URL comes from `EXPO_PUBLIC_API_URL`; release builds accept
  https only. `app/scan.tsx` is a scanning spike (`expo-camera`, EAN-13/EAN-8/UPC,
  permission asked on that screen only). `expo-updates` is installed with the
  `fingerprint` runtime version policy; the update URL needs an Expo project and
  is not configured yet (see [deployment](./deployment.md#mobile-release)).
- **Backend:** `app/main.py` builds the FastAPI application from `app/settings.py`.
  Public endpoints: `GET /health`, `GET /app-info` (minimum app version and APK
  URL from settings) and `GET /data-sources` (attribution texts for imported
  food data). Sign-in, sessions and account deletion are under `/auth` and
  `/account` (#9). `GET /foods/search` (signed in) searches the `foods` table
  locally (`app/foods.py`, PostgreSQL `pg_trgm`; no external calls), with
  umlauts folded (`app/search_text.py`), typo tolerance and offset pagination.
  The private diary (#13, `app/diary.py`, `app/routes_diary.py`):
  `GET /diary` and `GET /diary/totals` for one calendar date, and
  `POST`/`PATCH`/`DELETE /diary/entries`. Each entry copies the food's name,
  source, basis unit and nutrients (the snapshot); amounts and totals are
  calculated from that copy, unrounded, with an `incomplete` flag per
  nutrient. Every query is scoped to the signed-in user; another user's entry
  answers `not_found`. Account deletion removes the user's entries. No mobile
  screen uses the diary yet (#14).
  `python -m app.import_bls` imports BLS 4.0 (`app/bls_import.py`, see
  [deployment](./deployment.md#food-data-bls)). API documentation is
  served in development only; with `APP_ENV=production` unsafe settings stop the
  start-up.
- **Persistence:** Compose provides a local PostgreSQL service, bound to
  `127.0.0.1`, with a named volume and development-only credentials. Alembic
  requires `DATABASE_URL` and uses `app.database.Base` metadata.
  `app.database.get_db` is a session dependency whose engine is created on first
  use, so importing the app needs no database. Tables: `users`, `sessions`,
  `login_failures`, `foods` (source `bls`/`off`/`custom`, unique per source and
  external ID, nutrients per 100 g or 100 ml, NULL when unknown, provenance as
  JSON), `food_servings` and `diary_entries` (owner, date, meal, nullable
  food reference with `ON DELETE SET NULL`, nutrient snapshot, amount and
  optional serving). The health endpoint does not connect to or check
  the database.
- **Contract and checks:** `app.export_openapi` exports the FastAPI schema;
  `openapi-typescript` generates mobile types from the snapshot. Backend tests
  cover the health response and snapshot consistency, and the test foundation (migrated PostgreSQL, per-test isolation, migration drift check, fake Open Food Facts, strict type checking) described in the development notes. CI also checks generated
  mobile types, typechecking, lint, formatting and an Android bundle export.

## Current trust boundaries

The mobile app and any API caller are outside the backend trust boundary.
The health, app-info and data-sources endpoints are public and return only a
fixed status, the configured version information and fixed attribution texts.
Food search requires a valid session. Food data is shared by all signed-in
users. Diary entries are private: identity comes only from the session and
every diary query and change is filtered by it.
The generated types do not authenticate callers or validate network data.
Local HTTP and the root `compose.yaml` credentials are for development only.
`deploy/` contains a production configuration (HTTPS through Caddy, separate
owner and application database roles, encrypted backups); it is prepared and
tested locally but **not yet running on a server** (see [deployment](./deployment.md)).
The client IP is taken from forwarding headers only when the request comes from
the proxy address.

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
  re-check the BLS licence when importing a new release (BLS 4.0 was checked on
  2026-12-05: CC BY 4.0, Max Rubner-Institut).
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
