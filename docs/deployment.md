# Deployment

How NutriLog runs on one rented server and how a release reaches the phones.
Everything here was prepared and tested **locally** with throwaway containers
(Caddy with its own test certificate authority, ports above 10000). **It has not
been run on the real server**: no server, domain, Expo account or phone existed
when it was written. Treat each step as untested on the target until you have
done it once, and fix this document when reality differs.

Status labels follow [decisions](./decisions.md): the choices below are
**Proposed** unless that document says Decided.

```text
Internet --80/443--> Caddy (project "proxy") --network "proxy"--> backend (project "nutrilog")
                                                                      |
                                                       network "internal" (no internet)
                                                                      |
                                                                  PostgreSQL 17
```

- **Server:** Hetzner CX23 (x86, 2 vCPU, 4 GB RAM, 40 GB disk; CX33 was not
  available on 2026-12-01), public IPv4 and IPv6. It is shared with other
  projects, so every container has a memory limit (PostgreSQL 384 MB, backend
  192 MB with one worker, Caddy 96 MB) and PostgreSQL uses small buffers.
- **Layout on the server:** the repository in `/opt/nutrilog`; secrets in
  `/etc/nutrilog/` (root, mode 0600), never in git.
- **Three roles in PostgreSQL:** `postgres` (superuser: administration and
  backups only), `nutrilog_owner` (owns the tables; used only by the migration
  step) and `nutrilog_app` (what the running backend uses: read and write rows,
  no schema changes). A SQL-injection or code bug in the app therefore cannot
  drop or alter tables. The roles are created by `deploy/db/init/01-roles.sh`,
  which runs only when the data volume is created.
- **The backend** refuses to start with `APP_ENV=production` when
  `DATABASE_URL` is missing, uses the development password `localdev`, has no
  password, or when `APK_URL` is not https. It serves no `/docs`, `/redoc` or
  `/openapi.json` in production. The container runs as a non-root user with a
  read-only file system and no capabilities.
- **Client IP:** Caddy sets `X-Forwarded-For`. The backend accepts forwarding
  headers only from `FORWARDED_ALLOW_IPS`, the fixed address of Caddy on the
  `proxy` network (172.30.0.2). Direct requests cannot spoof it.

## What only the owner can do

In this order (details in the sections below):

1. Register `familie-schoos.de`; choose host names, for example
   `nutrilog.familie-schoos.de`.
2. Create the Hetzner CX23 with an SSH key, the Cloud Firewall and DNS records
   (A **and** AAAA).
