#!/usr/bin/env bash
# Encrypted off-host backup of the NutriLog database.
#   pg_dump (custom format) | age (public key only) -> staging dir -> target
# Retention: newest backup of each of 7 days + 4 weekly. Uploads never delete;
# only files this host pruned (pending-deletions.txt) are removed remotely.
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

NAME_PATTERN='^nutrilog-[0-9]{8}T[0-9]{6}Z\.dump\.age$'
PENDING="$BACKUP_DIR/pending-deletions.txt"

prune() {
    # Keep the newest backup of each of the KEEP_DAILY most recent days, plus
    # the newest file of each of the KEEP_WEEKLY most recent ISO weeks that
    # contain none of those. Extra backups of one day (for example manual ones
    # before a migration) never push out older days. Pruned names are queued in
    # $PENDING so that exactly those files are deleted at the target later.
    local -a files
    local -A day_seen=() week_kept=()
    local f base day week days=0 weekly=0 keep
    mapfile -t files < <(find "$BACKUP_DIR" -maxdepth 1 -name 'nutrilog-*.dump.age' | sort -r)
    for f in "${files[@]}"; do
        base="$(basename "$f")"
        [[ "$base" =~ $NAME_PATTERN ]] || continue
        day="${base#nutrilog-}"; day="${day:0:8}"
        week="$(date -u -d "$day" +%G-%V)"
        keep=0
        if [[ -z "${day_seen[$day]:-}" ]]; then
            if (( days < KEEP_DAILY )); then
                days=$((days + 1)); day_seen[$day]=1; week_kept[$week]=1; keep=1
            elif [[ -z "${week_kept[$week]:-}" ]] && (( weekly < KEEP_WEEKLY )); then
                weekly=$((weekly + 1)); week_kept[$week]=1; keep=1
            fi
        fi
        if (( keep == 0 )); then
            rm -f -- "$f"
            echo "$base" >> "$PENDING"
            log "pruned $base"
        fi
    done
}
prune

# Upload. This only ever ADDS files at the target: a fresh staging directory
# (rebuilt server, lost /var/backups) must never remove older remote backups.
[[ -n "$(find "$BACKUP_DIR" -maxdepth 1 -name 'nutrilog-*.dump.age' -print -quit)" ]] \
    || fail "no backups in $BACKUP_DIR; nothing to upload"
case "$BACKUP_TARGET" in
    rsync:*)
        rsync -a --include='nutrilog-*.dump.age' --exclude='*' \
            -e "${RSYNC_SSH:-ssh}" "$BACKUP_DIR/" "${BACKUP_TARGET#rsync:}"
        ;;
    rclone:*)
        rclone copy "$BACKUP_DIR" "${BACKUP_TARGET#rclone:}" --include 'nutrilog-*.dump.age'
        ;;
    *) fail "BACKUP_TARGET must start with rsync: or rclone:" ;;
esac

# Delete at the target exactly the files this host pruned itself (names queued
# in $PENDING, strict pattern only). The queue is cleared only after the
# deletion succeeded, so a failure is retried on the next run.
if [[ -s "$PENDING" ]]; then
    mapfile -t names < <(grep -E "$NAME_PATTERN" "$PENDING" | sort -u || true)
    if (( ${#names[@]} > 0 )); then
        case "$BACKUP_TARGET" in
            rsync:*)
                args=()
                for n in "${names[@]}"; do args+=("--include=$n"); done
                empty="$(mktemp -d)"
                rsync -r --delete "${args[@]}" --exclude='*' \
                    -e "${RSYNC_SSH:-ssh}" "$empty/" "${BACKUP_TARGET#rsync:}" \
                    || { rmdir "$empty"; fail "could not delete pruned backups at the target (will retry)"; }
                rmdir "$empty"
                ;;
            rclone:*)
                args=()
                for n in "${names[@]}"; do args+=(--include "$n"); done
                rclone delete "${BACKUP_TARGET#rclone:}" "${args[@]}" \
                    || fail "could not delete pruned backups at the target (will retry)"
                ;;
        esac
    fi
    : > "$PENDING"
fi
log "done"
