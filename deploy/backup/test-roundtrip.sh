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

# Retention: 60 fake daily files, then one real run
for d in $(seq 1 60); do
    stamp="$(date -u -d "-$d days" +%Y%m%d)T031500Z"
    head -c 400 /dev/zero > "$WORK/staging/nutrilog-$stamp.dump.age"
done
"$HERE/backup.sh" 2>/dev/null
n="$(find "$WORK/staging" -name 'nutrilog-*.dump.age' | wc -l)"
(( n >= 11 && n <= 12 )) || die "unexpected number of kept backups: $n"
newest="$(find "$WORK/staging" -name 'nutrilog-*.dump.age' | sort | tail -7 | wc -l)"
[[ "$newest" == 7 ]] || die "daily backups missing"
oldest="$(find "$WORK/staging" -name 'nutrilog-*.dump.age' | sort | head -1)"
age_days=$(( ( $(date -u +%s) - $(date -u -d "$(basename "$oldest" | cut -c10-17)" +%s) ) / 86400 ))
(( age_days <= 42 )) || die "a backup older than 42 days survived ($age_days days)"
[[ "$(ls "$WORK/remote" | wc -l)" == "$n" ]] || die "target does not mirror the staging directory"
pass "retention keeps $n files (7 daily + weekly), oldest $age_days days, target mirrors"

echo "ALL OK"
