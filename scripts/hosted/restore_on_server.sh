#!/bin/sh
# Run on the SERVER, once, before the first full start: loads the laptop's database dump into the new, EMPTY
# database, so the portal opens with everything done so far (users, approvals, reports, tickets).
#
#   sh scripts/hosted/restore_on_server.sh [DUMP]        (default: the newest dump in backups/)
#
# Refuses if the database already has tables. The app role ca_app gets the new password from .env (never printed).
set -eu
cd "$(dirname "$0")/../.."
f=${1:-$(ls -1t backups/ca_platform-*.dump | head -1)}
[ -f "$f" ] || { echo "no dump in backups/"; exit 1; }
sha256sum -c "$f.sha256" >/dev/null && echo "PASS: checksum $f"

docker compose up -d db
i=0; until docker compose exec -T db pg_isready -U ca -d ca_platform >/dev/null 2>&1; do
  i=$((i+1)); [ $i -gt 60 ] && { echo "database did not start"; exit 1; }; sleep 1; done
sleep 2

n=$(docker compose exec -T db psql -U ca -d ca_platform -Atc "select count(*) from information_schema.tables where table_schema='public'")
[ "$n" = "0" ] || { echo "REFUSED: the database already has $n tables (restore only into a new, empty one)"; exit 1; }

pw=$(grep '^CA_APP_DB_PASSWORD=' .env | cut -d= -f2-)
[ -n "$pw" ] || { echo "CA_APP_DB_PASSWORD missing in .env"; exit 1; }
esc=$(printf '%s' "$pw" | sed "s/'/''/g")
# same attributes as migration 0003; the SQL goes through stdin, so the password is never on a command line
printf "CREATE ROLE ca_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '%s';\n" "$esc" \
  | docker compose exec -T db psql -U ca -d ca_platform -q -v ON_ERROR_STOP=1
unset pw esc

docker compose exec -T db pg_restore -U ca -d ca_platform --no-owner --exit-on-error < "$f"
echo "PASS: restored"
docker compose exec -T db psql -U ca -d ca_platform -Atc \
  "select 'migration ' || version_num from alembic_version union all select 'users ' || count(*) from users"
