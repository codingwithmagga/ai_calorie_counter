# Project specification: NutriLog (working title)

This is the planning baseline, not a description of completed features. Phase 1 decisions are recorded in the [Phase 1 plan](./PHASE_1_PLAN.md); other stack entries are recommendations. The developer is strong in C++, intermediate in Python, and has some React/TypeScript experience. Prefer pragmatic, well-documented standard tools suitable for a part-time project. Being usable quickly takes priority over breadth.

## Vision and scope

Build a calorie and nutrient tracker for everyday private use by one family. It is inspired by the functionality of Yazio, not its name, logo or visual design. Each family member has a separate account. Diary, profile and goals are never visible to another user; custom foods and recipes are shared between all accounts of the installation. Android is the target platform; iOS and browser use are not planned for now.

MVP: operator-created accounts, login and account deletion; daily diary with breakfast, lunch, dinner and snacks; local search of basic foods; calorie and macro totals per meal and day; shared user-created foods and simple recipes; barcode scanning; profile (height, weight, age, sex, activity and goal) and daily goals.

Later: weight history, water, favorites/recent foods, offline use, statistics, AI photo recognition and wearables. Out of scope: public registration, social features, sharing beyond the family installation, coaching, subscriptions and recreating Yazio's database.

## Food data strategy

- Use Open Food Facts (OFF) for packaged products by barcode; respect its terms, rate limits, ODbL and attribution requirements. Text search is local and does not call OFF.
- Use the Bundeslebensmittelschlüssel (BLS) 4.0 as the primary source for basic foods, imported locally. Its [download page](https://www.blsdb.de/download) states CC BY 4.0 with the Max Rubner-Institut named as publisher; re-check the licence when importing.
- Custom foods and recipes are shared within the installation and require sign-in. Cache retrieved OFF products server-side to reduce latency and API load; corrections create a custom food.
- Missing or incorrect nutrients, duplicates and inconsistent units are risks. Validate data, including calorie/macro plausibility, and support local corrections without changing historical diary snapshots.

## Recommended stack and alternatives

| Layer | Recommendation |
| --- | --- |
| Mobile | React Native, Expo, TypeScript and Expo Router |
| Scanner / local data | `expo-camera` / `expo-sqlite` (later, for offline use) |
| State and forms | TanStack Query for server state, React Hook Form and Zod for forms and validation; Zustand only if needed |
| Charts | `victory-native` or `react-native-gifted-charts` (not in Phase 1) |
| API / data | Python FastAPI, PostgreSQL, SQLAlchemy 2, Alembic |
| Authentication | Own FastAPI login: Argon2 password hashes and opaque, revocable database sessions; accounts created by an operator command |
| Isolation | Server-enforced `user_id` filtering for every private table; shared foods and recipes require a valid session |
| Hosting | Docker Compose behind a reverse proxy on one rented server shared with other projects: Hetzner CPX02 (larger types were not available on 2026-12-01; to be enlarged later) |
| Distribution / CI | EAS Build internal distribution (APK) with `expo-updates`; GitHub Actions for lint, tests and build |

Alternatives considered: Capacitor can reuse a web app but feels less native; Flutter requires learning Dart; Supabase reduces authentication code but adds an external provider and a second place for account deletion. Add libraries as needed rather than assuming all proposed tools are already installed.

## Architecture principles

Target: Expo app → HTTPS/JSON FastAPI backend → PostgreSQL; the backend searches imported BLS data locally and integrates OFF through an interchangeable adapter and server cache. Local SQLite is intended for caching and a later offline sync queue. The OpenAPI schema is the contract and the TypeScript client is generated from it.

```text
Expo app (local SQLite cache / future sync queue)
    -> HTTPS / JSON, generated OpenAPI client
FastAPI (auth, diary, foods, recipes, profile, BLS search, OFF adapter and cache)
    -> PostgreSQL
```

Derive user identity from a validated session, never a request body. Every query for private data must filter by that identity on the server. Account deletion must remove the user's data. These are future implementation requirements, not claims about the Phase 0 scaffold.

## Proposed data model

- `users`: id, login name, password hash, creation time.
- `sessions`: user_id, hashed token, expiry and revocation.
- `profiles`: user_id, birth date, sex, height, activity, goal, calorie and macro targets.
- `foods`: id, source (BLS/OFF/custom), external id, barcode, name, brand, kcal and macros per 100 g or 100 ml, provenance, archived flag and nullable creator.
- `food_servings`: food_id, label and amount in the food's basis unit.
- `recipes` / `recipe_items`: shared recipes with ingredients, cooked weight and/or portions, archived flag and nullable creator.
- `diary_entries`: user_id, date, meal enum, food or recipe, amount, serving unit and calorie/macro snapshots. Snapshots preserve history when source data changes.
- `weight_logs`: user_id, date and weight; `water_logs` are a later addition.

## Calculations

Users can enter targets directly. As a suggestion, use Mifflin–St Jeor for basal metabolic rate and multiply by activity factor for total daily energy expenditure. Apply a deficit or surplus according to the user's goal, with sensible bounds and a clear statement that the app is not medical advice. Provide editable default macro targets.

## Roadmap

### Phase 0: setup (approximately one week)

Monorepo, lint/format and CI; FastAPI, PostgreSQL via Compose and Alembic; Expo TypeScript app with Router; generate a TypeScript client from OpenAPI.

### Phase 1: family MVP (approximately 8–16 weeks)

Accounts and account deletion; deployment and APK distribution; BLS import and local search; diary CRUD and totals; shared custom foods and simple recipes; OFF barcode scanning; profile and goals; family beta on Android. **M1a:** family members can log basic foods and see daily totals. **M1:** they can also use recipes, scanning and goals. See the [Phase 1 plan](./PHASE_1_PLAN.md).

### Phase 2: expansion (approximately 4–8 weeks)

Favorites, recent foods, meal copying, weight charts, water, weekly/monthly statistics and local reminders. Nested recipes if needed. **M2:** everyday use without frustration, with food correction for data quality.

### Phase 3: robustness and polish

Offline-first SQLite and sync queue; JSON/CSV export; unit tests for calculations, API integration tests and selected E2E flows; monitoring and error logging.

### Phase 4: optional features

AI meal photo recognition, Health Connect, widgets, iOS and optional Expo Web.

## Quality, privacy and open decisions

Show clean architecture and API design, end-to-end types, authentication and isolation, external API caching/error handling, an offline strategy, tests, CI/CD, deployment and documentation including an architecture diagram and screenshots.

Collect health-adjacent data sparingly; keep user data on the chosen backend, use HTTPS and encryption at rest where possible, and plan deletion and export. Respect OFF and BLS licensing/attribution and avoid Yazio branding. The app must include a no-medical-advice notice.

Still to decide: ODbL effect on mixed data, final name and branding.
