#!/usr/bin/env bash
# Restore an encrypted backup into an EMPTY database. Refuses anything else.
#   restore.sh BACKUP.dump.age TARGET_DB
# The age private key is passed as a file (AGE_IDENTITY) and only for this call;
# it does not live on the server.
#
# The database must exist and contain no tables, views, sequences or other
# relations. For a disaster recovery on a fresh server, start the stack once
# ("up -d db"): the init script creates the empty "nutrilog" database. To test
# a restore without touching production, create a scratch database first.
set -Eeuo pipefail

BACKUP="${1:?usage: restore.sh BACKUP.dump.age TARGET_DB}"
TARGET="${2:?usage: restore.sh BACKUP.dump.age TARGET_DB}"
: "${AGE_IDENTITY:?AGE_IDENTITY (path to the private key file) is required}"
DB_SUPERUSER="${DB_SUPERUSER:-postgres}"
DB_OWNER="${DB_OWNER:-nutrilog_owner}"
if [[ -z "${DB_EXEC:-}" ]]; then
    DB_EXEC="docker compose -f ${COMPOSE_FILE:?COMPOSE_FILE is required} --env-file ${COMPOSE_ENV_FILE:?COMPOSE_ENV_FILE is required} exec -T db"
fi

fail() { printf 'restore: ERROR: %s\n' "$*" >&2; exit 1; }

[[ -f "$BACKUP" ]] || fail "backup file not found: $BACKUP"
[[ -f "$AGE_IDENTITY" ]] || fail "key file not found: $AGE_IDENTITY"
[[ "$TARGET" =~ ^[a-z_][a-z0-9_]*$ ]] || fail "unsafe database name: $TARGET"
command -v age >/dev/null || fail "age is not installed"

# shellcheck disable=SC2086
psql_q() { $DB_EXEC psql --no-psqlrc --tuples-only --no-align --username="$DB_SUPERUSER" --dbname="$TARGET" -c "$1"; }

exists="$(psql_q "SELECT 1" 2>&1)" || fail "cannot connect to database '$TARGET' (does it exist?): $exists"

# Everything that lives in a user schema counts: tables, views, sequences, ...
count="$(psql_q "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                 WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname !~ '^pg_toast'")" \
    || fail "could not inspect database '$TARGET'"
count="${count//[[:space:]]/}"
[[ "$count" =~ ^[0-9]+$ ]] || fail "unexpected answer while inspecting '$TARGET': $count"
(( count == 0 )) || fail "database '$TARGET' is not empty ($count objects); refusing to restore"

# Decrypt completely before restoring, so a wrong key or damaged file stops
# here instead of half way through pg_restore.
umask 077
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
age --decrypt --identity "$AGE_IDENTITY" --output "$tmp" "$BACKUP" || fail "decryption failed (wrong key or damaged file)"

# shellcheck disable=SC2086
$DB_EXEC pg_restore --exit-on-error --no-owner --role="$DB_OWNER" \
    --username="$DB_SUPERUSER" --dbname="$TARGET" < "$tmp" || fail "pg_restore failed"
printf 'restore: restored %s into %s\n' "$BACKUP" "$TARGET" >&2
