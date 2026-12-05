# Phase 1 decisions

This records the decisions behind issue #16. It is a planning document: nothing
here is implemented unless another document says so. Decisions already made in
the [Phase 1 plan](./PHASE_1_PLAN.md#decisions) (Expo on Android, APK
distribution, operator-created accounts with database sessions, BLS and Open
Food Facts, shared custom foods and recipes, Hetzner CPX02, because larger types were not
available on 2026-12-01 (to be enlarged later)) are not repeated or reopened.

Status labels used below:

- **Decided (2026-12-01):** confirmed by the owner.
- **Proposed:** chosen by the author while writing this document; the owner has
  not confirmed it. Anything not labelled Decided is Proposed.
- **Open:** cannot be decided yet; see [Open for the owner](#open-for-the-owner).

The system is a private tracker for one family. Where a rule trades safety
against simplicity, it is kept simple on purpose.

## Accounts, sessions and threat model

**Decided (2026-12-01)**

- Sign in with a short **login name**, not an email address.
- Minimum password length 12, no composition rules. Hashes use Argon2 (Phase 1
  plan).
- Session lifetime 90 days, sliding (each use extends it), with an absolute
  maximum of 1 year after sign-in.
- Login rate limit: 5 failed attempts per 15 minutes per account and 20 per IP
  address.

**Proposed**

- Names are compared case-insensitively and stored normalized (lower case,
  Unicode NFKC, surrounding spaces removed).
- For the rate limit, the client IP is taken only from the trusted reverse proxy; the
  backend must ignore client-supplied forwarding headers unless the request
  comes from that proxy.

**Proposed: threat model**

| Threat | Main mitigations |
| --- | --- |
| Stolen or lost phone | Sessions are revocable on the server; changing the password revokes all sessions; the token is kept in Android secure storage. A thief with an unlocked phone is out of scope. |
| Leaked database or backup | Passwords only as Argon2 hashes; session tokens only as hashes; backups are encrypted; no health data in logs. |
| Password guessing | 12-character minimum, rate limits above, identical error for an unknown name and a wrong password. |
| Access to another user's data (IDOR) | Identity comes from the session only; every private query is scoped to it; another user's resource answers like a missing one (`not_found`); two-user tests per resource. |
| Another project on the shared host is compromised | Separate Compose network and database user for this project; secrets are not shared between projects and not world-readable; the database port is not published on the public interface. Residual risk is accepted: a root-level compromise of the host exposes everything. |

Out of scope: nation-state attackers, a compromised phone OS, and denial of
service beyond the rate limits.

## Secrets and backups

**Proposed: secrets.** Production settings live in an env file on the server,
outside git, owned by and readable only by root. Containers receive them through
Compose. The application refuses unsafe production settings (default
passwords, missing HTTPS). Development credentials in `compose.yaml` are never
reused.

**Decided (2026-12-01): backups, retention.** 7 daily and 4 weekly backups. An
account that is deleted disappears from backups after at most about 5 weeks.
**Decided in principle:** two layers, (1) the hosting provider's automatic
server backups and (2) a nightly encrypted `pg_dump` copied server to server to
separate EU storage. **Decided (2026-12-01):** the target is a **Hetzner Storage
Box** (ordered), reached with rsync over SSH on port 23. It is a
different product from the server, but the same provider and account (see the
trade-off below). **Proposed:** a dedicated sub-account with its own SSH key
and its own directory, and automatic snapshots on the Storage Box (they protect
the backups if the server is compromised; snapshots consume storage space).
Details and what was not verified are in [deployment](./deployment.md#backups).

**Proposed: details.**

- The dump is encrypted before it leaves the server, with `age`; the server
  holds only the public key. The private key is kept outside the server, in the
  owner's password manager.
- This covers only the server database. The phones hold no primary data
  (online-only MVP), so nothing needs backing up on them.
- Trade-off: storage at the same provider and account is simple but shares
  account loss, billing problems and provider outages with the server. A second
  provider avoids that at the cost of a second account. The provider's server
  backups also contain deleted data until they expire; check that their
  retention is not longer than the 5-week promise.
- A backup is only real once a restore has been tested; #17 and #15 include a
  restore test.

## Hosting

Server choice is in the Phase 1 plan. The domain is registered and points to the server.

**Proposed:** TLS certificates are issued automatically by the reverse proxy
on the server (Let's Encrypt). The domain is needed for this.

## App language

**Decided (2026-12-01):** the app's user-visible language is German, informal
("du"): all UI texts, accessibility labels, screen titles and the camera
permission text. There is no i18n library for now. Code, comments and
documentation stay English. Server messages (the error `message` field) are not
shown to users yet; revisit when the app displays them.

## Android distribution

### Application ID and signing

**Decided (2026-12-01):** `de.familieschoos.nutrilog` (hyphens are not valid in
an Android application ID). The ID cannot be changed after the first install
without losing in-place updates. It is added to `mobile/app.json` in #17.

**Proposed:** EAS manages the signing key. After the first build the key is
exported and stored in the owner's password manager and an offline backup. If
the key is lost, installed apps cannot be updated, and Google's verification
FAQ says a lost key means the package cannot be registered.

### Android developer verification (checked 2026-12-01)

Confirmed in primary sources:

- Protections start on **2026-09-30** for apps installed from participating
  stores on certified devices with Android 8 or higher in Brazil, Indonesia,
  Singapore and Thailand. Google states it will expand verification globally
  for all apps on certified devices in **2027**.
  Sources: <https://developer.android.com/developer-verification> and
  <https://android-developers.googleblog.com/2026/06/android-developer-verification.html>
  (published 2026-06-18).
- **Re-checked 2026-12-02:** Google's post of 2026-11-19 (<https://developer.android.com/blog/posts/android-developer-verification-2027>)
  names **January 2027** as the start of the global rollout, over several
  months, and the FAQ (entries up to 2026-11-30) still says sideloading remains
  possible through the advanced flow or ADB. Neither page names a date for
  Germany or the EU.
- The FAQ (entry updated 2026-07-15) says that sideloading, or distributing
  through a store that is not on the participating list, is not covered by the
  September 2026 deadline, but recommends completing verification before the
  2027 global rollout.
  Source: <https://developer.android.com/developer-verification/guides/faq>.
- Verification registers a package name together with a signing key. ADB
  installs work without registration (same FAQ).
- **Advanced flow** for unverified apps (launched August 2026 according to the
  same pages): one-time setup by the user with developer mode, a check that
  nobody is coaching the user, a restart, a one-day wait and biometric or PIN
  confirmation; afterwards install is possible with a warning, enabled for 7 days
  or indefinitely. Unregistered apps can only be installed or updated while
  the advanced flow is enabled (or with ADB). Source: same FAQ.
- **Limited distribution account** for hobbyists: free, requires a Google
  account with 2-step verification and a linked Google payments profile (legal
  name and address), but no government ID. It registers package names and
  shares the app with devices that the end users explicitly authorize through a
  QR code or link handshake. Full distribution accounts cost 25 USD (FAQ, waived
  for limited accounts). Source:
  <https://developer.android.com/developer-verification/guides/limited-distribution>.

Not confirmed:

- **The enforcement date for Germany:** not stated in any source found; the
  global rollout starts in January 2027 and reaches countries over several
  months. Not confirmed.
- **The device limit:** the November 2026 post, the limited-distribution guide
  and the FAQ say **up to 50 devices**; the June 2026 blog post (20) is
  outdated. A family needs far fewer than 20 either way.
- Whether sideloaded APKs from EAS will need registration in Germany, and when,
  is therefore not confirmed.

**Done on 2026-12-03:** the package name `de.familieschoos.nutrilog` was
registered in the Android Developer Console with a **limited distribution
account** (hobbyist, no ID, no fee). The Packages page shows the status
**Registered**, bound to the SHA-256 fingerprint of the EAS signing key
(`8B:26:E9:0E:8A:0B:BC:A6:7D:78:FB:03:A8:9F:0F:51:6E:69:BE:81:28:CC:66:BF:0C:B5:FB:94:AF:C9:C3:21`;
a certificate fingerprint is public). No ownership proof was asked for (Google
describes one only for existing package names), and no confirmation email
arrived besides the address check. **Still open:** how devices are authorized
for the limited distribution (QR code or link handshake): Google's pages do not
describe the steps and the console showed no such screen yet. Re-check when
Google names a date for Germany; the advanced flow and ADB remain the fallbacks.
The signing key is now tied to the registration: if it is lost, the package
name cannot be moved to a new key by simply re-registering (not confirmed in
Google's pages), so keep the exported keystore safe.

## Nutrition

**Decided (2026-12-01):** kcal are displayed as whole numbers and macros with 1
decimal; unknown is never zero; at most 900 kcal per 100 g; any signed-in user
may add a serving to any food. Everything else in this section is **Proposed**.

### Units and conversion

- Energy in kcal; nutrients in g. Foods are stored per **100 g or 100 ml**, as
  the food's basis unit. There is no conversion between g and ml.
- 1 kcal = 4.184 kJ. If a source gives both, the kcal value is used; kJ is
  converted only when kcal is absent.
- Values are `Decimal` (database `numeric`), stored unrounded. Rounding is
  half-up (0.5 rounds away from zero) and only for display: kcal to whole
  numbers, macros (protein, fat, carbohydrate and the like) to 1 decimal. Totals
  are sums of unrounded values, rounded once at the end.
- **Unknown is `null`, never zero.** A total carries an `incomplete` flag per
  nutrient, true if any contributing entry has `null` for it. The total
  then covers only the known values (0 if none are known), and the app shows it
  as incomplete. *Proposed:* an empty day is complete with total 0.

### Imported data (BLS)

**Decided (2026-12-05)**, implemented in #18:

- BLS 4.0 gives values per 100 g, so every BLS food has the basis unit g, also
  drinks.
- `-` (no data) is stored as unknown (NULL). Trace values (`TR`) and values
  below the limit of detection or quantification (`<LOD`, `<LOQ`) are stored
  as 0; the marker is kept in the food's provenance. An empty cell counts as
  `-`.
- The dataset is **not committed**. The operator downloads the ZIP and runs the
  import command; the importer only accepts the file whose SHA-256 it pins, so
  a new BLS release is reviewed (format and licence) before it is imported.
- Foods are matched by BLS code on re-import and updated in place; foods
  missing from a new file are reported and kept.

### Plausibility checks

Applied when a food is created or edited, to custom foods and imported data
alike.

- Negative values are rejected.
- kcal per 100: 0 to 900 inclusive.
- Each macro per 100: 0 to 100 g inclusive; protein, fat and carbohydrate
  together at most 100 g per 100 g. *Proposed tolerance:* 100.5, because source
  data is rounded.
- *Proposed:* for foods per 100 ml, limits are raised to 150 for each macro
  and for the sum, because dense liquids (syrups) weigh more than 100 g per 100 ml.
  Revisit at the first false rejection.
- Atwater check, a **warning only**, never a rejection: 4 x protein +
  4 x carbohydrate + 9 x fat is compared with kcal. Warn if they differ by more
  than 25 percent of the stated kcal. Fibre, alcohol and polyols legitimately cause a mismatch. Skipped when any
  of the three macros is unknown. *Proposed:* also require a difference of at
  least 10 kcal to avoid warnings for near-zero foods.

### Servings

A serving (for example "slice, 25 g") belongs to a food and states its amount in
the food's basis unit. Any signed-in user may add a serving to any food. The amount
must be greater than 0.

### Test vectors

Each result below can be checked by hand. They are to be used as written in
the first tests of the nutrition code.

| Case | Input | Result |
| --- | --- | --- |
| Round kcal | 0.5 / 1.5 / 2.5 / 2.4999 / 0 | 1 / 2 / 3 / 2 / 0 |
| Round macro | 0.05 / 0.04 / 12.25 / 12.249 | 0.1 / 0.0 / 12.3 / 12.2 |
| kJ to kcal | 4.184 kJ; 2092 kJ; 1000 kJ; 100 kJ | 1 kcal; 500 kcal; 239.0057... displayed 239; 23.9006... displayed 24 |
| Both given | 1000 kJ and 250 kcal | 250 kcal |
| Portion | 150 g at 380 kcal/100 g | 570 kcal |
| Portion, half | 33 g at 250 kcal/100 g | 82.5 stored, displayed 83 |
| Portion, macro | 30 g at 7.5 g protein/100 g | 2.25 stored, displayed 2.3 |
| Serving | 2 x "slice, 25 g" at 200 kcal/100 g | 50 g, 100 kcal |
| Unrounded sum | three entries of 0.4 kcal | total 1.2, displayed 1 (not 0) |
| Unrounded sum, half | two entries of 0.5 kcal | total 1.0, displayed 1 (not 2) |
| Incomplete | entries 100 kcal, 200 kcal and unknown | total 300, incomplete |
| Incomplete, all unknown | one entry with unknown kcal | total 0, incomplete |
| Plausibility | kcal 900 / 901 / -1 | accepted / rejected / rejected |
| Plausibility | macros 40 + 40 + 20 / 40 + 40 + 20.5 / 40 + 40 + 21 | accepted / accepted (tolerance) / rejected |
| Atwater | protein 10, carbs 10, fat 10 (170 kcal by Atwater) with kcal 170 / 200 / 120 / 300 | no warning / no warning (30 of 200 = 15 percent) / warning (50 of 120 = 41.7 percent) / warning (130 of 300 = 43.3 percent) |
| Atwater, unknown | protein 10, fat unknown, kcal 500 | no check |

## Diary date

**Decided (2026-12-01).** The client sends the local calendar date
(`YYYY-MM-DD`) of the meal. The server does no time-zone conversion and stores the
date as given.

- 23:30 on 2026-03-10 in Europe/Berlin: the client sends `2026-03-10`. A server
  converting to UTC would say 22:30 on the same day here, but a meal at 00:30 would become
  the previous day; sending the local date avoids this.
- Daylight saving change (2026-03-29 in Germany): days of 23 or 25 hours do not
  matter, because only the calendar date is stored.
- Travel: a meal in New York at 22:00 on 2026-06-01 is stored as `2026-06-01`
  even if the phone later switches time zone; it is not moved afterwards.
- A date up to **1 day in the future** relative to the current UTC date is
  accepted. The earliest time zone is UTC+14; when UTC is still 2026-06-01 the
  local date there is already 2026-06-02. Anything later is `date_out_of_range`.
  Past dates are accepted without limit (*proposed*; only a valid calendar date
  is required).

## Diary API

**Proposed (2026-12-05), implemented in #13.** Chosen while building the
backend; the owner has not confirmed it.

- Meals are `breakfast`, `lunch`, `dinner` and `snack`, always listed in that
  order.
- A portion is either `{"kind": "amount", "amount", "unit"}` with the food's
  basis unit (another unit is a `validation_error` on `portion.unit`; g and ml
  are never converted), or `{"kind": "serving", "serving_id", "count"}`. The
  entry stores the eaten amount in the basis unit and, for a serving, its
  label, amount and count. Limits: amount above 0 up to 10000, count above 0
  up to 100, both with at most 2 decimals.
- The entry copies name, source, basis unit and the eight nutrients per 100.
  A new portion is calculated from that copy. Choosing a food in `PATCH` (also
  the same one) takes a new copy and needs a portion. When the food is removed
  the entry keeps its copy and its `food_id` becomes null.
- Amounts, entry nutrients and totals are sent unrounded; the app rounds for
  display (kcal whole, macros 1 decimal, half-up).
- **Retries:** the client may choose the entry ID (`id` in `POST`). Repeating
  the request with the same ID returns the existing entry with status 200
  instead of creating a duplicate. An ID used by another user's entry is a
  `conflict` (409).
- An unknown `food_id` or `serving_id` in a request body is a
  `validation_error` on that field; an entry ID in the path that is missing or
  belongs to another user is `not_found`.

## Goals

**Decided (2026-12-01).** Manual daily calorie targets between 800 and 6000 kcal
are accepted.

**Proposed wording.** Calculated values (Mifflin-St Jeor) are labelled "Estimate, not
medical advice" in the app, as are all goal screens. The app does not give
medical advice and does not promote fast weight loss.

## API contract

**Proposed.** Every error response has this form:

```json
{"error": {"code": "validation_error", "message": "Human-readable, safe text", "fields": [...]}}
```

`code` is stable and machine-readable; `message` is for display and may change;
`fields` is optional. Messages never contain tokens, passwords, health data
or stack traces. *Proposed:* each item in `fields` is
`{"field": "name", "code": "too_short"}`, with `field` as a request path.

*Proposed* initial codes, with HTTP status:

| Code | Status | Meaning |
| --- | --- | --- |
| `validation_error` | 422 | Request body, query or path is invalid |
| `invalid_credentials` | 401 | Unknown login name or wrong password |
| `unauthenticated` | 401 | Missing, expired or revoked session |
| `rate_limited` | 429 | Too many attempts; may carry `Retry-After` |
| `not_found` | 404 | Missing, or private to another user |
| `conflict` | 409 | Duplicate or stale update |
| `implausible_nutrition` | 422 | A plausibility rule rejected the values |
| `date_out_of_range` | 422 | Diary date too far in the future |
| `upstream_unavailable` | 503 | Open Food Facts failed, timed out or was rate limited |
| `client_outdated` | 426 | The app is below the minimum supported version |
| `internal_error` | 500 | Unexpected failure |

Warnings (such as the Atwater mismatch) are part of a successful response, not
errors.

**Proposed: runtime validation.** The app validates API responses at
the client boundary at runtime; generated types alone do not do this. The
planned library is Zod (the specification already lists it). The dependency is
**not added now**; the first consumer adds it.

## Open for the owner

- **Domain:** `familie-schoos.de` is registered. Proposed: one subdomain per
  project.
- **Storage Box:** ordered; create the
  sub-account and SSH key and enable snapshots as described in
  [deployment](./deployment.md#backups).
- **Android verification:** whether to use the limited distribution account
  (proposed), the device limit (20 or 50) and the date for Germany remain not
  confirmed.
- **Proposed items to confirm:** name normalization, remaining nutrition rules, error
  format, runtime validation, threat model, secrets handling, `age`, TLS,
  signing key handling, plausibility details marked Proposed, error `fields`
  and the code list.
- **Required status checks in the `main` ruleset** can only be set by the
  repository owner.
