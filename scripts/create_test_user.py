import hashlib
import secrets
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'backend_django'))
from core_api.authentication import hash_password, verify_password  # noqa: E402

DB = Path(__file__).resolve().parent.parent / 'foodshop.db'
EMAIL = 'jack12@gmail.com'
PASSWORD = '12345'

conn = sqlite3.connect(str(DB))
row = conn.execute('SELECT id, password_hash FROM users WHERE email = ?', (EMAIL,)).fetchone()
if row:
    conn.execute('UPDATE users SET password_hash = ?, is_active = 1, email_verified = 1 WHERE email = ?',
                 (hash_password(PASSWORD), EMAIL))
    uid = row[0]
    print(f'updated existing user id={uid}')
else:
    cur = conn.execute(
        """INSERT INTO users (full_name, email, phone, password_hash, role, is_active, email_verified, referral_code, reward_points)
           VALUES (?, ?, ?, ?, 'customer', 1, 1, ?, 0)""",
        ('Jack', EMAIL, '', hash_password(PASSWORD), 'JACK12'),
    )
    uid = cur.lastrowid
    conn.execute('INSERT INTO user_profiles (user_id) VALUES (?)', (uid,))
    print(f'created user id={uid}')
conn.commit()

stored = conn.execute('SELECT password_hash FROM users WHERE email = ?', (EMAIL,)).fetchone()[0]
print('verify_password:', verify_password(PASSWORD, stored))
conn.close()
