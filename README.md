# Lab 14 review: local Docker variant

This repository implements the five incidents in the supplied Lab Work 14 handout. The Practice 14 starter was unavailable, so this is a self-contained equivalent, tested with Docker Desktop on Windows. The report is in English, matching the handout.

**Repository:** https://github.com/MICHAELCUY-lang/lab14-review

**Submission:** the repository URL is included in `REPORT.md` and `Lab14-Report.pdf`. Verify the uploaded files, then submit the PDF to Canvas. Canvas submission remains pending.

## Start

Requirements: Docker Desktop in Linux-container mode, Docker Compose, Python 3.10+, Git, and a POSIX shell (Git Bash on Windows). Run these commands from this directory:

```sh
python tools/setup.py
docker compose up -d --build
curl http://127.0.0.1:18080/
bash audit.sh
bash watch.sh http://127.0.0.1:18080/ 60
```

The endpoint is JSON: zone, database state, row count and check time. It queries PostgreSQL for every request. HAProxy `/health` checks web-process liveness separately so the observer can see database failures. Three web services run as UID 10001, with read-only root filesystems and dropped capabilities. The database network is internal. Only the load balancer is published on localhost.

`tools/setup.py` generates fresh local passwords without displaying them. Do not copy secrets from another system. Keep `secrets/`, `backups/`, and `.env` out of Git. On Linux, give the backup container's postgres user write access to `backups/` and ensure UID 10001 can read its mounted app secret; use group/ACL permissions rather than making the files public. Windows Docker Desktop supplied the mount permissions used in this run.

## Reproduce the drills

**Destructive to this lab only:** the runner deletes this project's database volumes and deliberately creates then removes a temporary Git history containing a generated lab password. Run it in a fresh disposable copy, never in a repository with work you need to retain or a configured remote.

```sh
python tools/run_drills.py all
python tools/cost_estimate.py
```

`tools/run_drills.py` uses `C:\Program Files\Git\bin\bash.exe` on Windows and `sh` on other platforms. The database writer runs for at least 10 real minutes during Task 4. Raw output, UTC timestamps, JSONL request probes, and structured results are written to `evidence/`. Screenshots in `evidence/screenshots/` are browser captures of excerpts of these recorded transcripts, with secrets redacted; they are not native terminal screenshots.

The intentionally vulnerable override binds its debug database port to `127.0.0.1:15432` rather than all host interfaces. Only the disposable app credential is deliberately committed; the administrative and replication credentials are never committed. These scope limits preserve the audit findings while keeping the exercise confined to the local machine.

## Operational documents

- `RUNBOOK.md`: promotion, fencing, validation, rotation, restore, rebuilding the standby and cleanup.
- `REVIEW.md`: architecture, game-day measurements, cost, decisions and accepted risks.
- `REPORT.md`: complete report and answers to the handout's explanation questions.
- `cost-estimate.csv`: a paper estimate for an AWS equivalent, not an actual AWS deployment or bill.

## Cleanup

```sh
docker compose down -v --remove-orphans
docker image rm lab14-review-bonus5-web:1.0
```

This removes this project's containers, networks, disposable database volumes and custom image. Shared base images and unrelated projects remain. Backups and secret files are ignored locally and excluded from the submission ZIP. For another run, reset `config/db_host` to `db-primary` by overwriting it in place before starting fresh volumes.
