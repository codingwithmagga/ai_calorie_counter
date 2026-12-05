# Phase 1 plan: family MVP

This is an implementation plan, not a description of shipped functionality.
The [project specification](./PROJECT_SPEC.md) defines the product scope; the
[architecture overview](./architecture.md) describes the Phase 0 foundation.
Today there is only a placeholder mobile screen, a health endpoint, a local
PostgreSQL service, an empty Alembic environment and an OpenAPI type-generation
pipeline. No authentication, user data or food integration exists yet.

## Outcome and boundaries

The app is for permanent private use by one family on Android. Getting to a
usable app quickly takes priority over breadth. Most meals are home-cooked.

- **M1a, first usable version (steps 1–6):** a family member signs in on an
  Android phone, finds a basic food, logs it in a meal and sees daily totals.
- **M1, complete MVP (steps 7–10):** adds shared custom foods and recipes,
  barcode scanning, profile and goals, and a verified family beta.

Diary, profile and goals are private to each account. Custom foods and recipes
are shared between all accounts of the installation.

Outside this phase: iOS, store release, public registration, weight history,
water, favorites, full offline use and sync, statistics, AI recognition and
wearables. The MVP is online-only and must clearly report network failures
rather than pretending to save offline.

## Decisions

| Topic | Decision | Reason |
| --- | --- | --- |
| Platform | Expo, Android only | Family uses Android; Expo keeps iOS possible later |
| Distribution | APK by EAS internal distribution | No Play account needed |
| Updates | `expo-updates` for JS, styling and images; new APK for native changes | APKs do not update themselves; the app checks a minimum version |
| Accounts | Created by an operator command; no registration | Few known users |
| Sessions | Argon2 password hashes; opaque, hashed, revocable session tokens in PostgreSQL | Simpler than JWT plus refresh rotation, no external provider |
| Basic foods | BLS 4.0, imported locally, as the primary source | Covers unpackaged ingredients; CC BY 4.0 according to the [download page](https://www.blsdb.de/download) |
| Packaged foods | Open Food Facts (OFF) by barcode only, cached | OFF limits are per IP and shared by all users behind the backend |
| Sharing | Custom foods and recipes shared; everything else private | Several people eat the same meal |
| Further decisions | Login names, sessions, nutrition rules, diary date, errors, backups | Recorded in [decisions](./decisions.md) |
| Hosting | Docker Compose behind a reverse proxy on one rented server: Hetzner CPX02 (larger types were not available on 2026-12-01; to be enlarged later) | The server will also run other projects |
| Goals | Manual targets first, Mifflin–St Jeor as a suggestion | Usable earlier |

The server is a Hetzner CPX02 (x86, 1 vCPU, 1 GB RAM, 20 GB disk, Helsinki,
Ubuntu 26.04 LTS) with public IPv4 and IPv6, because larger types were not
available on 2026-12-01; it is to be enlarged later. NutriLog alone fits; further
projects need a bigger server first (see [deployment](./deployment.md)).

## Order, dependencies and estimates

Estimates are rough engineering hours including implementation, tests, review
and documentation, not calendar days. At 10–15 hours per week, 111–160 hours is
roughly 8–16 weeks; M1a (66–94 hours) is roughly 5–10 weeks.

| Step | Deliverable | Issue | Depends on | Estimate |
| --- | --- | --- | --- | --- |
| 1 | Decisions and test foundation | #16 | Phase 0 | 8–12 h |
| 2 | Walking skeleton: deployment, APK, updates | #17 | 1 | 6–10 h |
| 3 | Accounts and sessions | #9 | 2 | 8–12 h |
| 4 | BLS import and local search | #18 | 1, 3 | 10–14 h |
| 5 | Diary, snapshots and totals (backend) | #13 | 3, 4 | 18–24 h |
| 6 | Mobile search, logging and totals | #14 | 4, 5 | 16–22 h |
| | **M1a: first usable version** | | | **66–94 h** |
| 7a | Shared custom foods | #12 | 5, 6 | 10–14 h |
| 7b | Shared recipes | #19 | 7a | 12–18 h |
| 8 | OFF barcode lookup and scanning | #11 | 6, 7a | 10–14 h |
| 9 | Profile and goals | #10 | 5, 6 | 8–12 h |
| 10 | Security review and family beta | #15 | 1–9 | 5–8 h |
| | **M1: complete MVP** | | | **111–160 h** |

Each step ends with its own acceptance checks passing. Detailed scope and tests
live in the issues. A step never tests behavior that only a later step adds.

## Shared design and test rules

- **Identity:** derive the user from a validated session, never from a
  client-supplied `user_id`. Scope every private read and write to that user.
  A nonexistent resource and another user's private resource look the same.
- **Shared data:** custom foods and recipes are readable and editable by every
  signed-in user, never by anonymous callers. They must not reveal who logged
  what. Archive instead of deleting.
- **Snapshots:** diary entries keep their own nutrition basis. Changes to BLS,
  OFF, custom foods or recipes never change existing entries.
- **Deletion:** every step that adds user-owned data extends account deletion
  and its test in the same change. Shared foods and recipes stay; their creator
  reference is cleared.
- **Nutrition:** kcal and macros per 100 g or 100 ml. Unknown is not zero, and
  an incomplete total is shown as incomplete. Servings belong to a food.
- **Errors and logs:** stable error codes with safe messages; no tokens,
  passwords, health data or stack traces in logs or responses.
- **Contract:** for each API change, update tests, regenerate and commit
  `backend/openapi.json` and `mobile/src/api/schema.d.ts`, update consumers and
  run the checks in the [README](../README.md#checks-and-api-contract).
  Generated types do not validate responses at runtime.
- **Tests:** TDD where practical; migrated test PostgreSQL, two users and fake
  OFF responses; mobile component tests with mocked network and camera.
- **Operations:** HTTPS outside local development, reject unsafe production
  settings, never treat dropping production data as a rollback.

## Data model outline

Proposed shapes; final schemas are agreed in the issues.

- `users`, `sessions` (hashed token, expiry, revocation)
- `foods` (source BLS/OFF/custom, external ID, barcode, name, brand, basis unit,
  nutrients, provenance, nullable creator, archived), `food_servings`
- `recipes` and `recipe_items` (shared, nullable creator, archived)
- `diary_entries` (owner, date, meal, nullable food or recipe reference, amount,
  nutrition snapshot)
- `profiles` and `goals` (owner)

Source datasets remain distinguishable by `source`, with attribution each.

## Risks

| Risk | Consequence and mitigation | Where |
| --- | --- | --- |
| Android developer verification | Reported to expand worldwide from January 2027; may affect installing APKs from outside the store. Current rules and the hobbyist account are recorded in [decisions](./decisions.md#android-developer-verification-checked-2026-12-01). | #16, #15 |
| Self-managed host | Updates, firewall, backups and restore are our job. Back up to separate storage off the server (see [decisions](./decisions.md#secrets-and-backups)) and test a restore. | #17, #15 |
| OFF share-alike | Effect of ODbL on mixed data and corrected copies is unresolved. Keep sources separate and check terms before use. | #11 |
| BLS format and licence record | Checked on 2026-12-05: one XLSX sheet, values per 100 g, CC BY 4.0 on the download page and in the DOI record. A new release needs a new review (the importer pins the file's SHA-256). | #18 |
| Raw versus cooked weight | Wrong totals for rice, pasta and similar. Keep variants visible; use cooked weight in recipes. | #18, #19 |
| Native changes | Need a manually installed APK. Batch them and use the version check. | #17 |
| Lost signing key | Existing installs can no longer be updated. Back up the key. | #17 |

Record changes to these decisions here and in the specification. Do not mark
planned work as implemented until its acceptance checks pass.
