#!/usr/bin/env bash
# Round-trip test for backup.sh and restore.sh with throwaway containers.
# Needs: docker, age, age-keygen, rsync. Touches nothing but its own container
# (name below), its temp directory and its own test databases.
#   deploy/backup/test-roundtrip.sh
set -Eeuo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INIT="$HERE/../db/init/01-roles.sh"
NAME="${TEST_CONTAINER:-nutrilog_backuptest_db}"
IMAGE="postgres:17.12"
WORK="$(mktemp -d)"
export DB_EXEC="docker exec -i $NAME"

cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; rm -rf "$WORK"; }
trap cleanup EXIT

pass() { printf 'ok   %s\n' "$1"; }
die() { printf 'FAIL %s\n' "$1" >&2; exit 1; }
expect_fail() { # description, command...
    local d="$1"; shift
    if "$@" >"$WORK/out" 2>&1; then cat "$WORK/out" >&2; die "$d (command succeeded)"; fi
    pass "$d"
}
expect_fail_msg() { # description, expected message, command...
    local d="$1" m="$2"; shift 2
    if "$@" >"$WORK/out" 2>&1; then cat "$WORK/out" >&2; die "$d (command succeeded)"; fi
    grep -q -- "$m" "$WORK/out" || { cat "$WORK/out" >&2; die "$d (failed, but not with '$m')"; }
    pass "$d"
}
psql_su() { docker exec -i "$NAME" psql -v ON_ERROR_STOP=1 --no-psqlrc -tA -U postgres "$@"; }

docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --name "$NAME" \
    -e POSTGRES_PASSWORD=su-test -e DB_OWNER_PASSWORD=owner-test -e DB_APP_PASSWORD=app-test \
    -v "$INIT:/docker-entrypoint-initdb.d/01-roles.sh:ro" "$IMAGE" >/dev/null
for _ in $(seq 60); do
    docker exec "$NAME" pg_isready -h 127.0.0.1 -U postgres -d nutrilog >/dev/null 2>&1 && break
    sleep 1
done
docker exec "$NAME" pg_isready -h 127.0.0.1 -U postgres -d nutrilog >/dev/null || die "database did not start"

# Sample data created as the owner role, like a migration would.
docker exec -i -e PGPASSWORD=owner-test "$NAME" psql -h 127.0.0.1 -v ON_ERROR_STOP=1 -U nutrilog_owner -d nutrilog >/dev/null <<'SQL'
CREATE TABLE food (id serial PRIMARY KEY, name text NOT NULL, kcal numeric(7,2));
INSERT INTO food (name, kcal) VALUES ('Äpfel', 52), ('Brot', 250.5), ('unknown', NULL);
SQL
src_sum="$(psql_su -d nutrilog -c "SELECT md5(string_agg(f::text, '|' ORDER BY id)) FROM food f")"
[[ -n "$src_sum" ]] || die "no source checksum"

age-keygen -o "$WORK/key.txt" 2>/dev/null
RECIPIENT="$(grep -o 'age1[a-z0-9]*' "$WORK/key.txt" | head -1)"
age-keygen -o "$WORK/otherkey.txt" 2>/dev/null
export BACKUP_ENV_FILE=/nonexistent AGE_RECIPIENT="$RECIPIENT" BACKUP_DIR="$WORK/staging" \
    BACKUP_TARGET="rsync:$WORK/remote/" AGE_IDENTITY="$WORK/key.txt"
mkdir -p "$WORK/remote"

# Backup
"$HERE/backup.sh" 2>"$WORK/log" || { cat "$WORK/log" >&2; die "backup failed"; }
file="$(find "$WORK/staging" -name 'nutrilog-*.dump.age')"
[[ -n "$file" ]] || die "no backup file"
pass "backup written"
[[ "$(basename "$file")" == "$(ls "$WORK/remote")" ]] || die "target does not hold the backup"
pass "backup copied to target"
if head -c 5 "$file" | grep -q PGDMP; then die "backup is not encrypted"; fi
if grep -q 'Äpfel' "$file"; then die "plaintext found in backup"; fi
pass "backup is encrypted"

