#!/bin/sh
set -eu
cd "$(dirname "$0")"
stamp() { date -u +%Y-%m-%dT%H:%M:%S.%3NZ; }
fails=0
primary_id=$(docker compose ps -q db-primary)
primary_ip=$(docker inspect "$primary_id" --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}')
[ -n "$primary_ip" ] || exit 1
echo "$(stamp) watching db-primary"
while true; do
  if docker compose exec -T db-replica pg_isready -h "$primary_ip" -t 1 -q; then fails=0
  else fails=$((fails+1)); echo "$(stamp) primary check failed ($fails/3)"; fi
  if [ "$fails" -ge 3 ]; then
    # Refuse promotion unless the Docker control plane can fence the old primary.
    docker compose stop -t 1 db-primary
    cid=$(docker compose ps -aq db-primary)
    [ -n "$cid" ] && [ "$(docker inspect "$cid" --format '{{.State.Running}}')" = false ] || exit 1
    echo "$(stamp) old primary fenced"
    docker compose exec -T db-replica psql -U postgres -d app -v ON_ERROR_STOP=1 -c 'SELECT pg_promote(true, 10);'
    echo "$(stamp) replica promoted"
    printf 'db-replica\n' > config/db_host
    echo "$(stamp) DB address repointed"
    break
  fi
  sleep 1
done
