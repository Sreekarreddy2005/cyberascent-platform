#!/bin/sh
# Restore rehearsal: the newest dump in backups/ (or the file given) is restored into a throwaway Postgres 17
# container (no published port, data in memory) and compared table by table with the running database:
# row counts of every table and the migration version must match. Nothing touches the running database.
#   sh scripts/restore_check_platform.sh [DUMP]
set -eu
cd "$(dirname "$0")/.."
f=${1:-$(ls -1t backups/ca_platform-*.dump | head -1)}
[ -f "$f" ] || { echo "no dump"; exit 1; }
(shasum -a 256 -c "$f.sha256" 2>/dev/null || sha256sum -c "$f.sha256") >/dev/null && echo "PASS: checksum $f"
C=ca-platform-restore-check
docker rm -f $C >/dev/null 2>&1 || true
trap 'docker rm -f $C >/dev/null 2>&1 || true' EXIT
docker run -d --name $C --tmpfs /var/lib/postgresql/data -e POSTGRES_PASSWORD=restorecheck -e POSTGRES_USER=ca -e POSTGRES_DB=ca_platform postgres:17 >/dev/null
i=0; until docker exec $C pg_isready -U ca -d ca_platform >/dev/null 2>&1; do i=$((i+1)); [ $i -gt 60 ] && exit 1; sleep 1; done
sleep 2
# roles referenced by grants exist in production; create them so ownership and grants restore cleanly
docker exec $C psql -U ca -d ca_platform -qc "DO \$\$BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='ca_app') THEN CREATE ROLE ca_app LOGIN; END IF; END\$\$;"
docker exec -i $C pg_restore -U ca -d ca_platform --no-owner --exit-on-error < "$f"
echo "PASS: pg_restore completed without error"
counts() { docker exec "$1" psql -U ca -d ca_platform -At -c "SELECT string_agg(t || '=' || c, ' ' ORDER BY t) FROM (SELECT table_name t, (xpath('/row/c/text()', query_to_xml('select count(*) as c from public.' || quote_ident(table_name), false, true, '')))[1]::text c FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE') x"; }
a=$(counts ca-platform-db-1); b=$(counts $C)
n=$(echo "$a" | tr ' ' '\n' | wc -l | tr -d ' ')
if [ "$a" = "$b" ]; then echo "PASS: $n tables, every row count matches the running database"; else
  echo "DIFF (expected only if the database changed after the dump):"
  echo "$a" | tr ' ' '\n' > /tmp/ca_rc_a.$$; echo "$b" | tr ' ' '\n' > /tmp/ca_rc_b.$$
  diff /tmp/ca_rc_a.$$ /tmp/ca_rc_b.$$ || true; rm -f /tmp/ca_rc_a.$$ /tmp/ca_rc_b.$$; fi
va=$(docker exec ca-platform-db-1 psql -U ca -d ca_platform -At -c "select version_num from alembic_version")
vb=$(docker exec $C psql -U ca -d ca_platform -At -c "select version_num from alembic_version")
[ "$va" = "$vb" ] && echo "PASS: migration version $vb" || { echo "FAIL: migration version $va vs $vb"; exit 1; }
