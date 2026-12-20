#!/bin/sh
# Platform database backup (production and staging). Run from the repository directory on the platform host,
# e.g. daily from cron:  15 3 * * *  cd /srv/ca-platform && sh scripts/backup_platform.sh >> backups/backup.log 2>&1
#
# Writes backups/ca_platform-YYYYmmdd-HHMMSS.dump (pg_dump custom format, compressed) and its .sha256, mode 600.
# Keeps the newest $KEEP dumps (default 14). Secrets are NOT in the dump: back up secrets/ and .env separately
# (password manager or encrypted volume). Copy dumps off the host (provider snapshot or object storage):
# a backup on the same disk does not survive the loss of that disk.
set -eu
cd "$(dirname "$0")/.."
KEEP=${KEEP:-14}
umask 077
mkdir -p backups
f="backups/ca_platform-$(date -u +%Y%m%d-%H%M%S).dump"
docker compose exec -T db pg_dump -U ca -d ca_platform -Fc -Z 6 > "$f.part"
mv "$f.part" "$f"
shasum -a 256 "$f" > "$f.sha256" 2>/dev/null || sha256sum "$f" > "$f.sha256"
# a dump that pg_restore cannot list is not a backup
docker compose exec -T db pg_restore --list < "$f" > /dev/null
echo "$(date -u +%FT%TZ) ok $f $(wc -c < "$f") bytes"
ls -1t backups/ca_platform-*.dump | tail -n +$((KEEP + 1)) | while read -r old; do rm -f "$old" "$old.sha256"; done