# Restore into an empty database; compare data
psql_su -d postgres -c "CREATE DATABASE restore_test OWNER nutrilog_owner" >/dev/null
"$HERE/restore.sh" "$file" restore_test 2>"$WORK/log" || { cat "$WORK/log" >&2; die "restore failed"; }
dst_sum="$(psql_su -d restore_test -c "SELECT md5(string_agg(f::text, '|' ORDER BY id)) FROM food f")"
[[ "$src_sum" == "$dst_sum" ]] || die "restored data differs ($src_sum vs $dst_sum)"
pass "restored data identical"
owner="$(psql_su -d restore_test -c "SELECT tableowner FROM pg_tables WHERE tablename='food'")"
[[ "$owner" == nutrilog_owner ]] || die "restored table owner is $owner"
pass "restored objects belong to the owner role"

# Guards
expect_fail_msg "restore refuses a non-empty database" "is not empty" "$HERE/restore.sh" "$file" restore_test
expect_fail_msg "restore refuses the (non-empty) source database" "is not empty" "$HERE/restore.sh" "$file" nutrilog
psql_su -d postgres -c "CREATE DATABASE restore_wrongkey OWNER nutrilog_owner" >/dev/null
expect_fail_msg "wrong key fails" "decryption failed" env AGE_IDENTITY="$WORK/otherkey.txt" "$HERE/restore.sh" "$file" restore_wrongkey
[[ "$(psql_su -d restore_wrongkey -c "SELECT count(*) FROM pg_tables WHERE schemaname='public'")" == 0 ]] \
    || die "wrong-key attempt changed the database"
pass "wrong key left the database empty"
expect_fail_msg "unsafe database name is refused" "unsafe database name" "$HERE/restore.sh" "$file" 'x; DROP DATABASE nutrilog'
expect_fail_msg "missing database fails" "cannot connect" "$HERE/restore.sh" "$file" does_not_exist

# Failure modes of the backup
before="$(ls -A "$WORK/staging" | sort)"
expect_fail "failed pg_dump gives non-zero" env DB_NAME=does_not_exist "$HERE/backup.sh"
[[ "$(ls -A "$WORK/staging" | sort)" == "$before" ]] || die "failed backup left a file behind"
pass "failed pg_dump left no file (not even a partial one)"
# A dump that dies half way after writing plenty of data: only pipefail catches it.
printf '#!/bin/sh\nhead -c 20000 /dev/urandom\nexit 1\n' > "$WORK/flaky.sh"; chmod +x "$WORK/flaky.sh"
expect_fail "dump that fails after output gives non-zero" env DB_EXEC="$WORK/flaky.sh" "$HERE/backup.sh"
[[ "$(ls -A "$WORK/staging" | sort)" == "$before" ]] || die "half-written dump left a file behind"
pass "half-written dump left no file"
expect_fail "unreachable database container gives non-zero" env DB_EXEC="docker exec -i no_such_container" "$HERE/backup.sh"
expect_fail "bad recipient is refused" env AGE_RECIPIENT=nonsense "$HERE/backup.sh"
expect_fail "failing target gives non-zero" env BACKUP_TARGET="rsync:/proc/nonexistent/x/" "$HERE/backup.sh"
expect_fail "unknown target type is refused" env BACKUP_TARGET="ftp:x" "$HERE/backup.sh"
if ls -A "$WORK/staging" | grep -q '^\.nutrilog-'; then die "partial file left behind"; fi

# --- Retention and remote deletion (run once per target type) ---------------
mkfake() { # dir, days-ago, [hour]
    local stamp
    stamp="$(date -u -d "-$2 days" +%Y%m%d)T${3:-03}1500Z"
    head -c 400 /dev/zero > "$1/nutrilog-$stamp.dump.age"
}
files_in() { find "$1" -maxdepth 1 -name 'nutrilog-*.dump.age' -printf '%f\n' | sort; }

