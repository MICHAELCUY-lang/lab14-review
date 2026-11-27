# Local reliability runbook

Scope: Compose project `lab14-review-bonus5`; localhost port 18080. Commands run from the repository root. The Docker host and controller are single points of failure. This is a teaching lab, not a production HA manager.

## Verify normal operation

```sh
docker compose ps
curl http://127.0.0.1:18080/
docker compose exec -T db-primary psql -U postgres -d app -c "SELECT usename, state, sync_state FROM pg_stat_replication;"
docker compose exec -T db-replica psql -U postgres -d app -c "SELECT pg_is_in_recovery();"
bash audit.sh
```

Expect all three zones across repeated requests, `db=ok`, a growing row count, one `streaming | async` sender and recovery `t` on the replica. The audit must exit zero. The failover monitor is a foreground host process: start and supervise it explicitly. Compose alone does not start it.

## Automatic failover

```sh
bash failover.sh
```

The script resolves the current primary container IP once, probes from the replica with `pg_isready -t 1`, sleeps one second between checks, and resets its failure counter after a success. The real cadence includes the readiness command and Docker overhead; it is not an exact one-second sampling clock. Caching the IP prevents failed Docker DNS lookups from adding several seconds per probe when the primary disappears.

After three consecutive failures it:

1. Stops the old primary using the Docker control plane.
2. Confirms its container state is not running; aborts if fencing cannot be confirmed.
3. Executes `SELECT pg_promote(true, 10);` on the replica.
4. Overwrites the existing `config/db_host` file with `db-replica`.
5. Prints timestamps and exits. The app and writer read the host file on each connection.

Check `pg_is_in_recovery()` returns `f` on the promoted replica, users receive `db=ok`, writer ACKs resume, and the old primary remains stopped. Compare all ACKed row IDs before the crash with rows in the new primary; gaps in a PostgreSQL sequence alone do not demonstrate lost committed rows.

## Human work after failover

Do not restart the old primary as an independent writable server. Keep it fenced and rebuild it as a standby of the promoted server, using a fresh `pg_basebackup` or a carefully verified `pg_rewind`. Change the base-backup upstream and operational role mapping before reusing this lab's fixed service names. This lab's `failover.sh` is single-use for the original primary; a production manager needs role discovery, a quorum/lease, monitoring and durable fencing.

For repeated **disposable** drills only, the runner uses:

```sh
docker compose down -v --remove-orphans
printf 'db-primary\n' > config/db_host
docker compose up -d
```

This erases all database rows and recreates the original primary/standby arrangement. It is not a production recovery procedure. A network partition alone must never authorize promotion unless the old primary has been fenced; if the Docker control plane is unreachable, leave promotion to an operator.

## Password rotation

Generate a new random password without logging it. Change `app` with `ALTER ROLE`, then overwrite `secrets/app_db_password.txt` **in place**, preserving the bind mount. Existing web requests establish a new connection with the current file value. The practice-style writer reads its password once at startup and needs `docker compose restart writer` after rotation. Measure the writer interruption separately from HTTP availability.

Two sequential changes are not mathematically atomic. This run sampled no failed HTTP requests, but another request can arrive between the database change and file update. For a production zero-interruption rotation, introduce a second app login, distribute it, drain old sessions, then revoke the old login. Never pass real credentials on a shell command line, publish them in screenshots, or assume that removing a file from the latest commit removes its history.

## Backup and restore after accidental deletion

`backup` runs `pg_dump -Fc` every 120 seconds plus dump runtime, writes a temporary archive and only renames it after success. It retains the five newest completed archives. Failures are logged; no independent off-host alert or copy exists in this teaching setup.

1. Record DELETE time in UTC. Stop `writer` and `backup` to freeze the recovery measurement and prevent a new empty backup replacing a useful one.
2. Select the newest complete archive from before the DELETE. Never use `.partial` files.
3. Create `app_restored`, restore there and set `notes` ownership to `app`.

```sh
docker compose exec -T db-primary createdb -U postgres -O app app_restored
docker compose cp backups/SELECTED.dump db-primary:/tmp/restore.dump
docker compose exec -T db-primary pg_restore -U postgres -d app_restored --no-owner /tmp/restore.dump
docker compose exec -T db-primary psql -U postgres -d app_restored -c 'ALTER TABLE notes OWNER TO app;'
```

4. Stop all web clients. Terminate remaining sessions on `app` and `app_restored` from the `postgres` maintenance database.
5. Rename `app` to `app_deleted`, then `app_restored` to `app`. The app and writer use the fixed database name `app`; renaming avoids changing application configuration and keeps the deleted database for comparison. The rename pair is not atomic, so it requires this maintenance window.
6. Restart the three web services. Verify actual rows are visible through the load balancer, not merely that HTTP is 200. Compute lost row IDs from before/after sets, and RTO from DELETE to the first user response containing restored data.
7. Restart writer and backup after validation. Verify replication still streams. Retain or remove `app_deleted` according to an explicit data-retention decision.

The scripted lab executes these steps in `tools/run_drills.py` and saves the selected archive name and measurements. For production, encrypt off-host backups, test restores, alert on missed backups, and use WAL archiving/PITR if the two-minute dump RPO is insufficient.

## Cleanup after evidence collection

Record `docker compose ps`, the audit output and the restored row count first. Then run `docker compose down -v --remove-orphans` and remove only `lab14-review-bonus5-web:1.0`. Check that `docker ps -a --filter label=com.docker.compose.project=lab14-review-bonus5` is empty. Keep the report, scripts, redacted logs, screenshots and results; exclude generated secret files and dumps from any Git push or ZIP.
