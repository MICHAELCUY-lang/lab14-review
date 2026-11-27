from pathlib import Path
import psycopg


def connect(password=None):
    return psycopg.connect(
        host=Path('/config/db_host').read_text().strip(),
        dbname='app', user='app',
        password=password or Path('/run/secrets/app_db_password').read_text().strip(),
        connect_timeout=1, options='-c statement_timeout=1500',
    )
