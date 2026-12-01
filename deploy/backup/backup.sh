#!/usr/bin/env bash
# Encrypted off-host backup of the NutriLog database.
#   pg_dump (custom format) | age (public key only) -> staging dir -> target
# Exits non-zero on ANY failure; a half-written file never gets a final name.
#
# Test/override knobs: DB_EXEC (command prefix that runs a command inside the
# database container), DB_NAME, DB_SUPERUSER, BACKUP_ENV_FILE.
set -Eeuo pipefail

ENV_FILE="${BACKUP_ENV_FILE:-/etc/nutrilog/backup.env}"
if [[ -f "$ENV_FILE" ]]; then
    # shellcheck disable=SC1090
    . "$ENV_FILE"
fi

: "${AGE_RECIPIENT:?AGE_RECIPIENT (public key) is required}"
: "${BACKUP_DIR:?BACKUP_DIR is required}"
: "${BACKUP_TARGET:?BACKUP_TARGET is required}"
DB_NAME="${DB_NAME:-nutrilog}"
DB_SUPERUSER="${DB_SUPERUSER:-postgres}"
KEEP_DAILY="${KEEP_DAILY:-7}"
KEEP_WEEKLY="${KEEP_WEEKLY:-4}"
if [[ -z "${DB_EXEC:-}" ]]; then
    DB_EXEC="docker compose -f ${COMPOSE_FILE:?COMPOSE_FILE is required} --env-file ${COMPOSE_ENV_FILE:?COMPOSE_ENV_FILE is required} exec -T db"
fi

log() { printf '%s backup: %s\n' "$(date -u +%FT%TZ)" "$*" >&2; }
fail() { log "ERROR: $*"; exit 1; }

[[ "$AGE_RECIPIENT" == age1* ]] || fail "AGE_RECIPIENT must be an age public key (age1...)"
command -v age >/dev/null || fail "age is not installed"

umask 077
mkdir -p "$BACKUP_DIR"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
final="$BACKUP_DIR/nutrilog-$stamp.dump.age"
partial="$BACKUP_DIR/.nutrilog-$stamp.partial"
trap 'rm -f "$partial"' EXIT

log "dumping $DB_NAME"
# pipefail makes a failing pg_dump (or docker) fail the whole pipeline.
# shellcheck disable=SC2086
$DB_EXEC pg_dump --format=custom --username="$DB_SUPERUSER" --dbname="$DB_NAME" \
    | age --recipient "$AGE_RECIPIENT" --output "$partial"

# age always writes a header, so also reject implausibly small results.
size="$(stat -c %s "$partial")"
(( size > 300 )) || fail "backup is suspiciously small ($size bytes)"
mv "$partial" "$final"
log "wrote $final ($size bytes)"

prune() {
    # Keep the newest KEEP_DAILY files, plus the newest file of each of the
    # KEEP_WEEKLY most recent ISO weeks that contain none of those.
    local -a files kept_weeks=()
    local f base day week i=0 weekly=0 w seen
    mapfile -t files < <(find "$BACKUP_DIR" -maxdepth 1 -name 'nutrilog-*.dump.age' | sort -r)
    for f in "${files[@]}"; do
        base="$(basename "$f")"
        day="${base#nutrilog-}"; day="${day:0:8}"
        week="$(date -u -d "$day" +%G-%V)"
        if (( i < KEEP_DAILY )); then
            kept_weeks+=("$week")
        else
            seen=0
            for w in "${kept_weeks[@]}"; do [[ "$w" == "$week" ]] && seen=1; done
            if (( seen == 0 && weekly < KEEP_WEEKLY )); then
                kept_weeks+=("$week"); weekly=$((weekly + 1))
            else
                rm -f -- "$f"; log "pruned $base"
            fi
        fi
        i=$((i + 1))
    done
}
prune

# Mirror the staging directory to the target. Refuse to mirror an empty one,
# which would delete the remote copies.
[[ -n "$(find "$BACKUP_DIR" -maxdepth 1 -name 'nutrilog-*.dump.age' -print -quit)" ]] \
    || fail "no backups in $BACKUP_DIR; not touching the target"
case "$BACKUP_TARGET" in
    rsync:*)
        rsync -a --delete --include='nutrilog-*.dump.age' --exclude='*' \
            -e "${RSYNC_SSH:-ssh}" "$BACKUP_DIR/" "${BACKUP_TARGET#rsync:}"
        ;;
    rclone:*)
        rclone sync "$BACKUP_DIR" "${BACKUP_TARGET#rclone:}" --include 'nutrilog-*.dump.age'
        ;;
    *) fail "BACKUP_TARGET must start with rsync: or rclone:" ;;
esac
log "done"
