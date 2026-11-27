from pathlib import Path
import secrets

root = Path(__file__).resolve().parents[1]
for folder in ['secrets', 'backups', 'evidence']:
    (root / folder).mkdir(exist_ok=True)
for name in ['app_db_password', 'admin_password', 'repl_password']:
    path = root / 'secrets' / (name + '.txt')
    if not path.exists():
        path.write_text(secrets.token_hex(24) + '\n', encoding='ascii', newline='\n')
print('Local secret files ready; values are not printed.')
