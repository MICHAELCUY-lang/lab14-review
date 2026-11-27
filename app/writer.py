import json
import os
import time
from pathlib import Path
from common import connect

# Retains the practice behavior: rotation requires restarting this writer.
password = Path('/run/secrets/app_db_password').read_text().strip()
while True:
    try:
        with connect(password) as db:
            row_id = db.execute('INSERT INTO notes(body) VALUES (%s) RETURNING id', ('registration order',)).fetchone()[0]
        print(json.dumps({'event': 'ACK', 'id': row_id, 'epoch': time.time()}), flush=True)
    except Exception as exc:
        print(json.dumps({'event': 'WRITE_FAILED', 'error': type(exc).__name__, 'epoch': time.time()}), flush=True)
    time.sleep(float(os.environ.get('WRITE_INTERVAL', '2')))
