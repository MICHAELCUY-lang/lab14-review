#!/bin/sh
set -u
cd "$(dirname "$0")"
fail=0
check() {
  if [ "$2" = "$3" ]; then printf 'PASS  %s\n' "$1"; else printf 'FAIL  %s (got: %s)\n' "$1" "$2"; fail=1; fi
}
ids=$(docker compose ps -q)
if [ -z "$ids" ]; then echo 'FAIL  no running containers'; exit 1; fi
primary=$(docker compose ps -q db-primary)
if [ -z "$primary" ]; then echo 'FAIL  primary missing'; exit 1; fi
ports=$(docker inspect "$primary" --format '{{json .HostConfig.PortBindings}}') || exit 1
case "$ports" in '{}'|'null') exposed=0;; *) exposed=1;; esac
check 'db-primary publishes no port' "$exposed" 0
envs=$(docker inspect $ids --format '{{json .Config.Env}}') || exit 1
count=$(printf '%s\n' "$envs" | grep -c 'PASSWORD=')
check 'no PASSWORD= in container environment' "$count" 0
for service in web-a web-b web-c; do
  uid=$(docker compose exec -T "$service" id -u) || exit 1
  if [ "$uid" = 0 ]; then nonroot=0; else nonroot=1; fi
  check "$service runs as non-root" "$nonroot" 1
done
git rev-parse --git-dir >/dev/null 2>&1 || { echo 'FAIL  no Git repository'; exit 1; }
tracked_paths=$(git ls-files -- secrets/ .env) || exit 1
tracked=$(printf '%s\n' "$tracked_paths" | grep -c .)
check 'no secret files tracked by Git' "$tracked" 0
history_ids=$(git log --all --format='%H' -- secrets/ .env) || exit 1
history=$(printf '%s\n' "$history_ids" | grep -c .)
check 'no secret files in any reachable Git history' "$history" 0
exit "$fail"
