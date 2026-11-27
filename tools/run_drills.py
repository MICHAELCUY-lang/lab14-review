"""Run destructive drills only against this disposable Compose project."""
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
import subprocess
import sys
import threading
import time
import urllib.request
from urllib.error import HTTPError
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
E = ROOT / 'evidence'
E.mkdir(exist_ok=True)
os.chdir(ROOT)
BASH = r'C:\Program Files\Git\bin\bash.exe' if os.name == 'nt' else 'sh'
os.environ['MSYS_NO_PATHCONV'] = '1'
RESULTS = {}
CURRENT = None


def utc(epoch=None):
    return datetime.fromtimestamp(epoch or time.time(), timezone.utc).isoformat(timespec='milliseconds')


def safe(text):
    for path in (ROOT / 'secrets').glob('*.txt'):
        value = path.read_text().strip()
        if value:
            text = text.replace(value, '[REDACTED]')
    return text


def log(text):
    text = safe(str(text))
    print(text, flush=True)
    if CURRENT:
        with (E / (CURRENT + '.txt')).open('a', encoding='utf-8') as stream:
            stream.write(text + '\n')


def section(name):
    global CURRENT
    CURRENT = name
    (E / (name + '.txt')).write_text('Recorded execution transcript | UTC | ' + utc() + '\n', encoding='utf-8')