3. Run the [server checklist](#server-setup-checklist), then the
   [first deployment](#first-deployment).
4. Choose the backup target, create the `age` key pair on your own computer and
   install the [backups](#backups). Do one [restore test](#restore).
5. Create the Expo account and project, run `eas init` and `eas update:configure`
   ([mobile release](#mobile-release)), put the real API URL into `eas.json`.
6. Build the APK, install it on a phone outside the home network, check the
   health screen, scan a barcode, publish a visible JS change and check that it
   arrives, raise `MIN_APP_VERSION` and check the outdated screen.
7. Export the Android signing key and store it in the password manager plus an
   offline copy; keep a copy of every released APK.
8. Re-check the Android developer verification sources listed in
   [decisions](./decisions.md#android-developer-verification-checked-2026-12-01).

## Server setup checklist

Do these once, in this order, as root or with sudo. Keep a second SSH session
open while you change SSH or firewall settings.

1. **Create the server** with your SSH public key and no root password. Choose
   Debian 13 or Ubuntu 24.04 LTS.
2. **Hetzner Cloud Firewall (outer layer).** Create a firewall and attach it to
   the server. Inbound rules, each for both `0.0.0.0/0` **and** `::/0` (IPv6
   needs its own entries): TCP 22, TCP 80, TCP 443, UDP 443. Everything else is
   dropped. UDP 443 is only for HTTP/3, which the proxy does not enable yet
   (see `deploy/proxy/Caddyfile`); opening it now does no harm. Do not use
   `ufw` as the only firewall: ports published by Docker bypass `ufw`, so a
   `ufw` rule does not protect a container port. The compose files publish only
   80 and 443 (proxy) and nothing for the database or the backend; check with
   `ss -tlnp` and `docker ps`.
3. **DNS.** For every host name create an **A** record with the server's IPv4
   and an **AAAA** record with its IPv6 address. A wrong AAAA record breaks
   certificate issuance, because Let's Encrypt prefers IPv6; check both with
   `dig +short A host` and `dig +short AAAA host` before the first start. Use a
   low TTL while testing.
4. **Users and SSH.** Create a normal user in the `sudo` group with your key.
   In `/etc/ssh/sshd_config.d/10-hardening.conf` set `PermitRootLogin no`,
   `PasswordAuthentication no`, `KbdInteractiveAuthentication no`; run
   `sshd -t`, then `systemctl reload ssh`, and log in again in a new session
   before closing the old one.
5. **Updates.** `apt update && apt full-upgrade`, reboot, then
   `apt install unattended-upgrades` and enable it
   (`dpkg-reconfigure -plow unattended-upgrades`). Docker images are not
   covered by this: see [updating](#update).
6. **Swap file** (4 GB RAM is shared; swap prevents the kernel killing
   PostgreSQL during a spike):
   ```sh
   fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
   echo '/swapfile none swap sw 0 0' >> /etc/fstab
   echo 'vm.swappiness=10' > /etc/sysctl.d/99-swap.conf && sysctl --system
   ```
7. **Disk (40 GB).** Limit the journal (`SystemMaxUse=200M` in
   `/etc/systemd/journald.conf.d/size.conf`). Container logs rotate by
   themselves (3 x 10 MB per container in the compose files). Look at
   `df -h` and `docker system df` now and then; remove old images with
   `docker image prune` (keep the previous backend tag for rollback).
   Backups are small (the staging copy holds at most about 11 files).
8. **Docker.** Install Docker Engine and the Compose plugin from Docker's apt
   repository (follow docs.docker.com for your distribution). Do not add other
   users to the `docker` group unless you accept that they are root.
9. **Time.** `timedatectl` should show the clock synchronised; certificates and
   backup names depend on it.
10. **Tools for backups:** `apt install age rsync` (and `rclone` if you use it).
11. **Create the shared network once** (the fixed range keeps Caddy at a known
    address; dynamic addresses come from the upper half, so they never collide):
    ```sh
    docker network create --subnet 172.30.0.0/24 --ip-range 172.30.0.128/25 proxy
    ```

## First deployment

```sh
git clone <repository> /opt/nutrilog && cd /opt/nutrilog
mkdir -p /etc/nutrilog && chmod 700 /etc/nutrilog
cp deploy/.env.example /etc/nutrilog/nutrilog.env
cp deploy/proxy/proxy.env.example /etc/nutrilog/proxy.env
chmod 600 /etc/nutrilog/*.env
```

Edit both files. Generate each password separately with `openssl rand -hex 24`.
Set `NUTRILOG_HOST` to the real name. Store the three database passwords in the
password manager. Then:

```sh
APP="docker compose -p nutrilog --env-file /etc/nutrilog/nutrilog.env -f /opt/nutrilog/deploy/compose.yaml"
PROXY="docker compose -p proxy --env-file /etc/nutrilog/proxy.env -f /opt/nutrilog/deploy/proxy/compose.yaml"

TAG=$(git rev-parse --short HEAD)
docker build -f deploy/backend.Dockerfile -t nutrilog-backend:$TAG backend
sed -i "s|^BACKEND_IMAGE=.*|BACKEND_IMAGE=nutrilog-backend:$TAG|" /etc/nutrilog/nutrilog.env

$APP up -d db                 # creates the roles and the empty database (first start only)
$APP run --rm migrate         # the migration step: runs as nutrilog_owner
$APP up -d backend
$PROXY up -d
curl -fsS https://<your-host>/health
curl -s -o /dev/null -w '%{http_code}\n' https://<your-host>/docs   # must print 404
```

Caddy obtains the certificate on the first request; watch it with
`$PROXY logs -f`. If DNS is not ready, Let's Encrypt rate limits apply to
repeated failures, so fix DNS first.

## Migrations

A migration is a deliberate deployment step, never something the application
does at start-up:

```sh
$APP run --rm migrate          # alembic upgrade head, as the owner role
$APP run --rm migrate alembic current
```

Order for a release with a migration: build the new image, take a
[backup](#backups) (run `backup.sh` by hand), run the migration, then start the
new backend. Write migrations so that the **previous** application version still
works on the new schema (add columns and tables first, remove old ones in a
later release). That is what makes a rollback possible without touching data.
There are no application tables yet, so today the step only prepares
`alembic_version`.

## Update

```sh
cd /opt/nutrilog && git pull
TAG=$(git rev-parse --short HEAD)
docker build -f deploy/backend.Dockerfile -t nutrilog-backend:$TAG backend
# remember the old value of BACKEND_IMAGE, then:
sed -i "s|^BACKEND_IMAGE=.*|BACKEND_IMAGE=nutrilog-backend:$TAG|" /etc/nutrilog/nutrilog.env
/opt/nutrilog/deploy/backup/backup.sh     # before any migration
$APP run --rm migrate
$APP up -d backend
curl -fsS https://<your-host>/health
```

Base images (Python, PostgreSQL, Caddy) are pinned. Raise a pin deliberately
now and then (read the release notes; for PostgreSQL stay on 17.x minor
updates), rebuild and restart; `unattended-upgrades` does not update containers.

## Rollback

1. Set `BACKEND_IMAGE` back to the previous tag and run `$APP up -d backend`.
   The old tags are still on the server (do not prune them right away).
2. **Do not drop or recreate the database or the volume.** If the migration was
   backward compatible (see [Migrations](#migrations)) the old code runs on the
   new schema. If it was not, restore the pre-release backup into an **empty
   new** database (see [Restore](#restore)), point the app at it by changing
   the `nutrilog` database name only after checking it, and keep the old
   database until you are sure.
3. Never run `alembic downgrade` in production without reading the downgrade
   script first; downgrades can destroy data.

## Backups

`deploy/backup/backup.sh` runs `pg_dump --format=custom` inside the database
container, encrypts the stream with `age` using the **public** key only, writes
it to a hidden partial file, renames it only after the whole pipeline succeeded
(`pipefail`; a dump that dies half way leaves no file), prunes to 7 daily +
4 weekly files, and mirrors the directory to the target. Any failure gives a
non-zero exit code. The private key never touches the server.

Setup:

1. On **your own computer** (not the server): `age-keygen -o nutrilog-backup.key`.
   Store the file in the password manager and an offline copy. Without it the
   backups cannot be read. Copy only the printed public key (`age1...`).
2. `cp deploy/backup/backup.env.example /etc/nutrilog/backup.env`, chmod 600, set
   `AGE_RECIPIENT`, `BACKUP_DIR` and `BACKUP_TARGET`.
3. **Target (open; not chosen yet).** Either `rsync:user@host:path/` (rsync over
   ssh, for example a Hetzner Storage Box; create a dedicated ssh key for root,
   set `RSYNC_SSH`) or `rclone:remote:path` (any object storage; run
   `rclone config` as root). A second provider avoids sharing account loss with
   the server; see [decisions](./decisions.md#secrets-and-backups). The `rsync`
   mirror deletes remote files that were pruned locally, so use a directory only
   for these backups. Only the rsync form was tested; the rclone branch is
   untested.
4. Install the timer:
   ```sh
   cp deploy/backup/nutrilog-backup.{service,timer} /etc/systemd/system/
   systemctl daemon-reload && systemctl enable --now nutrilog-backup.timer
   systemctl start nutrilog-backup.service && journalctl -u nutrilog-backup -e
   ```
   (A cron line `15 3 * * * root /opt/nutrilog/deploy/backup/backup.sh` works
   too.) Check `systemctl list-timers` and `systemctl status nutrilog-backup`
   regularly; there is no alerting yet. A failed run exits non-zero and shows as
   `failed` there. Also look at the newest file on the target now and then.
5. Provider server backups are a second layer, not a replacement.

`deploy/backup/test-roundtrip.sh` tests the scripts with a throwaway PostgreSQL
container (needs docker, `age`, `rsync`): encrypted file, restore with data
comparison, refusal of a non-empty database, wrong key, failing dump, retention.

## Restore

A backup counts only after a restore worked. `deploy/backup/restore.sh` restores
into an **empty** database and refuses any other (it counts relations in all user
schemas), decrypts completely before it touches the database, and uses
`--exit-on-error`:

```sh
# test restore into a scratch database (does not touch production):
$APP exec -T db psql -U postgres -c "CREATE DATABASE nutrilog_restoretest OWNER nutrilog_owner"
export COMPOSE_FILE=/opt/nutrilog/deploy/compose.yaml COMPOSE_ENV_FILE=/etc/nutrilog/nutrilog.env
AGE_IDENTITY=/path/to/nutrilog-backup.key deploy/backup/restore.sh /var/backups/nutrilog/<file>.dump.age nutrilog_restoretest
$APP exec -T db psql -U postgres -d nutrilog_restoretest -c "\dt"      # look at the data
$APP exec -T db psql -U postgres -c "DROP DATABASE nutrilog_restoretest"
```

Copy the key to the server only for this call and delete it afterwards.
Disaster recovery on a new server: do the checklist, `$APP up -d db` (creates the
empty `nutrilog` database), fetch a file from the target, run `restore.sh` with
the target database `nutrilog`, then `$APP up -d backend` and the proxy. Check
`alembic current` matches the code before starting the backend.

## Adding another project (for example n8n)

The proxy knows nothing about applications except the site files in
`deploy/proxy/sites/`. To add n8n:

1. Give n8n its **own** Compose project with its own private network, its own
   database container (or database and role) and its own env file with its own
   secrets. Nothing is shared with NutriLog except the `proxy` network, so a
   compromise or a mistake in one project does not reach the other project's
   data or credentials.
2. In the n8n compose file, attach **only the web service** to the external
   `proxy` network, with a unique alias such as `n8n-web`; keep its database on
   its private network only. Publish no ports.
3. Create `deploy/proxy/sites/n8n.caddy` (same shape as `nutrilog.caddy`) with
   `{$N8N_HOST} { reverse_proxy n8n-web:5678 }`. Add `N8N_HOST` to
   `/etc/nutrilog/proxy.env` and to the `environment:` of the `caddy` service in
   `deploy/proxy/compose.yaml`; add the A and AAAA records.
4. `$PROXY up -d` (recreates Caddy with the new variable; sites are read from the
   mounted directory). Check `$PROXY logs`.

Caddy at 172.30.0.2 is the only address NutriLog trusts for forwarding headers.
Every container on the `proxy` network can still reach the other proxied
services' ports, so put only web front ends there, never databases.

## Mobile release

What reaches the phone how:

| Change | How it arrives |
| --- | --- |
| JavaScript, styles, images | Over the air with `eas update` (no new APK) |
| Native code, permissions, new native module, Expo SDK upgrade, `app.json` fields that change the native project | New APK, installed by hand |

The runtime version policy is `fingerprint` (a hash of everything native). An
update is delivered only to installed apps with the same fingerprint, so a JS
update that needs a native change can never reach an APK that lacks it. The
alternative `appVersion` needs a manual bump on every native change and a
forgotten bump breaks the app; `fingerprint` removes that error. Cost: any
dependency change that touches native code changes the fingerprint and needs a
new APK, which is the correct outcome.

Configuration in the repository (`mobile/`):

- `app.json`: application ID `de.familieschoos.nutrilog` (decided), `version`
  (compared with `MIN_APP_VERSION` and shown in the app), `android.versionCode`,
  camera permission text. `expo-camera` asks for the permission only on the scan
  screen, and the audio permission is removed.
- `eas.json`: profiles `preview` and `production`, both `distribution: internal`
  with `buildType: apk`, update channels `preview` and `production`, and
  `EXPO_PUBLIC_API_URL` per profile. The URLs are placeholders
  (`*.example.invalid`): replace them with the real https host names before the
  first build. `appVersionSource` is `local`: the version code lives in
  `app.json`, is reviewed in git and no counter is hidden in the Expo account;
  bump `android.versionCode` by one for every APK you release (Android refuses
  to install an APK whose code is not higher than the installed one).

Owner steps (they contact Expo, so none was run):

1. Create an Expo account. In `mobile/`: `npx eas-cli login`, `npx eas-cli init`
   (creates the project and writes `extra.eas.projectId` into `app.json`),
   `npx eas-cli update:configure` (writes `updates.url` and, if missing, the
   `runtimeVersion` entry; keep the `fingerprint` policy). Commit the result.
   Without `updates.url` the app contains `expo-updates` but cannot fetch updates.
2. Edit the URLs in `eas.json`.
3. `npx eas-cli build --platform android --profile preview` for a test APK
   (it uses the preview channel), later
   `--profile production`. Download the APK from the build page.
4. **Signing key.** EAS creates and stores it on the first build. Export it
   (`npx eas-cli credentials`, Android, download keystore), put the keystore, its
   passwords and alias in the password manager, plus an offline copy. If the key
   is lost, installed apps cannot be updated and must be uninstalled first
   (their local data is lost). Do the export right after the first build.
5. **Keep every released APK** (for example in the same storage as the
   backups, or a private folder). Do not rely on the hosted link staying
   available. Upload the APK somewhere reachable by https and set `APK_URL`
   (and `MIN_APP_VERSION` when old versions must stop working) in
   `/etc/nutrilog/nutrilog.env`, then `$APP up -d backend`. `GET /app-info`
   shows the values at once.
6. **OTA update:** `EXPO_PUBLIC_API_URL=https://<your-host> npx eas-cli update
   --channel preview --message "..."`. The variable must be set for this
   command too: `EXPO_PUBLIC_*` values are compiled into the JavaScript bundle on
   your computer, and the `env` in `eas.json` only applies to builds. The app
   shows "App is not configured" for a missing or non-https URL instead of
   calling a wrong host.
7. Outdated check: set `MIN_APP_VERSION` above the installed app version
   (the version in `app.json`), restart the backend, open the app: it shows
   "Please install the new version" with the download button. If the check itself
   fails (server unreachable, bad answer) the app says so instead of claiming to
   be up to date.

HTTPS: release and preview builds accept only `https://` API URLs (checked in
`src/config.ts`) and Android's default cleartext restriction stays on (no
`usesCleartextTraffic`). For local development set
`EXPO_PUBLIC_API_URL=http://<laptop-ip>:8000` when starting Expo; plain http is
accepted only when running in development mode.

Android's developer verification may require registering the package name and
signing key before sideloaded updates keep working (2027 rollout, Germany date
not confirmed); see [decisions](./decisions.md#android-developer-verification-checked-2026-12-01).

## Testing locally

The same files can run on one machine without a real domain:

```sh
docker network create --subnet 172.30.0.0/24 --ip-range 172.30.0.128/25 nutrilog_test_proxy
# env files with PROXY_NETWORK=nutrilog_test_proxy; proxy.env additionally:
#   NUTRILOG_HOST=nutrilog.localhost HTTP_PORT=18080 HTTPS_PORT=18443 CADDYFILE=./Caddyfile.local
docker compose -p nutrilog_test --env-file test.env -f deploy/compose.yaml up -d
docker compose -p proxy_test --env-file proxy-test.env -f deploy/proxy/compose.yaml up -d
curl -k --resolve nutrilog.localhost:18443:127.0.0.1 https://nutrilog.localhost:18443/health
```

`Caddyfile.local` uses Caddy's private test CA instead of Let's Encrypt (`-k`
accepts it). Never use it on the server.