target_tests() { # label, target-prefix (rsync: or rclone:), staging dir name
    local label="$1" prefix="$2" st="$WORK/st_$1" rem="$WORK/rem_$1"
    mkdir -p "$rem" "$st"
    export BACKUP_DIR="$st" BACKUP_TARGET="$prefix$rem/"
    [[ "$prefix" == rclone:* ]] && BACKUP_TARGET="$prefix$rem"

    # (1) A fresh staging directory (rebuilt server) must never delete old remote files.
    for d in 100 90 80 70 60; do mkfake "$rem" "$d"; done
    printf 'foreign' > "$rem/other-project.txt"
    "$HERE/backup.sh" 2>"$WORK/log" || { cat "$WORK/log" >&2; die "[$label] backup on fresh staging failed"; }
    [[ "$(files_in "$rem" | wc -l)" == 6 ]] || die "[$label] old remote backups were deleted by a fresh server ($(files_in "$rem" | wc -l) left)"
    [[ -f "$rem/other-project.txt" ]] || die "[$label] foreign remote file was deleted"
    pass "[$label] fresh staging dir keeps all old remote backups and foreign files"

    # (2) Pruned files disappear remotely; kept files stay.
    rm -rf "$st"; mkdir -p "$st"; rm -f "$rem"/nutrilog-*
    for d in $(seq 1 60); do mkfake "$st" "$d"; done
    KEEP_DAILY=100 KEEP_WEEKLY=0 "$HERE/backup.sh" 2>/dev/null   # upload everything, prune nothing
    [[ "$(files_in "$rem" | wc -l)" == 61 ]] || die "[$label] expected 61 remote files, got $(files_in "$rem" | wc -l)"
    "$HERE/backup.sh" 2>/dev/null
    [[ "$(files_in "$st")" == "$(files_in "$rem")" ]] || die "[$label] remote differs from local after pruning"
    n="$(files_in "$st" | wc -l)"
    (( n >= 11 && n <= 12 )) || die "[$label] unexpected number of kept backups: $n"
    [[ -s "$st/pending-deletions.txt" ]] && die "[$label] pending list not cleared after success"
    pass "[$label] pruned files are deleted remotely ($n kept), pending list cleared"

    # (3) A failed remote deletion is retried and gives non-zero.
    mkfake "$rem" 200
    old="$(files_in "$rem" | head -1)"
    echo "$old" > "$st/pending-deletions.txt"
    mkdir -p "$WORK/failbin"
    printf '#!/bin/sh\ncase "$*" in *--delete*|*" delete "*|"delete "*) exit 23;; esac\nexec %s "$@"\n' \
        "$(command -v "${prefix%%:*}")" > "$WORK/failbin/${prefix%%:*}"
    chmod +x "$WORK/failbin/${prefix%%:*}"
    expect_fail "[$label] failing remote deletion gives non-zero" env PATH="$WORK/failbin:$PATH" "$HERE/backup.sh"
    grep -qx "$old" "$st/pending-deletions.txt" || die "[$label] failed deletion was forgotten"
    [[ -f "$rem/$old" ]] || die "[$label] file vanished although deletion failed"
    "$HERE/backup.sh" 2>/dev/null
    [[ ! -f "$rem/$old" ]] || die "[$label] deletion was not retried"
    [[ ! -s "$st/pending-deletions.txt" ]] || die "[$label] pending list not cleared after retry"
    pass "[$label] failed deletion is retried next run and then cleared"

    # (4) Only strictly named files can be listed for deletion.
    printf '../etc/passwd\nother-project.txt\nnutrilog-bad.dump.age\n' > "$st/pending-deletions.txt"
    "$HERE/backup.sh" 2>/dev/null
    [[ -f "$rem/other-project.txt" ]] || die "[$label] a non-matching pending name deleted a file"
    pass "[$label] malformed pending names are ignored"
}

# (5) Retention counts days, not files: many backups on one day must not push out history.
st="$WORK/st_days"; rem="$WORK/rem_days"; mkdir -p "$st" "$rem"
for d in 1 2 3 4 5 6 7; do mkfake "$st" "$d"; done
for h in 10 11 12 13 14 15 16; do mkfake "$st" 0 "$h"; done   # seven backups today
BACKUP_DIR="$st" BACKUP_TARGET="rsync:$rem/" "$HERE/backup.sh" 2>/dev/null
for d in 1 2 3 4 5 6; do   # today + 6 earlier days = the 7 most recent days
    ls "$st" | grep -q "nutrilog-$(date -u -d "-$d days" +%Y%m%d)T" || die "history of $d days ago was pushed out"
done
[[ "$(ls "$st" | grep -c "nutrilog-$(date -u +%Y%m%d)T")" == 1 ]] || die "more than one backup kept for today"
pass "retention keeps the newest backup of each of 7 days (extra same-day backups pruned)"

target_tests rsync "rsync:"
if command -v rclone >/dev/null; then
    target_tests rclone "rclone:"
else
    echo "SKIP rclone tests: rclone is not installed"
fi

echo "ALL OK"