def run(args, input=None, ok=(0,), show=True):
    if show:
        log('$ ' + subprocess.list2cmdline(args))
    proc = subprocess.run(args, input=input, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
    if show:
        log(proc.stdout.rstrip())
        log('exit=' + str(proc.returncode))
    if proc.returncode not in ok:
        raise RuntimeError('Command failed: ' + subprocess.list2cmdline(args) + '\n' + safe(proc.stdout))
    return proc.stdout


def dc(*args, **kwargs):
    return run(['docker', 'compose', *args], **kwargs)


def sql(command, service='db-primary', show=True):
    return dc('exec', '-T', service, 'psql', '-X', '-At', '-v', 'ON_ERROR_STOP=1', '-U', 'postgres', '-d', 'app', input=command + '\n', show=show).strip()


def wait_ready(timeout=90):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            with urllib.request.urlopen('http://127.0.0.1:18080/', timeout=3) as response:
                if json.load(response).get('db') == 'ok':
                    return
        except Exception:
            pass
        time.sleep(1)
    dc('ps', '-a')
    dc('logs', '--tail=30', 'db-primary', 'db-replica', 'web-a', 'lb')
    raise RuntimeError('Stack not ready')


class Probe:
    def __init__(self, name):
        self.name, self.rows, self.stop_event = name, [], threading.Event()
    def __enter__(self):
        self.thread = threading.Thread(target=self.poll, daemon=True)
        self.thread.start()
        return self
    def poll(self):
        while not self.stop_event.is_set():
            start = time.time()
            try:
                with urllib.request.urlopen('http://127.0.0.1:18080/', timeout=3) as response:
                    row = json.load(response)
                    row['http'] = response.status
            except HTTPError as exc:
                try:
                    row = json.load(exc)
                except Exception:
                    row = {'db': 'DOWN'}
                row['http'] = exc.code
            except Exception as exc:
                row = {'http': 0, 'db': 'DOWN', 'error': type(exc).__name__}
            row.update(epoch=start, completed=time.time(), latency_s=round(time.time()-start, 4))
            self.rows.append(row)
            self.stop_event.wait(max(0, 0.5-(time.time()-start)))
    def __exit__(self, *args):
        self.stop_event.set()
        self.thread.join(5)
        (E / (self.name + '.jsonl')).write_text(''.join(json.dumps(r)+'\n' for r in self.rows), encoding='utf-8')
    def summary(self, failure):
        after = [r for r in self.rows if r['epoch'] >= failure]
        failed = [r for r in after if r.get('db') != 'ok' or r['http'] != 200]
        success = next((r for r in after if r.get('db') == 'ok' and r['http'] == 200), None)
        return dict(samples=len(after), failed_requests=len(failed),
                    first_ok_s=round(success['completed']-failure, 3) if success else None,
                    last_failure_s=round(max(r['completed'] for r in failed)-failure, 3) if failed else 0,
                    max_latency_s=max((r['latency_s'] for r in after), default=0),
                    zones=sorted(set(r.get('zone', '?') for r in after)),
                    failure_utc=utc(failure))


def save():
    (E / 'results.json').write_text(json.dumps(RESULTS, indent=2), encoding='utf-8')


def stopped_at(service):
    cid = dc('ps', '-aq', service, show=False).strip()
    raw = run(['docker', 'inspect', cid, '--format', '{{.State.FinishedAt}}'], show=False).strip()
    return datetime.fromisoformat(raw.replace('Z', '+00:00')).timestamp()


def init_git():
    run(['git', 'init', '-b', 'main'])
    run(['git', 'config', 'user.name', 'Local Lab'])
    run(['git', 'config', 'user.email', 'lab@localhost'])


def task1():
    if (ROOT / '.git').exists():
        raise RuntimeError('Task 1 requires a fresh disposable copy without an existing .git directory. Existing history was not changed.')
    section('01-audit-before')
    password = (ROOT / 'secrets/app_db_password.txt').read_text().strip()
    (ROOT / '.env').write_text('APP_DB_PASSWORD=' + password + '\n', encoding='ascii')
    (ROOT / 'compose.override.yaml').write_text('services:\n  db-primary:\n    ports: ["127.0.0.1:15432:5432"]\n  web-b:\n    user: root\n    environment:\n      DB_PASSWORD: ${APP_DB_PASSWORD}\n', encoding='ascii')
    init_git()
    run(['git', 'add', '-A'])
    run(['git', 'add', '-f', 'secrets/app_db_password.txt', '.env'])
    run(['git', 'commit', '-m', 'Disposable audit exercise; never push this history'])
    dc('up', '-d')
    wait_ready()
    run([BASH, 'audit.sh'], ok=(1,))
    cid = dc('ps', '-q', 'db-primary', show=False).strip()
    run(['docker', 'inspect', cid, '--format', '{{json .HostConfig.PortBindings}}'])
    cid = dc('ps', '-q', 'web-b', show=False).strip()
    run(['docker', 'inspect', cid, '--format', '{{.Config.User}} {{json .Config.Env}}'])
    run(['git', 'ls-files', '--', '.env', 'secrets/'])
    run(['git', 'log', '--all', '--oneline', '--', '.env', 'secrets/'])
    section('02-rotation')
    new_password = secrets.token_hex(24)
    with Probe('rotation-probe') as probe:
        time.sleep(2)
        start = time.time()
        log('$ ALTER ROLE app PASSWORD [REDACTED]; then overwrite the existing secret file in place')
        sql("ALTER ROLE app PASSWORD '" + new_password + "';", show=False)
        with (ROOT / 'secrets/app_db_password.txt').open('w', encoding='ascii', newline='\n') as stream:
            stream.write(new_password + '\n')
        (ROOT / '.env').write_text('APP_DB_PASSWORD=' + new_password + '\n', encoding='ascii')
        time.sleep(6)
        dc('logs', '--tail=8', 'writer')
        dc('restart', 'writer')
        time.sleep(4)
    RESULTS['rotation'] = probe.summary(start)
    log(json.dumps(RESULTS['rotation'], indent=2))
    section('03-audit-after')
    (ROOT / 'compose.override.yaml').unlink()
    (ROOT / '.env').unlink()
    dc('up', '-d')
    wait_ready()
    finalize_security()


def finalize_security():
    section('03-audit-after')
    # This .git was created above for this exercise and has never had a remote.
    target = (ROOT / '.git').resolve()
    assert target.parent == ROOT.resolve() and target.name == '.git'
    def writable_retry(func, path, exc):
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        func(path)
    if target.exists():
        shutil.rmtree(target, onexc=writable_retry)
    log('Removed only the disposable, locally created .git history; no remote was configured.')
    init_git()
    run(['git', 'add', '-A'])
    run(['git', 'commit', '-m', 'Hardened local HA lab with no credential history'])
    run([BASH, 'audit.sh'])
    sql('SELECT usename, state, sync_state FROM pg_stat_replication;')
    save()


def task2():
    section('04-zone-drills')
    RESULTS['zones'] = []
    for service in ['web-a', 'web-b']:
        with Probe('zone-' + service) as probe:
            time.sleep(2)
            start = time.time()
            dc('kill', service)
            start = stopped_at(service)
            time.sleep(7)
        result = probe.summary(start)
        result.update(killed=service, expected='0 failed requests; two survivors after a, one after a+b')
        RESULTS['zones'].append(result)
        log(json.dumps(result, indent=2))
    dc('up', '-d', 'web-a', 'web-b')
    wait_ready()
    save()


def reset():
    dc('down', '-v', '--remove-orphans')
    with (ROOT / 'config/db_host').open('w', encoding='ascii', newline='\n') as stream:
        stream.write('db-primary\n')
    dc('up', '-d')
    wait_ready()
    for _ in range(60):
        try:
            if sql('SELECT pg_is_in_recovery();', 'db-replica', show=False) == 't':
                break
        except RuntimeError:
            pass
        time.sleep(1)
    else:
        raise RuntimeError('Replica did not become a standby')


def ack_ids():
    output = dc('logs', '--no-log-prefix', 'writer', show=False)
    rows=[]
    for line in output.splitlines():
        try:
            row=json.loads(line)
            if row.get('event') == 'ACK': rows.append(row)
        except ValueError:
            pass
    return rows


def task3():
    RESULTS['failover'] = []
    for number in [1, 2]:
        section('05-failover-' + str(number))
        reset()
        time.sleep(10)
        log('$ bash failover.sh &')
        with (E / ('failover-' + str(number) + '-steps.txt')).open('w', encoding='utf-8') as out:
            process = subprocess.Popen([BASH, 'failover.sh'], stdout=out, stderr=subprocess.STDOUT, text=True)
            with Probe('failover-' + str(number)) as probe:
                time.sleep(2)
                start = time.time()
                dc('kill', 'db-primary')
                start = stopped_at('db-primary')
                if process.wait(timeout=45) != 0:
                    raise RuntimeError('failover.sh failed')
                wait_ready()
                time.sleep(5)
        log((E / ('failover-' + str(number) + '-steps.txt')).read_text())
        acknowledgements = [r for r in ack_ids() if r['epoch'] <= start]
        present = set(map(int, sql('SELECT id FROM notes ORDER BY id;', 'db-replica').splitlines()))
        missing = sorted({r['id'] for r in acknowledgements} - present)
        result = probe.summary(start)
        result.update(run=number, acknowledged_before_failure=len(acknowledgements),
                      lost_acknowledged_rows=len(missing), missing_ids=missing,
                      expected='RTO <= 10 s, RPO 0 rows at this light load; async replication can lose rows')
        RESULTS['failover'].append(result)
        log(json.dumps(result, indent=2))
        dc('logs', '--tail=8', 'writer')
        save()


def task4():
    section('06-backup-restore')
    reset()
    # Fresh drills must not restore an archive from a previous database incarnation.
    dc('stop', 'backup')
    for path in (ROOT / 'backups').glob('*'):
        if path.is_file(): path.unlink()
    dc('up', '-d', 'backup')
    start = time.time()
    log('Starting required 10-minute writer run at ' + utc(start))
    RESULTS['backup_wait_started'] = utc(start)
    save()
    for minute in range(10):
        time.sleep(60)
        log('Writer minute ' + str(minute+1) + '/10; rows=' + sql('SELECT count(*) FROM notes;', show=False))
    dc('stop', 'writer', 'backup')
    before_ids = set(map(int, sql('SELECT id FROM notes ORDER BY id;').splitlines()))
    dumps = sorted((ROOT / 'backups').glob('*.dump'))
    if not dumps: raise RuntimeError('No completed backups')
    newest = dumps[-1]
    log('Completed archives retained: ' + ', '.join(p.name for p in dumps))
    dc('logs', '--tail=8', 'backup')
    with Probe('restore') as probe:
        time.sleep(1)
        deleted = time.time()
        log('DELETE issued at ' + utc(deleted))
        sql('DELETE FROM notes;')
        sql('SELECT count(*) FROM notes;')
        time.sleep(2)
        replicated_count = sql('SELECT count(*) FROM notes;', 'db-replica')
        log('Replica row count after DELETE: ' + replicated_count)
        sql('CREATE DATABASE app_restored OWNER app;')
        dc('cp', 'backups/' + newest.name, 'db-primary:/tmp/restore.dump')
        restore_start = time.time()
        dc('exec', '-T', 'db-primary', 'pg_restore', '-U', 'postgres', '-d', 'app_restored', '--no-owner', '/tmp/restore.dump')
        dc('exec','-T','db-primary','psql','-U','postgres','-d','app_restored','-v','ON_ERROR_STOP=1','-c','ALTER TABLE notes OWNER TO app;')
        restore_seconds = time.time()-restore_start
        # Stop all clients before swapping names; keep the old DB for examination.
        dc('stop', 'web-a', 'web-b', 'web-c')
        sql("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname IN ('app','app_restored') AND pid <> pg_backend_pid();", show=False)
        dc('exec','-T','db-primary','psql','-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1','-c','ALTER DATABASE app RENAME TO app_deleted;')
        dc('exec','-T','db-primary','psql','-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1','-c','ALTER DATABASE app_restored RENAME TO app;')
        dc('up','-d','web-a','web-b','web-c')
        wait_ready()
        time.sleep(3)
    restored_ids=set(map(int,sql('SELECT id FROM notes ORDER BY id;').splitlines()))
    # A response started while the DELETE command is being issued can still show
    # the original rows. Require the restored snapshot count after an empty response.
    empty_seen=min(r['completed'] for r in probe.rows if r['epoch'] >= deleted and r.get('rows') == 0)
    successes=[r for r in probe.rows if r['epoch'] >= empty_seen and r.get('rows') == len(restored_ids) and r.get('db') == 'ok']
    seen=successes[0]['completed']
    result=probe.summary(deleted)
    result.update(restore_point_archive=newest.name, rows_before=len(before_ids), rows_restored=len(restored_ids),
                  rows_lost=len(before_ids-restored_ids), delete_utc=utc(deleted),
                  user_data_restored_utc=utc(seen), data_rto_s=round(seen-deleted,3),
                  pg_restore_s=round(restore_seconds,3), writer_run_s=round(time.time()-start,1),
                  retained_dumps=len(dumps), delete_replicated_rows=replicated_count,
                  expected='RPO <= 120 s plus dump duration; RTO <= 60 s for this small local database')
    RESULTS['restore']=result
    log(json.dumps(result,indent=2))
    dc('up','-d','writer','backup')
    save()


if __name__ == '__main__':
    stage = sys.argv[1] if len(sys.argv)>1 else 'all'
    if (E / 'results.json').exists():
        RESULTS.update(json.loads((E / 'results.json').read_text()))
    if stage in ('1','all'): task1()
    if stage in ('2','all','remaining'): task2()
    if stage in ('3','all','remaining'): task3()
    if stage in ('4','all','remaining'): task4()
