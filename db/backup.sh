#!/bin/sh
set -eu
while true; do
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  host=$(cat /config/db_host)
  export PGPASSWORD=$(cat /run/secrets/app_db_password)
  if pg_dump -h "$host" -U app -d app -Fc -f "/backups/$stamp.dump.partial"; then
    mv "/backups/$stamp.dump.partial" "/backups/$stamp.dump"
    echo "$(date -u +%FT%TZ) BACKUP_OK $stamp.dump"
    ls -1 /backups/*.dump | sort -r | tail -n +6 | while read -r old; do rm -f "$old"; done
  else
    rm -f "/backups/$stamp.dump.partial"
    echo "$(date -u +%FT%TZ) BACKUP_FAILED" >&2
  fi
  sleep 120
done
