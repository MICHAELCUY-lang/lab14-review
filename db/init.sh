#!/bin/sh
set -eu
app_password=$(cat /run/secrets/app_db_password)
repl_password=$(cat /run/secrets/repl_password)
psql -v ON_ERROR_STOP=1 -U postgres -d app -v app_password="$app_password" -v repl_password="$repl_password" <<'SQL'
CREATE ROLE app LOGIN PASSWORD :'app_password';
CREATE ROLE replicator REPLICATION LOGIN PASSWORD :'repl_password';
CREATE TABLE notes (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, body text NOT NULL, created_at timestamptz NOT NULL DEFAULT now());
ALTER TABLE notes OWNER TO app;
GRANT CONNECT ON DATABASE app TO app;
SQL
printf '\nhost replication replicator all scram-sha-256\n' >> "$PGDATA/pg_hba.conf"
