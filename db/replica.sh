#!/bin/sh
set -eu
export PGPASSWORD=$(cat /run/secrets/repl_password)
if [ ! -s "$PGDATA/PG_VERSION" ]; then
  until pg_basebackup -h db-primary -U replicator -D "$PGDATA" -Fp -Xs -P -R; do sleep 2; done
fi
unset PGPASSWORD
chmod 700 "$PGDATA"
exec postgres -c hot_standby=on
