# Deployment

How NutriLog runs on one rented server and how a release reaches the phones.
It was prepared and tested **locally** with throwaway containers (Caddy with
its own test certificate authority, ports above 10000) and then run once end to
end on the real server and a real Android phone on **2026-12-02**: server,
HTTPS, backups to the Storage Box, restore test, EAS build, APK download and
installation outside the home network, barcode scan, over-the-air update and
the outdated-version screen. Where a step still says "not verified", it was not
part of that run. Fix this document when reality differs.

Status labels follow [decisions](./decisions.md): the choices below are
**Proposed** unless that document says Decided.

```text
Internet --80/443--> Caddy (project "proxy") --network "proxy"--> backend (project "nutrilog")
                                                                      |
                                                       network "internal" (no internet)
                                                                      |
                                                                  PostgreSQL 17
```

- **Server:** Hetzner CPX02 (x86, 1 vCPU, 1 GB RAM, 20 GB disk, Helsinki; larger
  types were not available on 2026-12-01; to be enlarged later), Ubuntu 26.04
  LTS, public IPv4 and IPv6. **NutriLog alone fits; further projects such as n8n
  need a bigger server first** (see [Enlarging the server](#enlarging-the-server)).
  Every container has a memory limit (PostgreSQL 256 MB, backend 160 MB with one
  worker, Caddy 64 MB, together 480 MB, leaving about 500 MB for the OS, Docker,
  sshd and the page cache) and CPU limits that fit one vCPU (0.8 / 0.5 / 0.3).
  PostgreSQL uses small buffers (`shared_buffers` 32 MB, 15 connections).
  Measured locally with the limits in place (600 requests to `/health` and
  `/app-info`, the migration step and a backup run on an empty database):
  peak memory about 19 MiB PostgreSQL, 48 MiB backend, 14 MiB Caddy, no OOM kill,
  no restart. A real database with data will use more; watch `docker stats`.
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
  headers only from `FORWARDED_ALLOW_IPS`: the fixed IPv4 (172.30.0.2) and IPv6
  (`fd7a:6e75:7472::2`) addresses of Caddy on the `proxy` network. Direct
  requests cannot spoof it. The `proxy` network is **dual-stack** on purpose: if
  it were IPv4-only, IPv6 clients would reach Caddy through Docker's userland
  proxy and all appear with the Docker gateway address, which would put every
  IPv6 user into one bucket of the per-IP login limit. The backend listens on
  IPv6 only (`::`), reached by Caddy over the proxy network.

## What only the owner can do

In this order (details in the sections below). Steps 1 to 6 and the key export of step 7 were done on
2026-12-02; step 8 was re-checked the same day. Keep your own copy of each released APK (step 7).

1. Register `familie-schoos.de`; choose host names, for example
   `nutrilog.familie-schoos.de`.
2. Create the Hetzner CPX02 with an SSH key, the Cloud Firewall and DNS records
   (A **and** AAAA).
3. Run the [server checklist](#server-setup-checklist), then the
   [first deployment](#first-deployment).
4. Order the Hetzner Storage Box (backup target), create the `age` key pair on
   your own computer and install the [backups](#backups). Do one [restore test](#restore).
5. Create the Expo account and project, run `eas init` and `eas update:configure`
   ([mobile release](#mobile-release)), store the real API URL as the EAS
   environment variable `EXPO_PUBLIC_API_URL` (not in the repository).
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

1. **Create the server** with your SSH public key and no root password (Ubuntu
   26.04 LTS, as rented). Packages checked in public sources on 2026-12-01:
   Docker's apt repository has a `resolute` (Ubuntu 26.04) suite with `docker-ce`
   and `docker-compose-plugin`; Ubuntu's archive has `age` (1.2.1), `rsync` and
   `unattended-upgrades` for `resolute`. The scripts were tested with `age` 1.3.2;
   age 1.2.1 on the server is **unverified** (the options used exist in both
   versions). Checked on 2026-12-02 on the real server (Ubuntu 26.04.1 LTS,
   Docker 29.10): `age` 1.2.1 encrypts the backups and a restore with the
   owner's key worked.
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
4. **Users and SSH.** Create a normal user in the `sudo` group with your public
   key in `~/.ssh/authorized_keys`. The server has no passwords, so `sudo` needs
   either a password you set for that user (`passwd`) or a `NOPASSWD` rule in
   `/etc/sudoers.d/` (edit it with `visudo -f`). **Before disabling root login,
   open a second session as the new user and check both that the key login works
   and that `sudo -i` works.** Only then create
   `/etc/ssh/sshd_config.d/00-hardening.conf` with `PermitRootLogin no`,
   `PasswordAuthentication no`, `KbdInteractiveAuthentication no`. The file name
   matters: sshd reads the drop-ins in alphabetical order and the **first** value
   of an option wins, so a provider or cloud-init file such as
   `50-cloud-init.conf` that sets `PasswordAuthentication yes` would otherwise win
   over a later name. Check the effective values with `sshd -T | grep -E
   'permitrootlogin|passwordauthentication'`. Then `sshd -t` and apply with
   `systemctl restart ssh`. (On Ubuntu, sshd is socket-activated: `ssh.socket`
   listens and starts `ssh.service` on demand, so `systemctl reload ssh` can fail
   or do nothing when the service is not running; `restart` is correct and keeps
   existing sessions. Changing the port would need `ssh.socket` instead, which we
   do not do.) Test a fresh login again before closing the old session. If you
   lock yourself out, the Hetzner Cloud Console (web console of the server) gives
   access without SSH; fix the file there.
5. **Updates.** `apt update && apt full-upgrade`, reboot, then
   `apt install unattended-upgrades` and enable it
   (`dpkg-reconfigure -plow unattended-upgrades`). Docker images are not
   covered by this: see [updating](#update).
6. **Swap file: required** on this 1 GB server, and **before** the first
   `docker build` or `docker compose up` (the image build alone needs roughly
   200-300 MB; without swap the kernel's OOM killer may stop sshd or PostgreSQL):
   ```sh
   fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
   echo '/swapfile none swap sw 0 0' >> /etc/fstab
   echo 'vm.swappiness=10' > /etc/sysctl.d/99-swap.conf && sysctl --system
   ```
7. **Disk (20 GB; the swap file takes 2 of it, the OS and Docker about 6-8).**
   Limit the journal (`SystemMaxUse=100M` in
   `/etc/systemd/journald.conf.d/size.conf`). Container logs rotate by
   themselves (3 x 10 MB per container in the compose files). After every
   update run `docker image prune -f` and `docker builder prune -f` (dangling
   images and build cache, which otherwise grow by about 300 MB per build), and
   keep only the current and the previous `nutrilog-backend` tag
   (`docker image ls nutrilog-backend`; remove older tags with `docker rmi`).
   Check `df -h` and `docker system df` regularly; alarm yourself at 80 percent.
   Backups are small (the staging copy holds at most about 11 files).
8. **Docker.** Install Docker Engine and the Compose plugin from Docker's apt
   repository (follow docs.docker.com, Ubuntu instructions; the suite for 26.04 is
   `resolute`). Do not add other
   users to the `docker` group unless you accept that they are root.
9. **Time.** `timedatectl` should show the clock synchronised; certificates and
   backup names depend on it.
10. **Tools for backups:** `apt install age rsync` (and `rclone` if you use it).
    `rsync` must also exist on the Storage Box side; Hetzner provides it.
11. **Create the shared network once**, dual-stack (the fixed addresses keep Caddy
    at known IPv4 and IPv6 addresses; dynamic addresses come from the upper half
    of each range, so they never collide). This needs a current Docker Engine
    (tested with 29.5; IPv6 networks without daemon settings need Docker 28 or
    newer):
    ```sh
    docker network create --ipv6 \
      --subnet 172.30.0.0/24 --ip-range 172.30.0.128/25 \
      --subnet fd7a:6e75:7472::/64 --ip-range fd7a:6e75:7472:0:8000::/65 proxy
    ```
    `fd7a:6e75:7472::/64` is a private (ULA) range used only inside Docker; the
    server's public IPv6 address is not involved. If you must use other ranges,
    change `PROXY_IP`, `PROXY_IP6` (proxy.env) and `FORWARDED_ALLOW_IPS` to match.

## Enlarging the server

The CPX02 is meant to be enlarged before a second project (such as n8n) is added.
In the Hetzner console choose **Rescale** and select **"CPU and RAM only"**: the
disk stays at 20 GB, so you can still go back to the smaller type later (a
rescale that also enlarges the disk cannot be undone). Stay in the same CPU
architecture (x86, so another CPX or CX type, not Arm); the public IPv4 and IPv6
addresses stay. The server is powered off for a short time during the rescale:
take a [backup](#backups) first. Afterwards raise the limits in
`deploy/compose.yaml` and `deploy/proxy/compose.yaml` and apply them with
`$APP up -d` and `$PROXY up -d`:

| Setting | 1 GB (now) | 2 GB | 4 GB |
| --- | --- | --- | --- |
| PostgreSQL `mem_limit` / `shared_buffers` / `effective_cache_size` | 256m / 32MB / 96MB | 512m / 128MB / 512MB | 1g / 256MB / 1GB |
| `max_connections`, `work_mem` | 15, 2MB | 20, 4MB | 30, 8MB |
| backend `mem_limit` (more workers need about 50 MB each) | 160m | 256m | 384m (2 workers) |
| swap | 2 GB | 2 GB | 2 GB |

The values for 2 and 4 GB are rough starting points, not measured. Disk can only
be grown with a full rescale (which is not reversible); add a Hetzner volume
instead if you need space and want to keep the option to go back.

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

**Check the client IP on the server (not testable locally).** From a phone on
mobile data, preferably once with IPv4 and once with IPv6 (for example a phone
or computer on a network with IPv6 only on one family; `curl -4` and `curl -6`
from another machine also work), request `/health` and read the backend log:
`$APP logs backend | grep GET | tail`. Each request must show the real public
address of that client, not an address in 172.30.0.0/24 or `fd7a:6e75:7472::/64`.
If every IPv6 request shows an internal address, the `proxy` network is not
dual-stack or Docker is too old: fix that before building the login rate limit
(#9) on the client IP.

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


## Accounts

There is no registration. The operator manages accounts on the server; the
password is always prompted (hidden), never a command argument:

```sh
$APP exec -it backend python -m app.cli create-user NAME
$APP exec -it backend python -m app.cli reset-password NAME   # ends all sessions
$APP exec -it backend python -m app.cli delete-user NAME      # asks to type the name
```

Use `-it` so the prompts work. Login names are normalized (lower case); the
password needs at least 12 characters. A user can delete their own account in
the app (password required).

**Deleted accounts and backups:** deletion removes the data from the live
database at once, but it stays in existing backups until they are pruned (about
5 weeks, see [Backups](#backups)). Restoring an older backup brings a deleted
account back; delete it again afterwards.

## Food data (BLS)

Basic foods come from the Bundeslebensmittelschlüssel (BLS) 4.0 of the Max
Rubner-Institut (CC BY 4.0). The dataset is not in the repository; import it
once after the first deployment and again only for a new BLS release:

1. Download `BLS_4_0_2025_DE.zip` (about 14 MB) from
   <https://www.blsdb.de/download> and copy it to the server, for example to
   `/opt/nutrilog/data/`. Expected SHA-256:
   `12b7a6ba62807ec9b301eb276f897dc85f99b2292311618dec3749a12d984c91`.
2. Take a [backup](#backups) if the database already holds data, then run the
   import as a one-off container with the file mounted read-only. It uses the
   app role (it only inserts and updates rows):

   ```sh
   $APP run --rm --no-deps -v /opt/nutrilog/data/BLS_4_0_2025_DE.zip:/data/bls.zip:ro \
       backend python -m app.import_bls /data/bls.zip
   ```

The import takes about 20 seconds and about 130 MB of memory. It checks every
row first and writes nothing if any row is malformed; running it again changes
nothing ("0 new, 0 updated"). A file with another checksum is refused: check
its format and licence, then update `BLS_4_0_SHA256` in `app/bls_import.py`.
The app shows the attribution from `GET /data-sources`.

Check: `GET /foods/search?q=Apfel` (signed in) returns "Apfel roh" first.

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
(`pipefail`; a dump that dies half way leaves no file), prunes locally, uploads,
and then removes pruned files at the target. Any failure gives a non-zero exit
code. The private key never touches the server.

- **Retention counts days, not files:** the newest backup of each of the 7 most
  recent days, plus the newest backup of each of the 4 most recent other ISO
  weeks. Extra backups on one day (for example manual ones before a migration)
  never push older days out; only the newest of that day is kept.
- **The upload never deletes** (`rsync` without `--delete`, `rclone copy`), so a
  new or rebuilt server with an empty staging directory cannot wipe the older
  backups at the target. Remote deletion is limited to files this host pruned
  itself: their exact names (strict pattern `nutrilog-YYYYMMDDTHHMMSSZ.dump.age`)
  are queued in `BACKUP_DIR/pending-deletions.txt` and removed at the target after
  a successful upload. The queue is emptied only when the deletion succeeded; a
  failure gives a non-zero exit code and is retried on the next run.
- **Consequence on a rebuilt server:** files that an earlier server pruned
  locally, or that exist at the target from before, are not removed by the new
  server. Delete old remote backups by hand once they are older than the
  retention period; otherwise the promise that a deleted account disappears from
  backups after about 5 weeks ([decisions](./decisions.md#secrets-and-backups))
  does not hold for them.
- **A compromised server can still delete or overwrite remote backups** with the
  credentials stored on it. For protection against that, use a target with
  snapshots or an append-only mode (a Hetzner Storage Box has snapshots; object
  storage has versioning/object lock; rclone/ssh keys can be restricted to
  add-only), and keep the credentials on the server limited to that target.

Setup:

1. On **your own computer** (not the server): `age-keygen -o nutrilog-backup.key`.
   Store the file in the password manager and an offline copy. Without it the
   backups cannot be read. Copy only the printed public key (`age1...`).
2. `cp deploy/backup/backup.env.example /etc/nutrilog/backup.env`, chmod 600, set
   `AGE_RECIPIENT`, `BACKUP_DIR` and `BACKUP_TARGET`.
3. **Target: Hetzner Storage Box (decided by the owner, in use since 2026-12-02).**
   Checked in Hetzner's public documentation on 2026-12-01: the Storage Box
   offers rsync and SSH on **port 23** (activate "SSH support" in the settings
   first); only `/home` is writable and **relative paths** are recommended (use
   `nutrilog/`, never a leading `/`); public keys must be in OpenSSH format
   (not RFC4716); `rsync --delete` is documented; sub-accounts see only their own
   sub-directory; automatic snapshots can be enabled and are stored on the
   Storage Box itself (they count against its capacity). Recommended setup:
   1. Order the Storage Box and enable SSH support.
   2. Create a **sub-account** for NutriLog (own directory), not the main user.
   3. On the server, as root: `ssh-keygen -t ed25519 -f /root/.ssh/nutrilog_backup -N ''`;
      add the public key to the sub-account (Hetzner console); put the Storage
      Box's host key into `known_hosts` by `ssh-keyscan -p 23 <box host>` and
      **compare its fingerprint with the one in Hetzner's documentation** before
      trusting it.
   4. Enable **automatic snapshots**. A compromised server can delete the files
      it can reach, but not the snapshots (they are managed with the Hetzner
      account, not with the SSH key); this is the protection against that.
   5. Set `BACKUP_TARGET` and `RSYNC_SSH` as in `backup.env.example`; first test
      with `rsync -e "ssh -p 23 -i ..." --list-only uXXXXX-subN@uXXXXX.your-storagebox.de:`.
      **The path depends on the sub-account's home directory:** if you gave the
      sub-account a home directory (for example `nutrilog`), that directory is its
      root and the path stays **empty** (`...your-storagebox.de:`); a relative
      `nutrilog/` then points to a directory that does not exist. Only when the
      sub-account's home is the main account's root, use `nutrilog/`. The SSH
      option must be enabled on the **sub-account** itself, and its key is
      installed with `install-ssh-key` while logged in as the sub-account.
   The Storage Box shares the provider and the account with the server (account
   loss, billing problems), which the provider's server backups do as well; see
   [decisions](./decisions.md#secrets-and-backups). **Verified on 2026-12-02** against a real Storage Box: `rsync` over SSH on
   port 23 with the server's key, upload, and the exact delete command of the
   script (`--include=<name> --exclude='*' --delete`) removed only the named
   throw-away file; other backups and `.ssh` stayed. `rclone:remote:path`
   (any object storage; `rclone config` as root) remains possible. Use a
   directory only for these backups. Both forms are tested in
   `test-roundtrip.sh` against local paths (the rclone test needs `rclone`
   installed). Upload, selective deletion and a restore were tested on the real
   Storage Box and server on 2026-12-02.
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
container (needs docker, `age`, `rsync`, optionally `rclone`): encrypted file, restore with data
comparison, refusal of a non-empty database, wrong key, failing dump, day-based retention, no remote deletion from a fresh staging directory, deletion of pruned files, and retry of a failed deletion (for rsync and, if installed, rclone).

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

**Verified with real data on 2026-12-04** (after issue #9): a backup with one
user and one session was restored into a scratch database; row counts, a hash
over the password hashes, the Alembic revision (`c8d5b861dea7`), the indexes
and the cascade foreign key matched production. The key was copied to the
server only for the run and shredded afterwards; the scratch database was
dropped. When scripting these steps over `ssh ... bash -s`, give every command
that calls `docker` or `backup.sh` `</dev/null`, otherwise it swallows the rest
of the script from stdin.

Repeat this test whenever a step adds user-owned tables; it is part of the
acceptance of #13 (diary data) as well.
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

Caddy (172.30.0.2 and `fd7a:6e75:7472::2`) is the only address NutriLog trusts for forwarding headers.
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

- **Language:** the app's texts are German (informal "du"), decided in
  [decisions](./decisions.md#app-language); there is no i18n library yet.
- `app.json`: application ID `de.familieschoos.nutrilog` (decided), `version`
  (baked into the APK; the app compares this installed version, read with
  `expo-application`, with `MIN_APP_VERSION`. It deliberately does not use the
  version from an OTA update's manifest, which would let an old APK claim to be
  new. Where no native version exists, for example in development, the app says it
  cannot tell whether it is current), `android.versionCode`,
  camera permission text. `expo-camera` asks for the permission only on the scan
  screen, and the audio permission is removed.
- `eas.json`: profiles `preview` and `production`, both `distribution: internal`
  with `buildType: apk`, update channels `preview` and `production`, and the
  EAS environments `preview` and `production`. The API URL is **not** in the
  repository: it is the EAS environment variable `EXPO_PUBLIC_API_URL` of the
  project (`npx eas-cli env:create --environment preview --name
  EXPO_PUBLIC_API_URL --value https://<host> --visibility plaintext`, the same
  for `production`; list with `env:list`). `appVersionSource` is `local`: the version code lives in
  `app.json`, is reviewed in git and no counter is hidden in the Expo account;
  bump `android.versionCode` by one for every APK you release (Android refuses
  to install an APK whose code is not higher than the installed one).

The Expo project belongs to the organization `familie-schoos` (`owner` in
`app.json`, project ID in `extra.eas.projectId`, both created on 2026-12-02);
steps 1 to 3 below were done on 2026-12-02 (first preview build, version 0.1.0,
version code 1).

Owner steps (they contact Expo):

1. Create an Expo account. In `mobile/`: `npx eas-cli login`, `npx eas-cli init`
   (creates the project and writes `extra.eas.projectId` into `app.json`),
   `npx eas-cli update:configure` (writes `updates.url` and, if missing, the
   `runtimeVersion` entry; keep the `fingerprint` policy). Commit the result.
   Without `updates.url` the app contains `expo-updates` but cannot fetch updates.
2. Set `EXPO_PUBLIC_API_URL` as an EAS environment variable (see above).
3. `npx eas-cli build --platform android --profile preview` for a test APK
   (it uses the preview channel), later
   `--profile production`. Download the APK from the build page.
4. **Signing key.** EAS creates and stores it on the first build. Export it
   (`npx eas-cli credentials`, Android, download keystore), put the keystore, its
   passwords and alias in the password manager, plus an offline copy. If the key
   is lost, installed apps cannot be updated and must be uninstalled first
   (their local data is lost). Do the export right after the first build.
5. **Keep every released APK and serve it.** The proxy serves the directory
   `APK_DIR` (set in `/etc/nutrilog/proxy.env`, for example `/srv/nutrilog-apk`,
   created by root) read-only under `https://<host>/download/`, without a
   directory listing. Put a random part into each file name, because the name is
   the only protection and the APK contains the API address:
   ```sh
   # on your computer: download the APK from the Expo build page, then
   name="nutrilog-0.1.0-$(openssl rand -hex 8).apk"
   scp nutrilog.apk <user>@<server>:/tmp/"$name"
   # on the server
   sudo mv /tmp/"$name" /srv/nutrilog-apk/ && sudo chmod 644 /srv/nutrilog-apk/"$name"
   ```
   Then set `APK_URL=https://<host>/download/<name>` (and `MIN_APP_VERSION` when
   old versions must stop working) in `/etc/nutrilog/nutrilog.env` and run
   `$APP up -d backend`. `GET /app-info` shows the values at once. Keep old files
   there; that is also the copy of every released APK. The directory is not part
   of the database backup: copy it to a second place now and then (for example
   with `rsync` to the Storage Box, in a different directory than the backups).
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
signing key before sideloaded updates keep working (global rollout from
January 2027, no date for Germany stated). The package name is registered with a
limited distribution account since 2026-12-03; device authorization is still
open; see [decisions](./decisions.md#android-developer-verification-checked-2026-12-01).

## Testing locally

The same files can run on one machine without a real domain:

```sh
docker network create --ipv6 --subnet 172.30.0.0/24 --ip-range 172.30.0.128/25 \
  --subnet fd7a:6e75:7472::/64 --ip-range fd7a:6e75:7472:0:8000::/65 nutrilog_test_proxy
# env files with PROXY_NETWORK=nutrilog_test_proxy; proxy.env additionally:
#   NUTRILOG_HOST=nutrilog.localhost HTTP_PORT=18080 HTTPS_PORT=18443 CADDYFILE=./Caddyfile.local
docker compose -p nutrilog_test --env-file test.env -f deploy/compose.yaml up -d
docker compose -p proxy_test --env-file proxy-test.env -f deploy/proxy/compose.yaml up -d
curl -k --resolve nutrilog.localhost:18443:127.0.0.1 https://nutrilog.localhost:18443/health
```

`Caddyfile.local` uses Caddy's private test CA instead of Let's Encrypt (`-k`
accepts it). Never use it on the server.
