import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'backend_django'))
from core_api.authentication import hash_password, verify_password  # noqa: E402

import sqlite3

DB = Path(__file__).resolve().parent.parent / 'foodshop.db'

conn = sqlite3.connect(str(DB))
for email in ('admin@harvestbasket.in', 'jack12@gmail.com'):
    row = conn.execute('SELECT id, password_hash, role FROM users WHERE email = ?', (email,)).fetchone()
    if not row:
        print(f'{email}: NOT FOUND')
        continue
    conn.execute('UPDATE users SET password_hash = ?, is_active = 1 WHERE email = ?',
                 (hash_password('12345'), email))
    conn.commit()
    stored = conn.execute('SELECT password_hash FROM users WHERE email = ?', (email,)).fetchone()[0]
    print(f'{email}: id={row[0]} role={row[2]} verify={verify_password("12345", stored)}')
conn.close()
