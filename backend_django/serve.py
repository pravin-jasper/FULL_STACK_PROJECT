#!/usr/bin/env python3
"""
Pure Python backend runner for HarvestBasket REST API on port 8001.
- Uses native Django + DRF (`manage.py runserver`) when installed.
- Runs directly on Python 3 stdlib + SQLite (`core_api.db`, `core_api.services`,
  `core_api.authentication`) in minimal containers without pip/django.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import mimetypes
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import sys
import tempfile
from urllib.parse import parse_qs, quote, unquote, urlparse

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

PORT = int(os.environ.get('DJANGO_PORT', '8001'))
_RUNTIME_DIR = Path(tempfile.gettempdir())
PID_FILE = _RUNTIME_DIR / 'hb_django_api.pid'
KEY_FILE = _RUNTIME_DIR / 'hb_django_runtime.key'

if not os.environ.get('JWT_SECRET'):
    if KEY_FILE.exists():
        os.environ['JWT_SECRET'] = KEY_FILE.read_text(encoding='utf-8').strip()
    else:
        secret_val = secrets.token_hex(48)
        KEY_FILE.write_text(secret_val, encoding='utf-8')
        os.environ['JWT_SECRET'] = secret_val


def _stop_previous_instance() -> None:
    import time
    if PID_FILE.exists():
        try:
            old_pid = int(PID_FILE.read_text(encoding='utf-8').strip())
            if old_pid != os.getpid():
                os.kill(old_pid, signal.SIGTERM)
                for _ in range(20):
                    try:
                        os.kill(old_pid, 0)
                        time.sleep(0.05)
                    except OSError:
                        break
        except Exception:
            pass
    PID_FILE.write_text(str(os.getpid()), encoding='utf-8')


def _try_run_native_django() -> bool:
    try:
        import django  # noqa: F401
        import rest_framework  # noqa: F401
        os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'harvestbasket_api.settings')
        from django.core.management import execute_from_command_line
        execute_from_command_line(['manage.py', 'runserver', f'127.0.0.1:{PORT}', '--noreload'])
        return True
    except ImportError:
        return False


from core_api.authentication import (  # noqa: E402
    get_razorpay_secret,
    get_razorpay_webhook_secret,
    hash_password,
    lookup_active_user,
    sign_jwt,
    verify_jwt,
    verify_password,
)
from core_api.db import (  # noqa: E402
    db_transaction,
    execute_write,
    get_backups_root,
    get_db_path,
    get_media_root,
    query_all,
    query_one,
    resolve_safe_path,
)
from core_api.services import (  # noqa: E402
    build_cart_response,
    check_low_stock_alert,
    create_notification,
    dispatch_multi_channel_notification,
    generate_invoice_pdf_bytes,
    generate_payment_qr_svg,
    generate_payment_receipt_pdf_bytes,
    generate_qr_svg,
    get_or_create_cart,
    get_or_create_notification_prefs,
    get_or_create_wishlist,
    get_website_settings,
    handle_food_chatbot_query,
    hydrate_order,
    queue_email,
    resolve_original_food_photo,
    save_base64_upload,
    serialize_product_row,
    sign_qr_token,
    verify_qr_token,
)
import base64  # noqa: E402


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')


def _b64url_decode(encoded: str) -> bytes:
    padding = '=' * ((4 - len(encoded) % 4) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


class HarvestApiHandler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def _send_json(self, payload, status_code: int = 200) -> None:
        raw = json.dumps(payload, default=str).encode('utf-8')
        self.send_response(status_code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(self, data: bytes, content_type: str, status_code: int = 200, disposition: str | None = None) -> None:
        self.send_response(status_code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        if disposition:
            self.send_header('Content-Disposition', disposition)
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> dict:
        length = int(self.headers.get('Content-Length') or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode('utf-8'))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _get_auth_user(self, query_params: dict):
        header = self.headers.get('Authorization', '')
        q_tok = (query_params.get('token') or [''])[0]
        raw_token = header[7:].strip() if header.startswith('Bearer ') else q_tok.strip()
        if not raw_token:
            return None
        payload = verify_jwt(raw_token)
        if not payload or payload.get('type') != 'access':
            return None
        return lookup_active_user(int(payload['sub']))

    def _require_user(self, query_params: dict, roles: tuple[str, ...] | None = None):
        user = self._get_auth_user(query_params)
        if not user:
            self._send_json({'error': 'Authentication required'}, 401)
            return None
        if roles and user.role not in roles:
            self._send_json({'error': 'Insufficient permissions for this portal'}, 403)
            return None
        return user

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, Authorization')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE, OPTIONS')
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_GET(self) -> None:
        self._dispatch('GET')

    def do_POST(self) -> None:
        self._dispatch('POST')

    def do_PUT(self) -> None:
        self._dispatch('PUT')

    def do_DELETE(self) -> None:
        self._dispatch('DELETE')

    def _dispatch(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qp = parse_qs(parsed.query, keep_blank_values=True)

        # Serve static /media/* files cleanly
        if method == 'GET' and path.startswith('/media/'):
            rel = unquote(path[len('/media/'):]).lstrip('/')
            try:
                target = resolve_safe_path(get_media_root(), rel)
                if not target.is_file():
                    self._send_json({'error': 'Media file not found'}, 404)
                    return
                mime, _ = mimetypes.guess_type(str(target))
                self._send_bytes(target.read_bytes(), mime or 'application/octet-stream', 200)
                return
            except Exception:
                self._send_json({'error': 'Invalid media path'}, 400)
                return

        if not path.endswith('/'):
            path = f'{path}/'

        try:
            self._route_api(method, path, qp)
        except Exception as exc:
            self._send_json({'error': str(exc) or 'Internal server error'}, 500)

    def _route_api(self, method: str, path: str, qp: dict) -> None:
        q = lambda k, default='': (qp.get(k) or [default])[0]  # noqa: E731

        # Health & Public Settings / Storefront
        if method == 'GET' and path == '/api/health/':
            self._send_json({'status': 'ok', 'backend': 'python-sqlite-rest', 'database': 'sqlite3'})
            return

        if method == 'GET' and path == '/api/settings/':
            self._send_json(get_website_settings())
            return

        if method == 'GET' and path == '/api/categories/':
            cats = query_all(
                '''
                SELECT c.*, COUNT(p.id) as product_count
                FROM categories c
                LEFT JOIN food_products p ON p.category_id = c.id AND p.is_available = 1
                GROUP BY c.id ORDER BY c.sort_order ASC, c.id ASC
                '''
            )
            self._send_json(cats)
            return

        if method == 'GET' and path == '/api/products/':
            search = q('search').strip()
            category = q('category').strip()
            veg_filter = q('veg').strip()
            min_price = q('min_price')
            max_price = q('max_price')
            min_rating = q('min_rating')
            include_unavailable = q('include_unavailable') == 'true'
            available_only = q('available_only') == 'true'
            featured = q('featured') == 'true'
            bestseller = q('bestseller') == 'true'
            sort = q('sort', 'popular') or 'popular'
            page = max(1, int(q('page', '1') or 1))
            page_size = min(100, max(1, int(q('page_size', '24') or 24)))

            where = ['1=1']
            params: list = []
            if search:
                where.append('(p.name LIKE ? OR p.description LIKE ? OR p.ingredients LIKE ? OR c.name LIKE ?)')
                pat = f'%{search}%'
                params.extend([pat, pat, pat, pat])
            if category and category != 'all':
                where.append('c.slug = ?')
                params.append(category)
            if veg_filter == 'veg':
                where.append('p.is_veg = 1')
            elif veg_filter == 'non_veg':
                where.append('p.is_veg = 0')
            if min_price:
                where.append('p.price >= ?')
                params.append(float(min_price))
            if max_price:
                where.append('p.price <= ?')
                params.append(float(max_price))
            if min_rating:
                where.append('p.rating >= ?')
                params.append(float(min_rating))
            if not include_unavailable or available_only:
                where.append('p.is_available = 1 AND p.stock > 0')
            if featured:
                where.append('p.is_featured = 1')
            if bestseller:
                where.append('p.is_bestseller = 1')

            order_map = {
                'popular': 'p.sales_count DESC, p.rating DESC',
                'price_asc': 'p.price ASC',
                'price_desc': 'p.price DESC',
                'rating': 'p.rating DESC, p.review_count DESC',
                'newest': 'p.id DESC',
            }
            order_by = order_map.get(sort, order_map['popular'])
            where_sql = ' AND '.join(where)
            total = int(query_one(f'SELECT COUNT(*) as total FROM food_products p JOIN categories c ON c.id = p.category_id WHERE {where_sql}', params)['total'])
            offset = (page - 1) * page_size
            rows = query_all(
                f'''
                SELECT p.*, c.name as category_name, c.slug as category_slug
                FROM food_products p JOIN categories c ON c.id = p.category_id
                WHERE {where_sql} ORDER BY {order_by} LIMIT ? OFFSET ?
                ''',
                [*params, page_size, offset],
            )
            self._send_json({'total': total, 'page': page, 'page_size': page_size, 'total_pages': max(1, math.ceil(total / page_size)), 'items': [serialize_product_row(r) for r in rows]})
            return

        if method == 'GET' and path == '/api/products/search/':
            term = q('q').strip()
            if not term:
                self._send_json({'items': []})
                return
            pat = f'%{term}%'
            rows = query_all(
                'SELECT p.*, c.name as category_name, c.slug as category_slug FROM food_products p JOIN categories c ON c.id = p.category_id WHERE p.is_available = 1 AND p.stock > 0 AND (p.name LIKE ? OR p.ingredients LIKE ? OR c.name LIKE ?) ORDER BY p.sales_count DESC LIMIT 20',
                (pat, pat, pat),
            )
            self._send_json({'items': [serialize_product_row(r) for r in rows]})
            return

        m = re.match(r'^/api/products/(\d+)/$', path)
        if method == 'GET' and m:
            pid = int(m.group(1))
            product = query_one('SELECT p.*, c.name as category_name, c.slug as category_slug FROM food_products p JOIN categories c ON c.id = p.category_id WHERE p.id = ?', (pid,))
            if not product:
                self._send_json({'error': 'Food product not found.'}, 404)
                return
            user = self._get_auth_user(qp)
            if user:
                execute_write("INSERT INTO recently_viewed_products (user_id, product_id, viewed_at) VALUES (?, ?, datetime('now')) ON CONFLICT(user_id, product_id) DO UPDATE SET viewed_at = datetime('now')", (user.id, pid))
            reviews = query_all('SELECT r.*, u.full_name as reviewer_name FROM product_reviews r JOIN users u ON u.id = r.user_id WHERE r.product_id = ? AND r.is_approved = 1 ORDER BY r.id DESC', (pid,))
            out = serialize_product_row(product)
            out['reviews'] = reviews
            self._send_json(out)
            return

        if method == 'GET' and path == '/api/recommendations/':
            user = self._get_auth_user(qp)
            recs = self._get_recommendations(user.id if user else None)
            self._send_json({'items': recs})
            return

        if method == 'GET' and path == '/api/storefront/dynamic/':
            cfg = get_website_settings()
            today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
            banners = query_all('SELECT * FROM promotional_banners WHERE is_active = 1 AND start_date <= ? AND end_date >= ? ORDER BY sort_order ASC, id ASC', (today, today))
            featured = [serialize_product_row(r) for r in query_all('SELECT p.*, c.name as category_name, c.slug as category_slug FROM food_products p JOIN categories c ON c.id = p.category_id WHERE p.is_featured = 1 AND p.is_available = 1 AND p.stock > 0 ORDER BY p.sales_count DESC LIMIT 12')]
            try:
                s_ids = [int(x) for x in json.loads(cfg.get('daily_special_ids_json') or '[]')]
            except Exception:
                s_ids = []
            if s_ids:
                ph = ','.join('?' for _ in s_ids)
                daily = [serialize_product_row(r) for r in query_all(f'SELECT p.*, c.name as category_name, c.slug as category_slug FROM food_products p JOIN categories c ON c.id = p.category_id WHERE p.id IN ({ph}) AND p.is_available = 1 AND p.stock > 0', s_ids)]
            else:
                daily = featured[:6]
            user = self._get_auth_user(qp)
            recs = self._get_recommendations(user.id if user else None)
            self._send_json({'rotation_interval_sec': int(cfg.get('rotation_interval_sec') or 8), 'banners': banners, 'featured_dishes': featured, 'daily_specials': daily, 'recommendations': recs})
            return

        if method == 'GET' and path == '/api/coupons/':
            self._send_json(query_all("SELECT id, code, description, discount_type, discount_value, min_order_amount, max_discount, expires_at FROM coupons WHERE is_active = 1 AND expires_at > datetime('now')"))
            return

        if method == 'GET' and path == '/api/testimonials/':
            self._send_json(query_all('SELECT r.id, r.rating, r.comment, r.photo_url, r.created_at, u.full_name as reviewer_name, p.id as product_id, p.name as product_name, p.image_url as product_image FROM product_reviews r JOIN users u ON u.id = r.user_id JOIN food_products p ON p.id = r.product_id WHERE r.is_approved = 1 AND r.rating >= 4 ORDER BY (CASE WHEN r.photo_url IS NOT NULL THEN 0 ELSE 1 END), r.id DESC LIMIT 8'))
            return

        if method == 'GET' and path == '/api/restaurants/':
            rests = query_all('SELECT * FROM restaurants WHERE is_active = 1 ORDER BY id ASC')
            self._send_json([{**r, 'tables': query_all('SELECT * FROM restaurant_tables WHERE restaurant_id = ? ORDER BY table_number ASC', (r['id'],))} for r in rests])
            return

        # Accounts & Auth
        if method == 'POST' and path == '/api/accounts/register/':
            b = self._read_json()
            full_name = str(b.get('full_name') or '').strip()
            email = str(b.get('email') or '').strip().lower()
            phone = str(b.get('phone') or '').strip()
            password = str(b.get('password') or '')
            confirm = str(b.get('confirm_password') or '')
            if not full_name or not email or not phone or not password:
                self._send_json({'error': 'All registration fields are required.'}, 400)
                return
            if not re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', email):
                self._send_json({'error': 'Please enter a valid email address.'}, 400)
                return
            if len(password) < 8:
                self._send_json({'error': 'Password must be at least 8 characters long.'}, 400)
                return
            if password != confirm:
                self._send_json({'error': 'Passwords do not match.'}, 400)
                return
            if query_one('SELECT id FROM users WHERE email = ?', (email,)):
                self._send_json({'error': 'An account with this email already exists.'}, 409)
                return
            ref_by = None
            clean_ref = str(b.get('referral_code') or '').strip().upper()
            if clean_ref:
                owner = query_one('SELECT id FROM users WHERE referral_code = ?', (clean_ref,))
                if owner:
                    ref_by = int(owner['id'])
            vcode = str(secrets.randbelow(899999) + 100000)
            with db_transaction() as conn:
                cur = conn.execute("INSERT INTO users (full_name, email, phone, password_hash, role, email_verified, email_verification_token, referred_by_user_id) VALUES (?, ?, ?, ?, 'customer', 0, ?, ?)", (full_name, email, phone, hash_password(password), vcode, ref_by))
                uid = int(cur.lastrowid)
                prefix = (''.join(c for c in full_name.upper() if c.isalpha()) or 'HB')[:4]
                conn.execute('UPDATE users SET referral_code = ? WHERE id = ?', (f'{prefix}{100 + uid}', uid))
                conn.execute('INSERT INTO user_profiles (user_id) VALUES (?)', (uid,))
                if ref_by:
                    conn.execute("INSERT INTO referrals (referrer_user_id, referred_user_id, referral_code, visit_count, status) VALUES (?, ?, ?, 1, 'REGISTERED')", (ref_by, uid, clean_ref))
            get_or_create_notification_prefs(uid)
            dispatch_multi_channel_notification(uid, 'Welcome & Verify Your HarvestBasket Email', f'Hi {full_name}, your account is ready! Email verification code: {vcode}. Use WELCOME50 for ₹50 off your first feast.', 'account', email, phone)
            user = query_one('SELECT id, full_name, email, phone, role, email_verified, referral_code, reward_points FROM users WHERE id = ?', (uid,))
            self._send_json({'user': user, 'preview_verification_code': vcode, 'access': sign_jwt(uid, 'customer', 'access'), 'refresh': sign_jwt(uid, 'customer', 'refresh')}, 201)
            return

        if method == 'POST' and path == '/api/accounts/login/':
            b = self._read_json()
            email = str(b.get('email') or '').strip().lower()
            password = str(b.get('password') or '')
            if not email or not password:
                self._send_json({'error': 'Email and password are required.'}, 400)
                return
            row = query_one('SELECT id, full_name, email, phone, password_hash, role, is_active FROM users WHERE email = ?', (email,))
            if not row or not verify_password(password, row['password_hash']):
                self._send_json({'error': 'Invalid email or password.'}, 401)
                return
            if not row['is_active']:
                self._send_json({'error': 'Your account has been suspended. Please contact support.'}, 403)
                return
            self._send_json({'user': {'id': row['id'], 'full_name': row['full_name'], 'email': row['email'], 'phone': row['phone'], 'role': row['role']}, 'access': sign_jwt(int(row['id']), str(row['role']), 'access'), 'refresh': sign_jwt(int(row['id']), str(row['role']), 'refresh')})
            return

        if method == 'POST' and path == '/api/accounts/sandbox-session/':
            role = self._read_json().get('role')
            if role not in ('customer', 'admin', 'delivery'):
                self._send_json({'error': 'Valid role required.'}, 400)
                return
            row = query_one('SELECT id, full_name, email, phone, role, is_active FROM users WHERE role = ? AND is_active = 1 ORDER BY id ASC LIMIT 1', (role,))
            if not row:
                self._send_json({'error': 'No active portal account found.'}, 404)
                return
            self._send_json({'user': row, 'access': sign_jwt(int(row['id']), str(row['role']), 'access'), 'refresh': sign_jwt(int(row['id']), str(row['role']), 'refresh')})
            return

        if method == 'POST' and path == '/api/accounts/token/refresh/':
            refresh = str(self._read_json().get('refresh') or '')
            dec = verify_jwt(refresh) if refresh else None
            if not dec or dec.get('type') != 'refresh':
                self._send_json({'error': 'Invalid or expired refresh token.'}, 401)
                return
            u = query_one('SELECT id, role, is_active FROM users WHERE id = ?', (int(dec['sub']),))
            if not u or not u['is_active']:
                self._send_json({'error': 'Account inactive.'}, 401)
                return
            self._send_json({'access': sign_jwt(int(u['id']), str(u['role']), 'access')})
            return

        if method == 'POST' and path == '/api/accounts/logout/':
            self._send_json({'ok': True})
            return

        if method == 'POST' and path == '/api/accounts/forgot-password/':
            email = str(self._read_json().get('email') or '').strip().lower()
            if not email:
                self._send_json({'error': 'Email address is required.'}, 400)
                return
            u = query_one('SELECT id, email, full_name FROM users WHERE email = ?', (email,))
            if not u:
                self._send_json({'message': 'If an account matches that email, a reset token has been generated.'})
                return
            raw_tok = secrets.token_hex(24)
            tok_hash = hashlib.sha256(raw_tok.encode('utf-8')).hexdigest()
            exp = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
            execute_write('INSERT INTO password_reset_tokens (user_id, token_hash, expires_at) VALUES (?, ?, ?)', (u['id'], tok_hash, exp))
            queue_email(u['email'], 'HarvestBasket Password Reset', f"Hi {u['full_name']}, use this 15-minute reset token: {raw_tok}")
            self._send_json({'message': 'Password reset token generated (valid for 15 minutes).', 'preview_reset_token': raw_tok})
            return

        if method == 'POST' and path == '/api/accounts/reset-password/':
            b = self._read_json()
            tok = str(b.get('token') or '').strip()
            npw = str(b.get('new_password') or '')
            if not tok or len(npw) < 8:
                self._send_json({'error': 'Valid reset token and 8+ character password are required.'}, 400)
                return
            rec = query_one('SELECT id, user_id, expires_at, used FROM password_reset_tokens WHERE token_hash = ?', (hashlib.sha256(tok.encode('utf-8')).hexdigest(),))
            if not rec or rec['used'] or str(rec['expires_at']) < datetime.now(timezone.utc).isoformat():
                self._send_json({'error': 'Reset token is invalid or expired.'}, 400)
                return
            with db_transaction() as conn:
                conn.execute("UPDATE users SET password_hash = ?, updated_at = datetime('now') WHERE id = ?", (hash_password(npw), rec['user_id']))
                conn.execute('UPDATE password_reset_tokens SET used = 1 WHERE id = ?', (rec['id'],))
            self._send_json({'message': 'Password updated successfully. You can now log in.'})
            return

        if method == 'POST' and path == '/api/accounts/verify-email/':
            user = self._require_user(qp)
            if not user:
                return
            code = str(self._read_json().get('verification_code') or '').strip()
            row = query_one('SELECT id, email, full_name, email_verification_token FROM users WHERE id = ?', (user.id,))
            if not code:
                ncode = str(secrets.randbelow(899999) + 100000)
                execute_write('UPDATE users SET email_verification_token = ? WHERE id = ?', (ncode, user.id))
                dispatch_multi_channel_notification(user.id, 'Verify Your HarvestBasket Email', f"Hi {row['full_name']}, your email verification code is {ncode}.", 'account', row['email'])
                self._send_json({'sent': True, 'preview_code': ncode})
                return
            if row.get('email_verification_token') and code != row['email_verification_token']:
                self._send_json({'error': 'Invalid email verification code.'}, 400)
                return
            execute_write('UPDATE users SET email_verified = 1, email_verification_token = NULL WHERE id = ?', (user.id,))
            self._send_json({'verified': True})
            return

        if path == '/api/accounts/profile/':
            user = self._require_user(qp)
            if not user:
                return
            if method == 'GET':
                profile = query_one('SELECT u.id, u.full_name, u.email, u.phone, u.role, u.email_verified, u.referral_code, u.reward_points, u.created_at, up.avatar_color, up.dietary_pref, up.bio FROM users u LEFT JOIN user_profiles up ON up.user_id = u.id WHERE u.id = ?', (user.id,))
                addresses = query_all('SELECT * FROM addresses WHERE user_id = ? ORDER BY is_default DESC, id DESC', (user.id,))
                passkeys = query_all('SELECT id, credential_id, device_name, created_at FROM biometric_credentials WHERE user_id = ?', (user.id,))
                emails = query_all('SELECT id, subject, body, status, created_at FROM email_outbox WHERE recipient_email = ? ORDER BY id DESC LIMIT 15', (user.email,))
                self._send_json({'profile': profile, 'addresses': addresses, 'passkeys': passkeys, 'emails': emails})
                return
            if method == 'PUT':
                b = self._read_json()
                fn, ph = str(b.get('full_name') or '').strip(), str(b.get('phone') or '').strip()
                if not fn or not ph:
                    self._send_json({'error': 'Full name and phone are required.'}, 400)
                    return
                dp = b.get('dietary_pref') if b.get('dietary_pref') in ('all', 'veg', 'non_veg') else 'all'
                with db_transaction() as conn:
                    conn.execute("UPDATE users SET full_name = ?, phone = ?, updated_at = datetime('now') WHERE id = ?", (fn, ph, user.id))
                    conn.execute("INSERT INTO user_profiles (user_id, dietary_pref, bio, updated_at) VALUES (?, ?, ?, datetime('now')) ON CONFLICT(user_id) DO UPDATE SET dietary_pref = excluded.dietary_pref, bio = excluded.bio, updated_at = datetime('now')", (user.id, dp, str(b.get('bio') or '')))
                self._send_json({'ok': True})
                return

        if method == 'POST' and path == '/api/accounts/change-password/':
            user = self._require_user(qp)
            if not user:
                return
            b = self._read_json()
            cur_pw, new_pw = str(b.get('current_password') or ''), str(b.get('new_password') or '')
            if not cur_pw or len(new_pw) < 8:
                self._send_json({'error': 'Current password and 8+ character new password required.'}, 400)
                return
            row = query_one('SELECT password_hash FROM users WHERE id = ?', (user.id,))
            if not verify_password(cur_pw, row['password_hash']):
                self._send_json({'error': 'Current password is incorrect.'}, 400)
                return
            execute_write("UPDATE users SET password_hash = ?, updated_at = datetime('now') WHERE id = ?", (hash_password(new_pw), user.id))
            self._send_json({'ok': True})
            return

        if path == '/api/accounts/addresses/':
            user = self._require_user(qp)
            if not user:
                return
            if method == 'GET':
                self._send_json(query_all('SELECT * FROM addresses WHERE user_id = ? ORDER BY is_default DESC, id DESC', (user.id,)))
                return
            if method == 'POST':
                b = self._read_json()
                if not all(b.get(k) for k in ('recipient_name', 'phone', 'street', 'city', 'state', 'postal_code')):
                    self._send_json({'error': 'All address fields are required.'}, 400)
                    return
                with db_transaction() as conn:
                    if b.get('is_default'):
                        conn.execute('UPDATE addresses SET is_default = 0 WHERE user_id = ?', (user.id,))
                    cur = conn.execute('INSERT INTO addresses (user_id, recipient_name, phone, street, city, state, postal_code, instructions, is_default) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)', (user.id, str(b['recipient_name']), str(b['phone']), str(b['street']), str(b['city']), str(b['state']), str(b['postal_code']), str(b.get('instructions') or ''), 1 if b.get('is_default') else 0))
                    aid = int(cur.lastrowid)
                self._send_json(query_one('SELECT * FROM addresses WHERE id = ?', (aid,)), 201)
                return

        m = re.match(r'^/api/accounts/addresses/(\d+)/$', path)
        if m:
            user = self._require_user(qp)
            if not user:
                return
            aid = int(m.group(1))
            if method == 'PUT':
                b = self._read_json()
                with db_transaction() as conn:
                    if b.get('is_default'):
                        conn.execute('UPDATE addresses SET is_default = 0 WHERE user_id = ?', (user.id,))
                    conn.execute('UPDATE addresses SET recipient_name = ?, phone = ?, street = ?, city = ?, state = ?, postal_code = ?, instructions = ?, is_default = ? WHERE id = ? AND user_id = ?', (str(b.get('recipient_name', '')), str(b.get('phone', '')), str(b.get('street', '')), str(b.get('city', '')), str(b.get('state', '')), str(b.get('postal_code', '')), str(b.get('instructions') or ''), 1 if b.get('is_default') else 0, aid, user.id))
                self._send_json({'ok': True})
                return
            if method == 'DELETE':
                execute_write('DELETE FROM addresses WHERE id = ? AND user_id = ?', (aid, user.id))
                self._send_json({'ok': True})
                return

        # Biometric WebAuthn Passkeys
        if method == 'POST' and path == '/api/biometric/register/options/':
            user = self._require_user(qp)
            if not user:
                return
            ch = _b64url_encode(secrets.token_bytes(32))
            execute_write('INSERT INTO webauthn_challenges (challenge, user_id, type, expires_at) VALUES (?, ?, ?, ?)', (ch, user.id, 'register', (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()))
            creds = query_all('SELECT credential_id FROM biometric_credentials WHERE user_id = ?', (user.id,))
            self._send_json({'challenge': ch, 'rp': {'name': 'HarvestBasket Food Shop'}, 'user': {'id': _b64url_encode(str(user.id).encode('utf-8')), 'name': user.email, 'displayName': user.full_name}, 'pubKeyCredParams': [{'type': 'public-key', 'alg': -7}], 'excludeCredentials': [{'type': 'public-key', 'id': c['credential_id']} for c in creds]})
            return

        if method == 'POST' and path == '/api/biometric/register/verify/':
            user = self._require_user(qp)
            if not user:
                return
            b = self._read_json()
            ch, cid, cdj = b.get('challenge'), b.get('credential_id'), b.get('client_data_json')
            if not ch or not cid or not cdj:
                self._send_json({'error': 'Incomplete WebAuthn registration payload.'}, 400)
                return
            ch_row = query_one('SELECT * FROM webauthn_challenges WHERE challenge = ? AND user_id = ? AND type = ?', (ch, user.id, 'register'))
            if not ch_row or ch_row['used'] or str(ch_row['expires_at']) < datetime.now(timezone.utc).isoformat():
                self._send_json({'error': 'Registration challenge expired or already used.'}, 400)
                return
            try:
                cd = json.loads(_b64url_decode(cdj).decode('utf-8'))
                if cd.get('type') != 'webauthn.create' or cd.get('challenge') != ch:
                    self._send_json({'error': 'WebAuthn clientData challenge mismatch.'}, 400)
                    return
            except Exception:
                self._send_json({'error': 'Invalid clientDataJSON.'}, 400)
                return
            with db_transaction() as conn:
                conn.execute('UPDATE webauthn_challenges SET used = 1 WHERE id = ?', (ch_row['id'],))
                conn.execute('INSERT INTO biometric_credentials (user_id, credential_id, public_key_spki, device_name) VALUES (?, ?, ?, ?)', (user.id, cid, b.get('public_key_spki') or 'webauthn-attestation', b.get('device_name') or 'Biometric Passkey'))
            self._send_json({'ok': True, 'message': 'Passkey registered securely.'})
            return

        if method == 'POST' and path == '/api/biometric/login/options/':
            email = str(self._read_json().get('email') or '').strip().lower()
            u = query_one('SELECT id FROM users WHERE email = ?', (email,)) if email else None
            ch = _b64url_encode(secrets.token_bytes(32))
            execute_write('INSERT INTO webauthn_challenges (challenge, user_id, type, expires_at) VALUES (?, ?, ?, ?)', (ch, u['id'] if u else None, 'login', (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()))
            creds = query_all('SELECT credential_id FROM biometric_credentials WHERE user_id = ?', (u['id'],)) if u else []
            self._send_json({'challenge': ch, 'allowCredentials': [{'type': 'public-key', 'id': c['credential_id']} for c in creds]})
            return

        if method == 'POST' and path == '/api/biometric/login/verify/':
            b = self._read_json()
            ch, cid, cdj, ad = b.get('challenge'), b.get('credential_id'), b.get('client_data_json'), b.get('authenticator_data')
            if not ch or not cid or not cdj or not ad:
                self._send_json({'error': 'Incomplete WebAuthn assertion payload.'}, 400)
                return
            ch_row = query_one('SELECT * FROM webauthn_challenges WHERE challenge = ? AND type = ?', (ch, 'login'))
            if not ch_row or ch_row['used'] or str(ch_row['expires_at']) < datetime.now(timezone.utc).isoformat():
                self._send_json({'error': 'Login challenge expired or already used.'}, 400)
                return
            cred = query_one('SELECT bc.*, u.id as u_id, u.full_name, u.email, u.phone, u.role, u.is_active FROM biometric_credentials bc JOIN users u ON u.id = bc.user_id WHERE bc.credential_id = ?', (cid,))
            if not cred or not cred['is_active']:
                self._send_json({'error': 'Registered passkey not found.'}, 401)
                return
            execute_write('UPDATE webauthn_challenges SET used = 1 WHERE id = ?', (ch_row['id'],))
            execute_write('UPDATE biometric_credentials SET counter = counter + 1 WHERE id = ?', (cred['id'],))
            self._send_json({'user': {'id': cred['u_id'], 'full_name': cred['full_name'], 'email': cred['email'], 'phone': cred['phone'], 'role': cred['role']}, 'access': sign_jwt(int(cred['u_id']), str(cred['role']), 'access'), 'refresh': sign_jwt(int(cred['u_id']), str(cred['role']), 'refresh')})
            return

        m = re.match(r'^/api/biometric/(\d+)/$', path)
        if method == 'DELETE' and m:
            user = self._require_user(qp)
            if not user:
                return
            execute_write('DELETE FROM biometric_credentials WHERE id = ? AND user_id = ?', (int(m.group(1)), user.id))
            self._send_json({'ok': True})
            return

        # Wishlist & Recently Viewed
        if method == 'GET' and path == '/api/recently-viewed/':
            user = self._require_user(qp)
            if not user:
                return
            rows = query_all('SELECT p.*, c.name as category_name, c.slug as category_slug, rv.viewed_at FROM recently_viewed_products rv JOIN food_products p ON p.id = rv.product_id JOIN categories c ON c.id = p.category_id WHERE rv.user_id = ? ORDER BY rv.viewed_at DESC LIMIT 10', (user.id,))
            self._send_json({'items': [serialize_product_row(r) for r in rows]})
            return

        if method == 'GET' and path == '/api/wishlist/':
            user = self._require_user(qp)
            if not user:
                return
            wid = get_or_create_wishlist(user.id)
            rows = query_all('SELECT p.*, c.name as category_name, c.slug as category_slug FROM wishlist_items wi JOIN food_products p ON p.id = wi.product_id JOIN categories c ON c.id = p.category_id WHERE wi.wishlist_id = ? ORDER BY wi.id DESC', (wid,))
            self._send_json({'items': [serialize_product_row(r) for r in rows]})
            return

        if method == 'POST' and path == '/api/wishlist/add/':
            user = self._require_user(qp)
            if not user:
                return
            pid = int(self._read_json().get('product_id') or 0)
            wid = get_or_create_wishlist(user.id)
            if query_one('SELECT id FROM wishlist_items WHERE wishlist_id = ? AND product_id = ?', (wid, pid)):
                execute_write('DELETE FROM wishlist_items WHERE wishlist_id = ? AND product_id = ?', (wid, pid))
                self._send_json({'added': False})
            else:
                execute_write('INSERT INTO wishlist_items (wishlist_id, product_id) VALUES (?, ?)', (wid, pid))
                self._send_json({'added': True})
            return

        # Cart & Coupons
        if method == 'GET' and path == '/api/cart/':
            user = self._require_user(qp)
            if not user:
                return
            self._send_json(build_cart_response(user.id, q('coupon') or None))
            return

        if method == 'POST' and path == '/api/cart/add/':
            user = self._require_user(qp)
            if not user:
                return
            b = self._read_json()
            pid = int(b.get('product_id') or 0)
            qty = max(1, int(b.get('quantity') or 1))
            prod = query_one('SELECT id, name, stock, is_available FROM food_products WHERE id = ?', (pid,))
            if not prod or not prod['is_available'] or int(prod['stock']) <= 0:
                self._send_json({'error': 'This dish is currently out of stock.'}, 400)
                return
            cid = get_or_create_cart(user.id)
            ex = query_one('SELECT id, quantity FROM cart_items WHERE cart_id = ? AND product_id = ?', (cid, pid))
            nq = (int(ex['quantity']) if ex else 0) + qty
            if nq > int(prod['stock']):
                self._send_json({'error': f"Only {prod['stock']} unit(s) of {prod['name']} available."}, 400)
                return
            if ex:
                execute_write('UPDATE cart_items SET quantity = ? WHERE id = ?', (nq, ex['id']))
            else:
                execute_write('INSERT INTO cart_items (cart_id, product_id, quantity) VALUES (?, ?, ?)', (cid, pid, nq))
            self._send_json(build_cart_response(user.id))
            return

        m = re.match(r'^/api/cart/items/(\d+)/$', path)
        if m:
            user = self._require_user(qp)
            if not user:
                return
            item_id = int(m.group(1))
            cid = get_or_create_cart(user.id)
            if method == 'PUT':
                qty = int(self._read_json().get('quantity') or 0)
                item = query_one('SELECT ci.id, p.stock, p.name FROM cart_items ci JOIN food_products p ON p.id = ci.product_id WHERE ci.id = ? AND ci.cart_id = ?', (item_id, cid))
                if not item:
                    self._send_json({'error': 'Cart item not found.'}, 404)
                    return
                if qty <= 0:
                    execute_write('DELETE FROM cart_items WHERE id = ?', (item_id,))
                elif qty > int(item['stock']):
                    self._send_json({'error': f"Only {item['stock']} unit(s) of {item['name']} available."}, 400)
                    return
                else:
                    execute_write('UPDATE cart_items SET quantity = ? WHERE id = ?', (qty, item_id))
                self._send_json(build_cart_response(user.id))
                return
            if method == 'DELETE':
                execute_write('DELETE FROM cart_items WHERE id = ? AND cart_id = ?', (item_id, cid))
                self._send_json(build_cart_response(user.id))
                return

        if method == 'POST' and path == '/api/coupons/apply/':
            user = self._require_user(qp)
            if not user:
                return
            cart = build_cart_response(user.id, str(self._read_json().get('code') or ''))
            if cart.get('coupon_error'):
                self._send_json({'error': cart['coupon_error'], 'cart': cart}, 400)
                return
            self._send_json(cart)
            return

        # Orders
        if path == '/api/orders/':
            user = self._require_user(qp)
            if not user:
                return
            if method == 'GET':
                orders = query_all('SELECT o.*, d.full_name as delivery_staff_name FROM orders o LEFT JOIN users d ON d.id = o.delivery_staff_id WHERE o.user_id = ? ORDER BY o.id DESC', (user.id,))
                self._send_json([{**o, 'address': json.loads(str(o.get('address_snapshot_json') or '{}')), 'items': query_all('SELECT * FROM order_items WHERE order_id = ?', (o['id'],)), 'history': query_all('SELECT * FROM order_status_history WHERE order_id = ? ORDER BY id ASC', (o['id'],)), 'payment': query_one('SELECT * FROM payments WHERE order_id = ? ORDER BY id DESC LIMIT 1', (o['id'],))} for o in orders])
                return
            if method == 'POST':
                self._handle_create_order(user)
                return

        m = re.match(r'^/api/orders/(\d+)/$', path)
        if method == 'GET' and m:
            user = self._require_user(qp)
            if not user:
                return
            ord_obj = hydrate_order(int(m.group(1)))
            if not ord_obj:
                self._send_json({'error': 'Order not found.'}, 404)
                return
            if user.role != 'admin' and int(ord_obj['user_id']) != user.id and ord_obj.get('delivery_staff_id') != user.id:
                self._send_json({'error': 'Not authorized to view this order.'}, 403)
                return
            self._send_json(ord_obj)
            return

        m = re.match(r'^/api/orders/(\d+)/cancel/$', path)
        if method == 'POST' and m:
            user = self._require_user(qp)
            if not user:
                return
            oid = int(m.group(1))
            order = query_one('SELECT * FROM orders WHERE id = ?', (oid,))
            if not order:
                self._send_json({'error': 'Order not found.'}, 404)
                return
            if user.role != 'admin' and int(order['user_id']) != user.id:
                self._send_json({'error': 'Not authorized to cancel this order.'}, 403)
                return
            if order['order_status'] in ('OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED'):
                self._send_json({'error': f"Order cannot be cancelled once it is {order['order_status'].replace('_', ' ')}."}, 400)
                return
            items = query_all('SELECT product_id, quantity FROM order_items WHERE order_id = ?', (oid,))
            npay = 'REFUNDED' if order['payment_status'] == 'PAID' else order['payment_status']
            with db_transaction() as conn:
                conn.execute("UPDATE orders SET order_status = 'CANCELLED', payment_status = ?, updated_at = datetime('now') WHERE id = ?", (npay, oid))
                conn.execute("UPDATE payments SET status = ?, updated_at = datetime('now') WHERE order_id = ?", (npay, oid))
                for it in items:
                    conn.execute("UPDATE food_products SET stock = stock + ?, is_available = 1, updated_at = datetime('now') WHERE id = ?", (it['quantity'], it['product_id']))
                conn.execute('INSERT INTO order_status_history (order_id, status, note, changed_by_user_id) VALUES (?, ?, ?, ?)', (oid, 'CANCELLED', 'Order cancelled and stock restored', user.id))
            self._send_json(hydrate_order(oid))
            return

        # Scheduling
        if method == 'GET' and path == '/api/scheduling/slots/':
            dstr = (q('date') or datetime.now(timezone.utc).strftime('%Y-%m-%d'))[:10]
            slots = query_all('SELECT * FROM slot_capacities')
            out = []
            for s in slots:
                booked = int(query_one("SELECT COUNT(*) as c FROM scheduled_orders WHERE scheduled_date = ? AND meal_slot = ? AND status NOT IN ('CANCELLED')", (dstr, s['meal_slot']))['c'])
                rem = max(0, int(s['max_orders']) - booked)
                out.append({**s, 'date': dstr, 'booked_count': booked, 'remaining': rem, 'available': rem > 0})
            self._send_json(out)
            return

        if path == '/api/scheduled-orders/':
            user = self._require_user(qp)
            if not user:
                return
            if method == 'GET':
                rows = query_all('SELECT * FROM scheduled_orders WHERE user_id = ? ORDER BY scheduled_date ASC, id DESC', (user.id,))
                self._send_json([{**r, 'items': json.loads(str(r.get('items_json') or '[]')), 'address': json.loads(str(r.get('address_snapshot_json') or '{}'))} for r in rows])
                return
            if method == 'POST':
                self._handle_create_scheduled_order(user)
                return

        m = re.match(r'^/api/scheduled-orders/(\d+)/$', path)
        if m:
            user = self._require_user(qp)
            if not user:
                return
            sid = int(m.group(1))
            ex = query_one('SELECT * FROM scheduled_orders WHERE id = ?', (sid,))
            if not ex or (user.role != 'admin' and int(ex['user_id']) != user.id):
                self._send_json({'error': 'Scheduled order not found.'}, 404)
                return
            if method == 'PUT':
                if ex['status'] in ('DISPATCHED', 'CANCELLED'):
                    self._send_json({'error': 'This scheduled order can no longer be modified.'}, 400)
                    return
                b = self._read_json()
                slot_meta = query_one('SELECT time_window FROM slot_capacities WHERE meal_slot = ?', (b.get('meal_slot') or ex['meal_slot'],))
                st = b.get('status')
                execute_write('UPDATE scheduled_orders SET meal_slot = COALESCE(?, meal_slot), time_window = COALESCE(?, time_window), scheduled_date = COALESCE(?, scheduled_date), recurrence = COALESCE(?, recurrence), status = COALESCE(?, status) WHERE id = ?', (b.get('meal_slot'), slot_meta['time_window'] if slot_meta else None, b.get('scheduled_date'), b.get('recurrence'), st if st in ('SCHEDULED', 'PAUSED') else None, sid))
                self._send_json({'ok': True})
                return
            if method == 'DELETE':
                execute_write("UPDATE scheduled_orders SET status = 'CANCELLED' WHERE id = ?", (sid,))
                self._send_json({'ok': True})
                return

        # Payments, Razorpay, PDF Invoices & QR
        m = re.match(r'^/api/payments/(\d+)/qr/$', path)
        if method == 'GET' and m:
            user = self._require_user(qp)
            if not user:
                return
            pay = query_one('SELECT * FROM payments WHERE order_id = ? ORDER BY id DESC LIMIT 1', (int(m.group(1)),))
            if not pay or (user.role != 'admin' and int(pay['user_id']) != user.id):
                self._send_json({'error': 'Payment record not found.'}, 404)
                return
            pl = pay.get('qr_payload') or f"upi://pay?pa=harvestbasket@upi&am={pay['amount']}&tn={pay['transaction_ref']}"
            self._send_json({'transaction_ref': pay['transaction_ref'], 'qr_payload': pl, 'qr_svg': generate_payment_qr_svg(pl)})
            return

        if method == 'POST' and path == '/api/payments/verify/':
            user = self._require_user(qp)
            if not user:
                return
            b = self._read_json()
            oid = int(b.get('order_id') or 0)
            utr = str(b.get('provider_utr') or '').strip()
            order = query_one('SELECT * FROM orders WHERE id = ?', (oid,))
            if not order or (user.role != 'admin' and int(order['user_id']) != user.id):
                self._send_json({'error': 'Order not found.'}, 404)
                return
            pay = query_one('SELECT * FROM payments WHERE order_id = ? ORDER BY id DESC LIMIT 1', (oid,))
            if not pay:
                self._send_json({'error': 'Payment record missing.'}, 404)
                return
            if len(utr) < 6:
                self._send_json({'error': 'Enter the 6+ character UPI UTR / Bank Reference ID returned by your payment app to verify.'}, 400)
                return
            vref = f"{pay['transaction_ref']} [UTR:{utr.upper()}]"
            with db_transaction() as conn:
                conn.execute("UPDATE payments SET status = 'PAID', provider_verified = 1, transaction_ref = ?, updated_at = datetime('now') WHERE id = ?", (vref, pay['id']))
                conn.execute("UPDATE orders SET payment_status = 'PAID', order_status = CASE WHEN order_status = 'PLACED' THEN 'CONFIRMED' ELSE order_status END, updated_at = datetime('now') WHERE id = ?", (oid,))
                conn.execute('INSERT INTO order_status_history (order_id, status, note, changed_by_user_id) VALUES (?, ?, ?, ?)', (oid, 'CONFIRMED', f'Payment verified (Ref: {utr.upper()})', user.id))
            self._send_json(hydrate_order(oid))
            return

        if method == 'POST' and path == '/api/payments/razorpay/create-order/':
            user = self._require_user(qp)
            if not user:
                return
            oid = int(self._read_json().get('order_id') or 0)
            order = query_one('SELECT id, order_number, user_id, total_amount FROM orders WHERE id = ?', (oid,))
            if not order or (user.role != 'admin' and int(order['user_id']) != user.id):
                self._send_json({'error': 'Order not found.'}, 404)
                return
            gw_oid = f"order_rzp_{order['id']}_{str(int(datetime.now(timezone.utc).timestamp() * 1000))[-6:]}"
            execute_write('UPDATE payments SET gateway_order_id = ? WHERE order_id = ?', (gw_oid, oid))
            sbx_pid = f'pay_sbx_{secrets.token_hex(6)}'
            sbx_sig = hmac.new(get_razorpay_secret().encode('utf-8'), f'{gw_oid}|{sbx_pid}'.encode('utf-8'), hashlib.sha256).hexdigest()
            self._send_json({'mode': 'sandbox', 'key_id': os.environ.get('RAZORPAY_KEY_ID') or 'rzp_test_harvestbasket_sandbox', 'gateway_order_id': gw_oid, 'amount_paise': round(float(order['total_amount']) * 100), 'currency': 'INR', 'order_number': order['order_number'], 'sandbox_payment_preview': {'gateway_payment_id': sbx_pid, 'gateway_signature': sbx_sig}})
            return

        if method == 'POST' and path == '/api/payments/razorpay/verify/':
            user = self._require_user(qp)
            if not user:
                return
            b = self._read_json()
            oid = int(b.get('order_id') or 0)
            gwo, gwp, gws = str(b.get('gateway_order_id') or ''), str(b.get('gateway_payment_id') or ''), str(b.get('gateway_signature') or '').strip()
            order = query_one('SELECT * FROM orders WHERE id = ?', (oid,))
            if not order or (user.role != 'admin' and int(order['user_id']) != user.id):
                self._send_json({'error': 'Order not found.'}, 404)
                return
            expected = hmac.new(get_razorpay_secret().encode('utf-8'), f'{gwo}|{gwp}'.encode('utf-8'), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(gws, expected):
                self._send_json({'error': 'Payment signature verification failed.'}, 400)
                return
            rcpt = f"RCPT-{order['order_number']}"
            with db_transaction() as conn:
                conn.execute("UPDATE payments SET status = 'PAID', provider_verified = 1, gateway_order_id = ?, gateway_payment_id = ?, gateway_signature = ?, receipt_number = ?, transaction_ref = ?, updated_at = datetime('now') WHERE order_id = ?", (gwo, gwp, gws, rcpt, gwp, oid))
                conn.execute("UPDATE orders SET payment_status = 'PAID', order_status = CASE WHEN order_status = 'PLACED' THEN 'CONFIRMED' ELSE order_status END, updated_at = datetime('now') WHERE id = ?", (oid,))
                conn.execute('INSERT INTO order_status_history (order_id, status, note, changed_by_user_id) VALUES (?, ?, ?, ?)', (oid, 'CONFIRMED', f'Gateway payment verified ({gwp})', user.id))
            self._send_json({'ok': True, 'receipt_number': rcpt, 'payment_status': 'PAID'})
            return

        if method == 'GET' and path == '/api/payments/history/':
            user = self._require_user(qp)
            if not user:
                return
            self._send_json(query_all('SELECT p.*, o.order_number, o.order_status FROM payments p JOIN orders o ON o.id = p.order_id WHERE p.user_id = ? ORDER BY p.id DESC', (user.id,)))
            return

        m = re.match(r'^/api/payments/(\d+)/receipt/$', path)
        if method == 'GET' and m:
            user = self._require_user(qp)
            if not user:
                return
            row = query_one('SELECT p.*, o.order_number, u.full_name as customer_name, u.email as customer_email FROM payments p JOIN orders o ON o.id = p.order_id JOIN users u ON u.id = p.user_id WHERE p.id = ?', (int(m.group(1)),))
            if not row or (user.role != 'admin' and int(row['user_id']) != user.id):
                self._send_json({'error': 'Not authorized to download this receipt.'}, 403)
                return
            cfg = get_website_settings()
            rcpt = row.get('receipt_number') or f"RCPT-{row['order_number']}"
            pdf_bytes = generate_payment_receipt_pdf_bytes({**row, 'receipt_number': rcpt, 'paid_at': row['updated_at'], 'shop_name': cfg['shop_name']})
            self._send_bytes(pdf_bytes, 'application/pdf', 200, f'attachment; filename="{rcpt}.pdf"')
            return

        m = re.match(r'^/api/invoices/(\d+)/$', path)
        if method == 'GET' and m:
            user = self._require_user(qp)
            if not user:
                return
            oid = int(m.group(1))
            order = query_one('SELECT user_id FROM orders WHERE id = ?', (oid,))
            if not order or (user.role != 'admin' and int(order['user_id']) != user.id):
                self._send_json({'error': 'Not authorized to access this invoice.'}, 403)
                return
            inv = query_one('SELECT * FROM invoices WHERE order_id = ?', (oid,))
            if not inv:
                self._send_json({'error': 'Invoice not found.'}, 404)
                return
            self._send_json({**inv, 'data': json.loads(inv['data_json'])})
            return

        m = re.match(r'^/api/invoices/(\d+)/pdf/$', path)
        if method == 'GET' and m:
            user = self._require_user(qp)
            if not user:
                return
            oid = int(m.group(1))
            order = query_one('SELECT user_id, payment_status FROM orders WHERE id = ?', (oid,))
            if not order or (user.role != 'admin' and int(order['user_id']) != user.id):
                self._send_json({'error': 'Not authorized to download this invoice.'}, 403)
                return
            inv = query_one('SELECT * FROM invoices WHERE order_id = ?', (oid,))
            if not inv:
                self._send_json({'error': 'Invoice not found.'}, 404)
                return
            cfg = get_website_settings()
            data = {**json.loads(inv['data_json']), 'shop_name': cfg['shop_name'], 'shop_address': cfg['shop_address'], 'support_phone': cfg['support_phone'], 'support_email': cfg['support_email'], 'payment_status': order['payment_status']}
            self._send_bytes(generate_invoice_pdf_bytes(data), 'application/pdf', 200, f'attachment; filename="{inv["invoice_number"]}.pdf"')
            return

        m = re.match(r'^/api/qr/order/(\d+)/$', path)
        if method == 'GET' and m:
            user = self._require_user(qp)
            if not user:
                return
            oid = int(m.group(1))
            order = query_one('SELECT id, order_number, user_id, delivery_staff_id, order_status, payment_status, total_amount, qr_token FROM orders WHERE id = ?', (oid,))
            if not order:
                self._send_json({'error': 'Order not found.'}, 404)
                return
            if user.role != 'admin' and int(order['user_id']) != user.id and order.get('delivery_staff_id') != user.id:
                self._send_json({'error': 'Not authorized.'}, 403)
                return
            tok = order['qr_token'] if (order.get('qr_token') or '').startswith('HBQR-ORDER-') else sign_qr_token('order', str(oid))
            if order.get('qr_token') != tok:
                execute_write('UPDATE orders SET qr_token = ? WHERE id = ?', (tok, oid))
            purl = f'/?scan_qr={quote(tok)}'
            execute_write('INSERT OR IGNORE INTO qr_codes (code_type, reference_id, token_hash, payload_url) VALUES (?, ?, ?, ?)', ('order', str(oid), tok, purl))
            self._send_json({'order_id': order['id'], 'order_number': order['order_number'], 'order_status': order['order_status'], 'payment_status': order['payment_status'], 'total_amount': order['total_amount'], 'qr_token': tok, 'payload_url': purl, 'qr_svg': generate_qr_svg(tok, 'ORD')})
            return

        if method == 'GET' and path == '/api/qr/menu/':
            rest = query_one('SELECT id, name, address FROM restaurants ORDER BY id ASC LIMIT 1')
            tok = sign_qr_token('menu', 'main')
            purl = f'/?menu=qr&token={quote(tok)}'
            execute_write('INSERT OR IGNORE INTO qr_codes (code_type, reference_id, token_hash, payload_url) VALUES (?, ?, ?, ?)', ('menu', 'main-menu', tok, purl))
            self._send_json({'code_type': 'menu', 'restaurant_name': rest['name'] if rest else 'HarvestBasket Kitchen', 'address': rest['address'] if rest else '', 'qr_token': tok, 'payload_url': purl, 'qr_svg': generate_qr_svg(purl, 'MENU')})
            return

        m = re.match(r'^/api/qr/table/(\d+)/$', path)
        if method == 'GET' and m:
            tnum = max(1, min(50, int(m.group(1))))
            tok = sign_qr_token('table', f'table_{tnum}')
            purl = f'/?table={tnum}&token={quote(tok)}'
            execute_write('INSERT OR IGNORE INTO qr_codes (code_type, reference_id, token_hash, payload_url) VALUES (?, ?, ?, ?)', ('table', f'table-{tnum}', tok, purl))
            self._send_json({'code_type': 'table', 'table_number': tnum, 'qr_token': tok, 'payload_url': purl, 'qr_svg': generate_qr_svg(purl, f'T{tnum}')})
            return

        if method == 'POST' and path == '/api/qr/scan/':
            raw = str(self._read_json().get('qr_token') or '').strip()
            if not raw:
                self._send_json({'error': 'QR token is required.'}, 400)
                return
            verified = verify_qr_token(raw)
            if not verified:
                stored = query_one('SELECT * FROM qr_codes WHERE token_hash = ?', (raw,))
                if not stored:
                    self._send_json({'error': 'Invalid or tampered QR code. Verification failed.'}, 403)
                    return
                verified = {'codeType': stored['code_type'], 'referenceId': stored['reference_id']}
            execute_write("UPDATE qr_codes SET scan_count = scan_count + 1, last_scanned_at = datetime('now') WHERE token_hash = ?", (raw,))
            user = self._get_auth_user(qp)
            if verified['codeType'] == 'order':
                ord_row = query_one('SELECT id, order_number, user_id, delivery_staff_id, order_status, payment_status, delivery_status, total_amount, created_at FROM orders WHERE id = ?', (int(verified['referenceId']),))
                if not ord_row:
                    self._send_json({'error': 'Order record not found.'}, 404)
                    return
                can_full = bool(user and (user.role == 'admin' or int(ord_row['user_id']) == user.id or ord_row.get('delivery_staff_id') == user.id))
                items = query_all('SELECT product_name, quantity, line_total FROM order_items WHERE order_id = ?', (ord_row['id'],)) if can_full else []
                self._send_json({'verified': True, 'code_type': 'order', 'authorized_full_view': can_full, 'order': {'id': ord_row['id'], 'order_number': ord_row['order_number'], 'order_status': ord_row['order_status'], 'payment_status': ord_row['payment_status'], 'delivery_status': ord_row['delivery_status'], 'total_amount': ord_row['total_amount'], 'created_at': ord_row['created_at'], 'items': items}})
                return
            self._send_json({'verified': True, 'code_type': verified['codeType'], 'reference_id': verified['referenceId'], 'message': f"Verified dining {verified['referenceId'].replace('_', ' ')} for table ordering." if verified['codeType'] == 'table' else 'Verified HarvestBasket live restaurant menu QR.'})
            return

        # Reviews, Notifications, Referrals & Social
        if method == 'POST' and path == '/api/reviews/':
            user = self._require_user(qp)
            if not user:
                return
            b = self._read_json()
            pid = int(b.get('product_id') or 0)
            stars = min(5, max(1, int(b.get('rating') or 5)))
            cmt = str(b.get('comment') or '').strip()
            if not cmt:
                self._send_json({'error': 'Please write a short review comment.'}, 400)
                return
            pur = query_one("SELECT o.id FROM orders o JOIN order_items oi ON oi.order_id = o.id WHERE o.user_id = ? AND oi.product_id = ? AND o.order_status != 'CANCELLED' LIMIT 1", (user.id, pid))
            if not pur and user.role != 'admin':
                self._send_json({'error': 'Only customers who have ordered this dish can leave a verified review.'}, 403)
                return
            if query_one('SELECT id FROM product_reviews WHERE product_id = ? AND user_id = ?', (pid, user.id)):
                self._send_json({'error': 'You have already reviewed this dish.'}, 409)
                return
            photo = b.get('photo_url') if isinstance(b.get('photo_url'), str) and b.get('photo_url').startswith('/media/reviews/') else None
            execute_write("INSERT INTO product_reviews (product_id, user_id, order_id, rating, comment, photo_url, moderation_status) VALUES (?, ?, ?, ?, ?, ?, 'approved')", (pid, user.id, pur['id'] if pur else None, stars, cmt, photo))
            stats = query_one('SELECT AVG(rating) as avg_r, COUNT(*) as cnt FROM product_reviews WHERE product_id = ? AND is_approved = 1', (pid,))
            execute_write('UPDATE food_products SET rating = ?, review_count = ? WHERE id = ?', (round(float(stats['avg_r'] or 4.5), 1), int(stats['cnt']), pid))
            self._send_json({'ok': True}, 201)
            return

        if method == 'POST' and path == '/api/reviews/upload-photo/':
            user = self._require_user(qp)
            if not user:
                return
            b = self._read_json()
            try:
                saved = save_base64_upload(str(b.get('data_url') or ''), str(b.get('filename') or 'review_photo'), get_media_root() / 'reviews', '/media/reviews', {'image/png': 'png', 'image/jpeg': 'jpg', 'image/jpg': 'jpg', 'image/webp': 'webp'})
                self._send_json({'photo_url': saved['url']})
            except ValueError as err:
                self._send_json({'error': str(err)}, 400)
            return

        m = re.match(r'^/api/reviews/(\d+)/report/$', path)
        if method == 'POST' and m:
            user = self._require_user(qp)
            if not user:
                return
            reason = str(self._read_json().get('reason') or '').strip() or 'Customer flagged'
            execute_write("UPDATE product_reviews SET reported_count = reported_count + 1, report_reason = COALESCE(?, report_reason), moderation_status = 'flagged' WHERE id = ?", (reason, int(m.group(1))))
            self._send_json({'ok': True})
            return

        if method == 'GET' and path == '/api/notifications/':
            user = self._require_user(qp)
            if not user:
                return
            self._send_json(query_all('SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 40', (user.id,)))
            return

        if method == 'POST' and path == '/api/notifications/mark-read/':
            user = self._require_user(qp)
            if not user:
                return
            execute_write('UPDATE notifications SET is_read = 1 WHERE user_id = ?', (user.id,))
            self._send_json({'ok': True})
            return

        if path == '/api/notifications/preferences/':
            user = self._require_user(qp)
            if not user:
                return
            if method == 'GET':
                p = get_or_create_notification_prefs(user.id)
                self._send_json({k: bool(p[k]) for k in ('email_enabled', 'sms_enabled', 'whatsapp_enabled', 'push_enabled', 'marketing_consent')})
                return
            if method == 'PUT':
                d = self._read_json()
                execute_write("INSERT INTO notification_preferences (user_id, email_enabled, sms_enabled, whatsapp_enabled, push_enabled, marketing_consent, updated_at) VALUES (?, ?, ?, ?, ?, ?, datetime('now')) ON CONFLICT(user_id) DO UPDATE SET email_enabled = excluded.email_enabled, sms_enabled = excluded.sms_enabled, whatsapp_enabled = excluded.whatsapp_enabled, push_enabled = excluded.push_enabled, marketing_consent = excluded.marketing_consent, updated_at = datetime('now')", (user.id, 0 if d.get('email_enabled') is False else 1, 0 if d.get('sms_enabled') is False else 1, 0 if d.get('whatsapp_enabled') is False else 1, 0 if d.get('push_enabled') is False else 1, 1 if d.get('marketing_consent') else 0))
                self._send_json({'ok': True})
                return

        if method == 'GET' and path == '/api/notifications/logs/':
            user = self._require_user(qp)
            if not user:
                return
            rows = query_all('SELECT l.*, u.full_name as user_name FROM notification_dispatch_logs l LEFT JOIN users u ON u.id = l.user_id ORDER BY l.id DESC LIMIT 100') if user.role == 'admin' else query_all('SELECT * FROM notification_dispatch_logs WHERE user_id = ? ORDER BY id DESC LIMIT 40', (user.id,))
            self._send_json(rows)
            return

        if method == 'GET' and path == '/api/referrals/':
            user = self._require_user(qp)
            if not user:
                return
            ur = query_one('SELECT id, full_name, referral_code, reward_points FROM users WHERE id = ?', (user.id,))
            code = ur.get('referral_code')
            if not code:
                prefix = (''.join(c for c in str(ur['full_name']).upper() if c.isalpha()) or 'HB')[:4]
                code = f"{prefix}{100 + int(ur['id'])}"
                execute_write('UPDATE users SET referral_code = ? WHERE id = ?', (code, ur['id']))
            refs = query_all('SELECT r.*, u.full_name as referred_name, u.created_at as joined_at FROM referrals r LEFT JOIN users u ON u.id = r.referred_user_id WHERE r.referrer_user_id = ? ORDER BY r.id DESC', (user.id,))
            shares = query_all('SELECT platform, COUNT(*) as count FROM social_shares WHERE user_id = ? GROUP BY platform', (user.id,))
            self._send_json({'referral_code': code, 'reward_points': ur.get('reward_points') or 0, 'share_url': f'/?ref={quote(code)}', 'referrals': refs, 'shares': shares})
            return

        if method == 'POST' and path == '/api/referrals/track/':
            clean = str(self._read_json().get('referral_code') or '').strip().upper()
            ref_u = query_one('SELECT id, full_name FROM users WHERE referral_code = ?', (clean,)) if clean else None
            if not ref_u:
                self._send_json({'error': 'Referral code not found.'}, 404)
                return
            ex = query_one("SELECT id FROM referrals WHERE referral_code = ? AND status = 'VISITED' AND referred_user_id IS NULL LIMIT 1", (clean,))
            if ex:
                execute_write('UPDATE referrals SET visit_count = visit_count + 1 WHERE id = ?', (ex['id'],))
            else:
                execute_write("INSERT INTO referrals (referrer_user_id, referral_code, visit_count, status) VALUES (?, ?, 1, 'VISITED')", (ref_u['id'], clean))
            self._send_json({'ok': True, 'referrer_name': ref_u['full_name']})
            return

        if method == 'POST' and path == '/api/social/share/':
            b = self._read_json()
            tt, ti, pl = b.get('target_type'), str(b.get('target_id') or ''), b.get('platform')
            if tt not in ('product', 'menu', 'offer', 'review') or pl not in ('whatsapp', 'facebook', 'instagram', 'telegram', 'x', 'copy'):
                self._send_json({'error': 'Valid share target and platform required.'}, 400)
                return
            user = self._get_auth_user(qp)
            rc = ''
            if user:
                ur = query_one('SELECT referral_code FROM users WHERE id = ?', (user.id,))
                rc = ur.get('referral_code') or '' if ur else ''
            execute_write('INSERT INTO social_shares (user_id, target_type, target_id, platform, share_slug) VALUES (?, ?, ?, ?, ?)', (user.id if user else None, tt, ti, pl, f"share-{tt}-{ti or 'main'}-{secrets.token_hex(3)}"))
            self._send_json({'ok': True, 'share_url': f'/?share={tt}&id={quote(ti)}' + (f'&ref={quote(rc)}' if rc else ''), 'referral_code': rc or None}, 201)
            return

        # Chatbot & Support
        if method == 'GET' and path == '/api/chatbot/history/':
            user = self._get_auth_user(qp)
            sid = q('session_id', 'guest')
            rows = query_all('SELECT * FROM chatbot_conversations WHERE user_id = ? ORDER BY id ASC LIMIT 50', (user.id,)) if user else query_all('SELECT * FROM chatbot_conversations WHERE session_id = ? AND user_id IS NULL ORDER BY id ASC LIMIT 50', (sid,))
            self._send_json([{**r, 'products': json.loads(str(r.get('products_json') or '[]'))} for r in rows])
            return

        if method == 'POST' and path == '/api/chatbot/message/':
            b = self._read_json()
            msg, sid = str(b.get('message') or '').strip(), str(b.get('session_id') or 'guest')
            if not msg:
                self._send_json({'error': 'Message cannot be empty.'}, 400)
                return
            user = self._get_auth_user(qp)
            uid = user.id if user else None
            execute_write('INSERT INTO chatbot_conversations (user_id, session_id, role, message) VALUES (?, ?, ?, ?)', (uid, sid, 'user', msg))
            ans = handle_food_chatbot_query(msg, uid)
            execute_write('INSERT INTO chatbot_conversations (user_id, session_id, role, message, products_json) VALUES (?, ?, ?, ?, ?)', (uid, sid, 'assistant', ans['reply'], json.dumps(ans['products'])))
            self._send_json(ans)
            return

        if method == 'POST' and path == '/api/chatbot/escalate/':
            user = self._require_user(qp)
            if not user:
                return
            b = self._read_json()
            summary = str(b.get('summary') or '').strip() or 'Escalated from Food Assistant Chatbot'
            sid = str(b.get('session_id') or 'guest')
            recent = query_all('SELECT role, message FROM chatbot_conversations WHERE user_id = ? OR session_id = ? ORDER BY id DESC LIMIT 6', (user.id, sid))
            tr = '\n'.join(f"{'Customer' if m['role'] == 'user' else 'Bot'}: {m['message']}" for m in reversed(recent))
            with db_transaction() as conn:
                cur = conn.execute("INSERT INTO support_conversations (user_id, subject, status, escalated_from_chatbot) VALUES (?, ?, 'OPEN', 1)", (user.id, summary))
                cid = int(cur.lastrowid)
                conn.execute('INSERT INTO support_messages (conversation_id, sender_id, sender_role, message, delivery_status) VALUES (?, ?, ?, ?, ?)', (cid, user.id, user.role, f'[Escalated Chatbot Transcript]\n{tr or "Customer requested human support."}', 'delivered'))
            self._send_json({'conversation_id': cid}, 201)
            return

        if path == '/api/support/conversations/':
            user = self._require_user(qp)
            if not user:
                return
            if method == 'GET':
                rows = query_all('SELECT sc.*, u.full_name as customer_name, u.email as customer_email FROM support_conversations sc JOIN users u ON u.id = sc.user_id ORDER BY sc.updated_at DESC') if user.role == 'admin' else query_all('SELECT * FROM support_conversations WHERE user_id = ? ORDER BY updated_at DESC', (user.id,))
                self._send_json(rows)
                return
            if method == 'POST':
                b = self._read_json()
                subj, msg = str(b.get('subject') or '').strip(), str(b.get('message') or '').strip()
                if not subj or not msg:
                    self._send_json({'error': 'Subject and initial message are required.'}, 400)
                    return
                with db_transaction() as conn:
                    cur = conn.execute('INSERT INTO support_conversations (user_id, subject) VALUES (?, ?)', (user.id, subj))
                    cid = int(cur.lastrowid)
                    conn.execute('INSERT INTO support_messages (conversation_id, sender_id, sender_role, message) VALUES (?, ?, ?, ?)', (cid, user.id, user.role, msg))
                self._send_json({'id': cid}, 201)
                return

        m = re.match(r'^/api/support/messages/(\d+)/$', path)
        if method == 'GET' and m:
            user = self._require_user(qp)
            if not user:
                return
            cid = int(m.group(1))
            conv = query_one('SELECT * FROM support_conversations WHERE id = ?', (cid,))
            if not conv or (user.role != 'admin' and int(conv['user_id']) != user.id):
                self._send_json({'error': 'Not authorized.'}, 403)
                return
            self._send_json(query_all('SELECT sm.*, u.full_name as sender_name FROM support_messages sm JOIN users u ON u.id = sm.sender_id WHERE sm.conversation_id = ? ORDER BY sm.id ASC', (cid,)))
            return

        if method == 'POST' and path == '/api/support/messages/':
            user = self._require_user(qp)
            if not user:
                return
            b = self._read_json()
            cid = int(b.get('conversation_id') or 0)
            conv = query_one('SELECT * FROM support_conversations WHERE id = ?', (cid,))
            if not conv or (user.role != 'admin' and int(conv['user_id']) != user.id):
                self._send_json({'error': 'Not authorized.'}, 403)
                return
            aurl = b.get('attachment_url') if isinstance(b.get('attachment_url'), str) and b.get('attachment_url').startswith('/media/support/') else None
            msg = str(b.get('message') or '').strip()
            if not msg and not aurl:
                self._send_json({'error': 'Message or attachment required.'}, 400)
                return
            mid = execute_write("INSERT INTO support_messages (conversation_id, sender_id, sender_role, message, attachment_url, attachment_name, attachment_type, delivery_status) VALUES (?, ?, ?, ?, ?, ?, ?, 'delivered')", (cid, user.id, user.role, msg or '[Attachment]', aurl, str(b.get('attachment_name') or '')[:120] or None, str(b.get('attachment_type') or '')[:60] or None))
            execute_write("UPDATE support_conversations SET updated_at = datetime('now') WHERE id = ?", (cid,))
            self._send_json({'ok': True, 'id': mid}, 201)
            return

        if method == 'POST' and path == '/api/support/upload-attachment/':
            user = self._require_user(qp)
            if not user:
                return
            b = self._read_json()
            try:
                saved = save_base64_upload(str(b.get('data_url') or ''), str(b.get('filename') or 'support_file'), get_media_root() / 'support', '/media/support', {'image/png': 'png', 'image/jpeg': 'jpg', 'image/jpg': 'jpg', 'image/webp': 'webp', 'application/pdf': 'pdf', 'text/plain': 'txt'})
                self._send_json({'attachment_url': saved['url'], 'attachment_name': b.get('filename') or saved['fileName'], 'attachment_type': saved['mime']})
            except ValueError as err:
                self._send_json({'error': str(err)}, 400)
            return

        m = re.match(r'^/api/support/conversations/(\d+)/read/$', path)
        if method == 'POST' and m:
            user = self._require_user(qp)
            if not user:
                return
            cid = int(m.group(1))
            conv = query_one('SELECT id, user_id FROM support_conversations WHERE id = ?', (cid,))
            if not conv or (user.role != 'admin' and int(conv['user_id']) != user.id):
                self._send_json({'error': 'Not authorized.'}, 403)
                return
            execute_write("UPDATE support_messages SET delivery_status = 'read', read_at = COALESCE(read_at, datetime('now')) WHERE conversation_id = ? AND sender_id != ?", (cid, user.id))
            self._send_json({'ok': True})
            return

        # Delivery Staff Portal
        if method == 'GET' and path == '/api/delivery/orders/':
            user = self._require_user(qp, ('delivery', 'admin'))
            if not user:
                return
            orders = query_all('SELECT o.*, u.full_name as customer_name, u.phone as customer_phone, da.status as assignment_status, da.assigned_at FROM orders o JOIN users u ON u.id = o.user_id LEFT JOIN delivery_assignments da ON da.order_id = o.id WHERE o.delivery_staff_id = ? ORDER BY o.id DESC', (user.id,))
            self._send_json([{**o, 'address': json.loads(str(o.get('address_snapshot_json') or '{}')), 'items': query_all('SELECT * FROM order_items WHERE order_id = ?', (o['id'],))} for o in orders])
            return

        if path == '/api/delivery/profile/':
            user = self._require_user(qp, ('delivery', 'admin'))
            if not user:
                return
            if method == 'GET':
                self._send_json(query_one('SELECT dp.*, u.full_name, u.email, u.phone FROM users u LEFT JOIN delivery_partners dp ON dp.user_id = u.id WHERE u.id = ?', (user.id,)))
                return
            if method == 'PUT':
                b = self._read_json()
                execute_write("UPDATE delivery_partners SET vehicle_number = COALESCE(?, vehicle_number), zone = COALESCE(?, zone), is_available = COALESCE(?, is_available), updated_at = datetime('now') WHERE user_id = ?", (b.get('vehicle_number'), b.get('zone'), (1 if b.get('is_available') else 0) if isinstance(b.get('is_available'), bool) else None, user.id))
                self._send_json({'ok': True})
                return

        m = re.match(r'^/api/delivery/orders/(\d+)/status/$', path)
        if method == 'POST' and m:
            user = self._require_user(qp, ('delivery',))
            if not user:
                return
            oid = int(m.group(1))
            st = self._read_json().get('status')
            if st not in ('Assigned', 'Accepted', 'Preparing for Pickup', 'Picked Up', 'Out for Delivery', 'Delivered', 'Delivery Failed'):
                self._send_json({'error': 'Invalid delivery status.'}, 400)
                return
            order = query_one('SELECT * FROM orders WHERE id = ? AND delivery_staff_id = ?', (oid, user.id))
            if not order:
                self._send_json({'error': 'Assigned order not found.'}, 404)
                return
            nos, nps = order['order_status'], order['payment_status']
            if st == 'Preparing for Pickup':
                nos = 'PREPARING'
            elif st == 'Picked Up':
                nos = 'READY_FOR_PICKUP'
            elif st == 'Out for Delivery':
                nos = 'OUT_FOR_DELIVERY'
            elif st == 'Delivered':
                nos = 'DELIVERED'
                if order['payment_method'] == 'COD':
                    nps = 'PAID'
            with db_transaction() as conn:
                conn.execute("UPDATE orders SET delivery_status = ?, order_status = ?, payment_status = ?, updated_at = datetime('now') WHERE id = ?", (st, nos, nps, oid))
                conn.execute("UPDATE delivery_assignments SET status = ?, updated_at = datetime('now') WHERE order_id = ?", (st, oid))
                if st == 'Delivered':
                    conn.execute("UPDATE payments SET status = ?, updated_at = datetime('now') WHERE order_id = ? AND method = 'COD'", (nps, oid))
                    conn.execute('UPDATE delivery_partners SET total_deliveries = total_deliveries + 1 WHERE user_id = ?', (user.id,))
                conn.execute('INSERT INTO order_status_history (order_id, status, note, changed_by_user_id) VALUES (?, ?, ?, ?)', (oid, nos, f'Delivery Partner ({user.full_name}): {st}', user.id))
            self._send_json(hydrate_order(oid))
            return

        # Admin Portal
        if path.startswith('/api/admin/'):
            self._route_admin(method, path, qp, q)
            return

        self._send_json({'error': f'Not found: {path}'}, 404)

    def _get_recommendations(self, user_id: int | None) -> list[dict]:
        pref_cats: list[int] = []
        if user_id:
            rows = query_all('SELECT DISTINCT p.category_id FROM (SELECT oi.product_id FROM order_items oi JOIN orders o ON o.id = oi.order_id WHERE o.user_id = ? UNION SELECT wi.product_id FROM wishlist_items wi JOIN wishlists w ON w.id = wi.wishlist_id WHERE w.user_id = ? UNION SELECT rv.product_id FROM recently_viewed_products rv WHERE rv.user_id = ?) src JOIN food_products p ON p.id = src.product_id LIMIT 5', (user_id, user_id, user_id))
            pref_cats = [int(r['category_id']) for r in rows]
        if pref_cats:
            ph = ','.join('?' for _ in pref_cats)
            rows = query_all(f'SELECT p.*, c.name as category_name, c.slug as category_slug FROM food_products p JOIN categories c ON c.id = p.category_id WHERE p.is_available = 1 AND p.stock > 0 ORDER BY (CASE WHEN p.category_id IN ({ph}) THEN 0 ELSE 1 END), p.sales_count DESC, p.rating DESC LIMIT 8', pref_cats)
        else:
            rows = query_all('SELECT p.*, c.name as category_name, c.slug as category_slug FROM food_products p JOIN categories c ON c.id = p.category_id WHERE p.is_available = 1 AND p.stock > 0 ORDER BY p.sales_count DESC, p.rating DESC LIMIT 8')
        return [serialize_product_row(r) for r in rows]

    def _handle_create_order(self, user) -> None:
        b = self._read_json()
        idem = str(b.get('idempotency_key') or '').strip() or None
        if idem:
            ex = query_one('SELECT id, qr_token FROM orders WHERE idempotency_key = ? AND user_id = ?', (idem, user.id))
            if ex:
                pr = query_one('SELECT transaction_ref, qr_payload FROM payments WHERE order_id = ? ORDER BY id DESC LIMIT 1', (ex['id'],))
                self._send_json({'duplicate_prevented': True, 'order': hydrate_order(int(ex['id'])), 'qr_svg': generate_payment_qr_svg(pr['qr_payload']) if pr and pr.get('qr_payload') else None, 'qr_payload': pr.get('qr_payload') if pr else None, 'order_qr_svg': generate_qr_svg(ex['qr_token'], 'ORD') if ex.get('qr_token') else None, 'transaction_ref': pr.get('transaction_ref', '') if pr else ''})
                return
        pm = b.get('payment_method')
        if pm not in ('COD', 'UPI', 'CARD', 'NETBANKING', 'QR'):
            self._send_json({'error': 'Select a valid payment method.'}, 400)
            return
        addr_snap = None
        if b.get('address_id'):
            addr = query_one('SELECT * FROM addresses WHERE id = ? AND user_id = ?', (int(b['address_id']), user.id))
            if addr:
                addr_snap = {k: addr.get(k, '') for k in ('recipient_name', 'phone', 'street', 'city', 'state', 'postal_code', 'instructions')}
        elif isinstance(b.get('address_override'), dict) and all(b['address_override'].get(k) for k in ('recipient_name', 'phone', 'street', 'city', 'postal_code')):
            addr_snap = b['address_override']
        if not addr_snap:
            self._send_json({'error': 'Please select or enter a valid delivery address.'}, 400)
            return

        cid = get_or_create_cart(user.id)
        ccode = str(b.get('coupon_code') or '')
        csum = build_cart_response(user.id, ccode)
        if not csum['items']:
            self._send_json({'error': 'Your shopping cart is empty.'}, 400)
            return
        if ccode and csum.get('coupon_error'):
            self._send_json({'error': csum['coupon_error']}, 400)
            return

        cfg = get_website_settings()
        onum = f"HB-{datetime.now(timezone.utc).year}-{secrets.randbelow(89999) + 10000}"
        tref = f"TXN-{int(datetime.now(timezone.utc).timestamp() * 1000)}-{secrets.randbelow(8999) + 1000}"
        qr_pl = f"upi://pay?pa=harvestbasket@upi&pn={quote(cfg['shop_name'])}&am={csum['total_amount']:.2f}&cu=INR&tn={onum}" if pm in ('QR', 'UPI') else None

        try:
            with db_transaction() as conn:
                for it in csum['items']:
                    fr = conn.execute('SELECT stock, is_available FROM food_products WHERE id = ?', (it['product_id'],)).fetchone()
                    if not fr or not fr['is_available'] or int(fr['stock']) < int(it['quantity']):
                        raise ValueError(f"Insufficient stock for {it['name']}.")
                cur = conn.execute("INSERT INTO orders (order_number, user_id, address_snapshot_json, subtotal, discount_amount, coupon_code, taxable_amount, gst_rate, gst_amount, delivery_fee, total_amount, payment_method, payment_status, order_status, delivery_status, notes, idempotency_key) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', 'PLACED', 'Unassigned', ?, ?)", (onum, user.id, json.dumps(addr_snap), csum['subtotal'], csum['discount_amount'], csum['applied_coupon']['code'] if csum['applied_coupon'] else None, csum['taxable_amount'], csum['gst_rate'], csum['gst_amount'], csum['delivery_fee'], csum['total_amount'], pm, str(b.get('notes') or ''), idem))
                oid = int(cur.lastrowid)
                oqrt = sign_qr_token('order', str(oid))
                conn.execute('UPDATE orders SET qr_token = ? WHERE id = ?', (oqrt, oid))
                conn.execute('INSERT OR IGNORE INTO qr_codes (code_type, reference_id, token_hash, payload_url) VALUES (?, ?, ?, ?)', ('order', str(oid), oqrt, f'/?scan_qr={quote(oqrt)}'))
                for it in csum['items']:
                    conn.execute('INSERT INTO order_items (order_id, product_id, product_name, product_image, unit_price, quantity, line_total) VALUES (?, ?, ?, ?, ?, ?, ?)', (oid, it['product_id'], it['name'], it['image_url'], it['price'], it['quantity'], it['line_total']))
                    conn.execute("UPDATE food_products SET stock = stock - ?, sales_count = sales_count + ?, is_available = CASE WHEN stock - ? <= 0 THEN 0 ELSE is_available END, updated_at = datetime('now') WHERE id = ?", (it['quantity'], it['quantity'], it['quantity'], it['product_id']))
                if csum['applied_coupon']:
                    crow = conn.execute('SELECT id FROM coupons WHERE code = ?', (csum['applied_coupon']['code'],)).fetchone()
                    conn.execute('UPDATE coupons SET used_count = used_count + 1 WHERE id = ?', (crow['id'],))
                    conn.execute('INSERT INTO coupon_usages (coupon_id, user_id, order_id, discount_applied) VALUES (?, ?, ?, ?)', (crow['id'], user.id, oid, csum['discount_amount']))
                conn.execute("INSERT INTO payments (order_id, user_id, method, amount, status, transaction_ref, qr_payload, provider_verified, idempotency_key, receipt_number) VALUES (?, ?, ?, ?, 'PENDING', ?, ?, 0, ?, ?)", (oid, user.id, pm, csum['total_amount'], tref, qr_pl, idem, f'RCPT-{onum}'))
                conn.execute('INSERT INTO order_status_history (order_id, status, note, changed_by_user_id) VALUES (?, ?, ?, ?)', (oid, 'PLACED', f'Order placed via {pm}', user.id))
                inv_data = {'invoice_number': f'INV-{onum}', 'order_number': onum, 'issued_at': datetime.now(timezone.utc).isoformat(), 'shop_name': cfg['shop_name'], 'shop_address': cfg['shop_address'], 'support_phone': cfg['support_phone'], 'support_email': cfg['support_email'], 'customer_name': user.full_name, 'customer_email': user.email, 'address': {**addr_snap, 'state': addr_snap.get('state') or 'Karnataka'}, 'items': [{'name': i['name'], 'quantity': i['quantity'], 'unit_price': i['price'], 'line_total': i['line_total']} for i in csum['items']], 'subtotal': csum['subtotal'], 'discount_amount': csum['discount_amount'], 'taxable_amount': csum['taxable_amount'], 'gst_rate': csum['gst_rate'], 'gst_amount': csum['gst_amount'], 'delivery_fee': csum['delivery_fee'], 'total_amount': csum['total_amount'], 'payment_method': pm, 'payment_status': 'PENDING'}
                conn.execute('INSERT INTO invoices (invoice_number, order_id, data_json) VALUES (?, ?, ?)', (inv_data['invoice_number'], oid, json.dumps(inv_data)))
                conn.execute('DELETE FROM cart_items WHERE cart_id = ?', (cid,))
        except ValueError as err:
            self._send_json({'error': str(err)}, 400)
            return

        for it in csum['items']:
            check_low_stock_alert(int(it['product_id']))
        self._send_json({'order': hydrate_order(oid), 'qr_svg': generate_payment_qr_svg(qr_pl) if qr_pl else None, 'qr_payload': qr_pl, 'order_qr_token': oqrt, 'order_qr_svg': generate_qr_svg(oqrt, 'ORD'), 'transaction_ref': tref}, 201)

    def _handle_create_scheduled_order(self, user) -> None:
        b = self._read_json()
        ms, sd = b.get('meal_slot'), b.get('scheduled_date')
        if ms not in ('Breakfast', 'Lunch', 'Evening Snacks', 'Dinner') or not sd:
            self._send_json({'error': 'Valid meal slot and scheduled date are required.'}, 400)
            return
        slot_meta = query_one('SELECT * FROM slot_capacities WHERE meal_slot = ?', (ms,))
        if not slot_meta:
            self._send_json({'error': 'Meal slot not configured.'}, 400)
            return
        addr_snap = None
        if b.get('address_id'):
            a = query_one('SELECT * FROM addresses WHERE id = ? AND user_id = ?', (int(b['address_id']), user.id))
            if a:
                addr_snap = {k: a.get(k, '') for k in ('recipient_name', 'phone', 'street', 'city', 'state', 'postal_code')}
        elif isinstance(b.get('address_override'), dict) and b['address_override'].get('street'):
            addr_snap = b['address_override']
        if not addr_snap:
            fb = query_one('SELECT * FROM addresses WHERE user_id = ? ORDER BY is_default DESC LIMIT 1', (user.id,))
            if fb:
                addr_snap = {k: fb.get(k, '') for k in ('recipient_name', 'phone', 'street', 'city', 'state', 'postal_code')}
        if not addr_snap:
            self._send_json({'error': 'Please save or enter a delivery address first.'}, 400)
            return
        items = []
        cart_row = query_one('SELECT id FROM carts WHERE user_id = ?', (user.id,))
        if cart_row:
            for ci in query_all('SELECT ci.quantity, p.id as product_id, p.name, p.price, p.image_url FROM cart_items ci JOIN food_products p ON p.id = ci.product_id WHERE ci.cart_id = ?', (cart_row['id'],)):
                items.append(ci)
            if items:
                execute_write('DELETE FROM cart_items WHERE cart_id = ?', (cart_row['id'],))
        if not items:
            self._send_json({'error': 'Add dishes to your basket before scheduling an order.'}, 400)
            return
        sub = sum(float(i['price']) * int(i['quantity']) for i in items)
        tot = round(sub * 1.05 + (0 if sub >= 499 else 35), 2)
        rec = b.get('recurrence') if b.get('recurrence') in ('once', 'daily', 'weekly', 'custom') else 'once'
        sid = execute_write("INSERT INTO scheduled_orders (user_id, meal_slot, scheduled_date, time_window, recurrence, custom_days, status, items_json, address_snapshot_json, payment_method, total_amount) VALUES (?, ?, ?, ?, ?, ?, 'SCHEDULED', ?, ?, ?, ?)", (user.id, ms, sd, slot_meta['time_window'], rec, str(b.get('custom_days') or ''), json.dumps(items), json.dumps(addr_snap), str(b.get('payment_method') or 'UPI'), tot))
        self._send_json({**query_one('SELECT * FROM scheduled_orders WHERE id = ?', (sid,)), 'items': items, 'address': addr_snap}, 201)

    def _route_admin(self, method: str, path: str, qp: dict, q) -> None:
        user = self._require_user(qp, ('admin',))
        if not user:
            return
        if method == 'GET' and path == '/api/admin/dashboard/':
            cfg = get_website_settings()
            self._send_json({
                'stats': {
                    'totalCustomers': int(query_one("SELECT COUNT(*) as c FROM users WHERE role = 'customer'")['c']),
                    'totalProducts': int(query_one('SELECT COUNT(*) as c FROM food_products')['c']),
                    'totalCategories': int(query_one('SELECT COUNT(*) as c FROM categories')['c']),
                    'totalOrders': int(query_one('SELECT COUNT(*) as c FROM orders')['c']),
                    'pendingOrders': int(query_one("SELECT COUNT(*) as c FROM orders WHERE order_status NOT IN ('DELIVERED', 'CANCELLED')")['c']),
                    'completedOrders': int(query_one("SELECT COUNT(*) as c FROM orders WHERE order_status = 'DELIVERED'")['c']),
                    'cancelledOrders': int(query_one("SELECT COUNT(*) as c FROM orders WHERE order_status = 'CANCELLED'")['c']),
                    'totalRevenue': round(float(query_one("SELECT COALESCE(SUM(total_amount), 0) as rev FROM orders WHERE order_status != 'CANCELLED'")['rev']), 2),
                    'deliveryStaffCount': int(query_one("SELECT COUNT(*) as c FROM users WHERE role = 'delivery'")['c']),
                },
                'lowStockProducts': query_all('SELECT p.id, p.name, p.stock, p.price, p.image_url, c.name as category_name FROM food_products p JOIN categories c ON c.id = p.category_id WHERE p.stock <= ? ORDER BY p.stock ASC', (cfg['low_stock_threshold'],)),
                'recentOrders': query_all('SELECT o.*, u.full_name as customer_name, d.full_name as delivery_staff_name FROM orders o JOIN users u ON u.id = o.user_id LEFT JOIN users d ON d.id = o.delivery_staff_id ORDER BY o.id DESC LIMIT 12'),
            })
            return

        if method == 'GET' and path == '/api/admin/analytics/':
            self._send_json({
                'dailyRevenue': query_all("SELECT substr(created_at, 1, 10) as date, COUNT(*) as orders_count, COALESCE(SUM(total_amount), 0) as revenue FROM orders WHERE order_status != 'CANCELLED' GROUP BY substr(created_at, 1, 10) ORDER BY date ASC LIMIT 30"),
                'byPaymentMethod': query_all("SELECT payment_method as method, COUNT(*) as count, COALESCE(SUM(total_amount), 0) as revenue FROM orders WHERE order_status != 'CANCELLED' GROUP BY payment_method"),
                'byCategory': query_all("SELECT c.name as category, SUM(oi.quantity) as units_sold, COALESCE(SUM(oi.line_total), 0) as revenue FROM order_items oi JOIN food_products p ON p.id = oi.product_id JOIN categories c ON c.id = p.category_id JOIN orders o ON o.id = oi.order_id WHERE o.order_status != 'CANCELLED' GROUP BY c.id ORDER BY revenue DESC LIMIT 10"),
                'bestSelling': query_all('SELECT p.id, p.name, p.price, p.sales_count, p.stock, c.name as category_name FROM food_products p JOIN categories c ON c.id = p.category_id ORDER BY p.sales_count DESC LIMIT 10'),
                'weeklySummary': query_all("SELECT strftime('%Y-W%W', created_at) as week, COUNT(*) as orders_count, COALESCE(SUM(total_amount), 0) as revenue FROM orders WHERE order_status != 'CANCELLED' GROUP BY week ORDER BY week DESC LIMIT 8"),
                'monthlySummary': query_all("SELECT substr(created_at, 1, 7) as month, COUNT(*) as orders_count, COALESCE(SUM(total_amount), 0) as revenue FROM orders WHERE order_status != 'CANCELLED' GROUP BY month ORDER BY month DESC LIMIT 12"),
            })
            return

        if method == 'POST' and path == '/api/admin/categories/':
            b = self._read_json()
            name = str(b.get('name') or '').strip()
            if not name:
                self._send_json({'error': 'Category name required.'}, 400)
                return
            slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') or f'cat-{secrets.token_hex(2)}'
            cid = execute_write('INSERT INTO categories (name, slug, description, image_url) VALUES (?, ?, ?, ?)', (name, slug, str(b.get('description') or ''), str(b.get('image_url') or '/src/assets/images/cat_indian_biryani_1797061010625.jpg')))
            self._send_json(query_one('SELECT * FROM categories WHERE id = ?', (cid,)), 201)
            return

        m = re.match(r'^/api/admin/categories/(\d+)/$', path)
        if m:
            cid = int(m.group(1))
            if method == 'PUT':
                b = self._read_json()
                execute_write('UPDATE categories SET name = ?, description = ?, image_url = COALESCE(?, image_url) WHERE id = ?', (b.get('name'), b.get('description') or '', b.get('image_url'), cid))
                self._send_json({'ok': True})
                return
            if method == 'DELETE':
                cnt = int(query_one('SELECT COUNT(*) as c FROM food_products WHERE category_id = ?', (cid,))['c'])
                if cnt > 0:
                    self._send_json({'error': f'Cannot delete category with {cnt} active products.'}, 400)
                    return
                execute_write('DELETE FROM categories WHERE id = ?', (cid,))
                self._send_json({'ok': True})
                return

        if method == 'POST' and path == '/api/admin/products/':
            b = self._read_json()
            name = str(b.get('name') or '').strip()
            cat = query_one('SELECT slug FROM categories WHERE id = ?', (int(b.get('category_id') or 0),))
            if not name or not cat or b.get('price') is None:
                self._send_json({'error': 'Name, valid category, and price are required.'}, 400)
                return
            s_base = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') or 'dish'
            st_num = max(0, int(b['stock']) if 'stock' in b else 20)
            img = str(b.get('image_url') or '').strip() or resolve_original_food_photo(name, cat['slug'])
            pid = execute_write('INSERT INTO food_products (sku, name, slug, category_id, description, ingredients, price, is_veg, stock, is_available, prep_time_mins, image_url) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (f'HB-{secrets.randbelow(7999) + 2000}', name, f'{s_base}-{secrets.token_hex(2)}', int(b['category_id']), str(b.get('description') or ''), str(b.get('ingredients') or ''), float(b['price']), 1 if b.get('is_veg') else 0, st_num, 1 if st_num > 0 else 0, int(b.get('prep_time_mins') or 20), img))
            self._send_json(query_one('SELECT * FROM food_products WHERE id = ?', (pid,)), 201)
            return

        if method == 'POST' and path == '/api/admin/products/upload-image/':
            b = self._read_json()
            try:
                saved = save_base64_upload(str(b.get('data_url') or ''), str(b.get('filename') or 'dish'), get_media_root() / 'products', '/media/products', {'image/png': 'png', 'image/jpeg': 'jpg', 'image/jpg': 'jpg', 'image/webp': 'webp', 'image/svg+xml': 'svg'}, max_bytes=5 * 1024 * 1024)
                self._send_json({'image_url': saved['url']})
            except ValueError as err:
                self._send_json({'error': str(err)}, 400)
            return

        m = re.match(r'^/api/admin/products/(\d+)/$', path)
        if m:
            pid = int(m.group(1))
            if method == 'PUT':
                ex = query_one('SELECT * FROM food_products WHERE id = ?', (pid,))
                if not ex:
                    self._send_json({'error': 'Product not found.'}, 404)
                    return
                b = self._read_json()
                st_num = max(0, int(b['stock'])) if 'stock' in b else int(ex['stock'])
                nav = 0 if st_num <= 0 else ((1 if b['is_available'] else 0) if 'is_available' in b else int(ex['is_available']))
                img = b.get('image_url') if isinstance(b.get('image_url'), str) and b.get('image_url').strip() else None
                execute_write("UPDATE food_products SET name = ?, category_id = ?, description = ?, ingredients = ?, price = ?, is_veg = ?, stock = ?, is_available = ?, prep_time_mins = ?, image_url = COALESCE(?, image_url), updated_at = datetime('now') WHERE id = ?", (b.get('name', ex['name']), int(b.get('category_id', ex['category_id'])), b.get('description', ex['description']), b.get('ingredients', ex['ingredients']), float(b.get('price', ex['price'])), (1 if b['is_veg'] else 0) if 'is_veg' in b else int(ex['is_veg']), st_num, nav, int(b.get('prep_time_mins', ex['prep_time_mins'])), img, pid))
                check_low_stock_alert(pid)
                self._send_json(query_one('SELECT * FROM food_products WHERE id = ?', (pid,)))
                return
            if method == 'DELETE':
                if query_one('SELECT id FROM order_items WHERE product_id = ? LIMIT 1', (pid,)):
                    execute_write("UPDATE food_products SET is_available = 0, stock = 0, updated_at = datetime('now') WHERE id = ?", (pid,))
                    self._send_json({'archived': True})
                else:
                    execute_write('DELETE FROM food_products WHERE id = ?', (pid,))
                    self._send_json({'deleted': True})
                return

        if method == 'GET' and path == '/api/admin/orders/':
            st, search = q('status').strip(), q('search').strip()
            where, params = ['1=1'], []
            if st and st != 'ALL':
                where.append('o.order_status = ?')
                params.append(st)
            if search:
                where.append('(o.order_number LIKE ? OR u.full_name LIKE ? OR u.email LIKE ?)')
                pat = f'%{search}%'
                params.extend([pat, pat, pat])
            orders = query_all(f"SELECT o.*, u.full_name as customer_name, u.email as customer_email, u.phone as customer_phone, d.full_name as delivery_staff_name FROM orders o JOIN users u ON u.id = o.user_id LEFT JOIN users d ON d.id = o.delivery_staff_id WHERE {' AND '.join(where)} ORDER BY o.id DESC LIMIT 100", params)
            self._send_json([{**o, 'address': json.loads(str(o.get('address_snapshot_json') or '{}')), 'items': query_all('SELECT * FROM order_items WHERE order_id = ?', (o['id'],))} for o in orders])
            return

        m = re.match(r'^/api/admin/orders/(\d+)/status/$', path)
        if method == 'POST' and m:
            oid = int(m.group(1))
            order = query_one('SELECT * FROM orders WHERE id = ?', (oid,))
            if not order:
                self._send_json({'error': 'Order not found.'}, 404)
                return
            b = self._read_json()
            nos = b.get('order_status') or order['order_status']
            npay = b.get('payment_status') or order['payment_status']
            rid = b['delivery_staff_id'] if 'delivery_staff_id' in b else order['delivery_staff_id']
            nds = 'Assigned' if b.get('delivery_staff_id') and order['delivery_status'] == 'Unassigned' else order['delivery_status']
            with db_transaction() as conn:
                conn.execute("UPDATE orders SET order_status = ?, payment_status = ?, delivery_staff_id = ?, delivery_status = ?, updated_at = datetime('now') WHERE id = ?", (nos, npay, rid, nds, oid))
                if b.get('payment_status'):
                    conn.execute("UPDATE payments SET status = ?, updated_at = datetime('now') WHERE order_id = ?", (npay, oid))
                if b.get('delivery_staff_id'):
                    conn.execute("INSERT INTO delivery_assignments (order_id, delivery_user_id, status) VALUES (?, ?, 'Assigned') ON CONFLICT(order_id) DO UPDATE SET delivery_user_id = excluded.delivery_user_id, status = 'Assigned', updated_at = datetime('now')", (oid, rid))
                conn.execute('INSERT INTO order_status_history (order_id, status, note, changed_by_user_id) VALUES (?, ?, ?, ?)', (oid, nos, 'Updated by Admin', user.id))
            self._send_json(hydrate_order(oid))
            return

        if method == 'GET' and path == '/api/admin/customers/':
            self._send_json(query_all("SELECT u.id, u.full_name, u.email, u.phone, u.is_active, u.created_at, COUNT(o.id) as order_count, COALESCE(SUM(o.total_amount), 0) as total_spent FROM users u LEFT JOIN orders o ON o.user_id = u.id AND o.order_status != 'CANCELLED' WHERE u.role = 'customer' GROUP BY u.id ORDER BY u.id DESC"))
            return

        m = re.match(r'^/api/admin/customers/(\d+)/toggle/$', path)
        if method == 'POST' and m:
            execute_write('UPDATE users SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ? AND role = ?', (int(m.group(1)), 'customer'))
            self._send_json({'ok': True})
            return

        if method == 'GET' and path == '/api/admin/delivery-staff/':
            self._send_json(query_all("SELECT u.id, u.full_name, u.email, u.phone, u.is_active, dp.vehicle_number, dp.zone, dp.is_available, dp.total_deliveries FROM users u LEFT JOIN delivery_partners dp ON dp.user_id = u.id WHERE u.role = 'delivery'"))
            return

        if method == 'GET' and path == '/api/admin/payments/':
            self._send_json(query_all('SELECT p.*, o.order_number, u.full_name as customer_name, u.email as customer_email FROM payments p JOIN orders o ON o.id = p.order_id JOIN users u ON u.id = p.user_id ORDER BY p.id DESC'))
            return

        m = re.match(r'^/api/admin/payments/(\d+)/refund/$', path)
        if method == 'POST' and m:
            pid = int(m.group(1))
            p = query_one('SELECT order_id, user_id FROM payments WHERE id = ?', (pid,))
            if not p:
                self._send_json({'error': 'Payment not found.'}, 404)
                return
            execute_write("UPDATE payments SET status = 'REFUNDED', updated_at = datetime('now') WHERE id = ?", (pid,))
            execute_write("UPDATE orders SET payment_status = 'REFUNDED', updated_at = datetime('now') WHERE id = ?", (p['order_id'],))
            create_notification(int(p['user_id']), 'Refund Processed', 'Your order payment refund has been completed.', 'payment', int(p['order_id']))
            self._send_json({'ok': True})
            return

        if path == '/api/admin/coupons/':
            if method == 'GET':
                self._send_json(query_all('SELECT * FROM coupons ORDER BY id DESC'))
                return
            if method == 'POST':
                b = self._read_json()
                if not b.get('code') or not b.get('discount_value'):
                    self._send_json({'error': 'Coupon code and discount value required.'}, 400)
                    return
                cid = execute_write('INSERT INTO coupons (code, description, discount_type, discount_value, min_order_amount, max_discount, usage_limit, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)', (str(b['code']).strip().upper(), str(b.get('description') or ''), 'fixed' if b.get('discount_type') == 'fixed' else 'percentage', float(b['discount_value']), float(b.get('min_order_amount') or 0), float(b.get('max_discount') or 500), int(b.get('usage_limit') or 500), str(b.get('expires_at') or '2027-12-31T23:59:59Z')))
                self._send_json(query_one('SELECT * FROM coupons WHERE id = ?', (cid,)), 201)
                return

        m = re.match(r'^/api/admin/coupons/(\d+)/toggle/$', path)
        if method == 'POST' and m:
            execute_write('UPDATE coupons SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ?', (int(m.group(1)),))
            self._send_json({'ok': True})
            return

        m = re.match(r'^/api/admin/coupons/(\d+)/$', path)
        if method == 'DELETE' and m:
            execute_write('DELETE FROM coupons WHERE id = ?', (int(m.group(1)),))
            self._send_json({'ok': True})
            return

        if method == 'GET' and path == '/api/admin/reviews/':
            self._send_json(query_all('SELECT r.*, p.name as product_name, u.full_name as reviewer_name FROM product_reviews r JOIN food_products p ON p.id = r.product_id JOIN users u ON u.id = r.user_id ORDER BY r.id DESC'))
            return

        m = re.match(r'^/api/admin/reviews/(\d+)/toggle/$', path)
        if method == 'POST' and m:
            execute_write('UPDATE product_reviews SET is_approved = CASE WHEN is_approved = 1 THEN 0 ELSE 1 END WHERE id = ?', (int(m.group(1)),))
            self._send_json({'ok': True})
            return

        m = re.match(r'^/api/admin/reviews/(\d+)/moderate/$', path)
        if method == 'POST' and m:
            st = self._read_json().get('status')
            if st not in ('approved', 'rejected', 'flagged'):
                self._send_json({'error': 'Valid moderation status required.'}, 400)
                return
            rid = int(m.group(1))
            rev = query_one('SELECT product_id FROM product_reviews WHERE id = ?', (rid,))
            if not rev:
                self._send_json({'error': 'Review not found.'}, 404)
                return
            execute_write('UPDATE product_reviews SET moderation_status = ?, is_approved = ? WHERE id = ?', (st, 1 if st == 'approved' else 0, rid))
            stats = query_one('SELECT AVG(rating) as avg_r, COUNT(*) as cnt FROM product_reviews WHERE product_id = ? AND is_approved = 1', (rev['product_id'],))
            execute_write('UPDATE food_products SET rating = ?, review_count = ? WHERE id = ?', (round(float(stats['avg_r'] or 4.5), 1), int(stats['cnt']), rev['product_id']))
            self._send_json({'ok': True})
            return

        m = re.match(r'^/api/admin/reviews/(\d+)/$', path)
        if method == 'DELETE' and m:
            execute_write('DELETE FROM product_reviews WHERE id = ?', (int(m.group(1)),))
            self._send_json({'ok': True})
            return

        if method == 'PUT' and path == '/api/admin/settings/':
            b = self._read_json()
            execute_write("UPDATE website_settings SET shop_name = ?, tagline = ?, support_email = ?, support_phone = ?, shop_address = ?, gst_rate = ?, delivery_fee = ?, free_delivery_threshold = ?, low_stock_threshold = ?, updated_at = datetime('now') WHERE id = 1", (str(b.get('shop_name')), str(b.get('tagline')), str(b.get('support_email')), str(b.get('support_phone')), str(b.get('shop_address')), float(b.get('gst_rate')), float(b.get('delivery_fee')), float(b.get('free_delivery_threshold')), int(b.get('low_stock_threshold'))))
            self._send_json(get_website_settings())
            return

        if method == 'GET' and path == '/api/admin/qr/logs/':
            self._send_json(query_all('SELECT * FROM qr_codes ORDER BY id DESC LIMIT 100'))
            return

        if method == 'POST' and path == '/api/admin/qr/generate/':
            b = self._read_json()
            ct, rid = b.get('code_type'), str(b.get('reference_id') or '').strip()
            if ct not in ('order', 'menu', 'table') or not rid:
                self._send_json({'error': 'Valid code_type and reference_id required.'}, 400)
                return
            tok = sign_qr_token(ct, rid)
            purl = f'/?scan_qr={quote(tok)}' if ct == 'order' else (f"/?table={quote(''.join(c for c in rid if c.isdigit()) or '1')}&token={quote(tok)}" if ct == 'table' else f'/?menu=qr&token={quote(tok)}')
            execute_write('INSERT INTO qr_codes (code_type, reference_id, token_hash, payload_url) VALUES (?, ?, ?, ?) ON CONFLICT(token_hash) DO UPDATE SET payload_url = excluded.payload_url', (ct, rid, tok, purl))
            if ct == 'order' and rid.isdigit():
                execute_write('UPDATE orders SET qr_token = ? WHERE id = ?', (tok, int(rid)))
            self._send_json({'code_type': ct, 'reference_id': rid, 'qr_token': tok, 'payload_url': purl, 'qr_svg': generate_qr_svg(tok if ct == 'order' else purl, ct[:4])})
            return

        if path == '/api/admin/banners/':
            if method == 'GET':
                self._send_json(query_all('SELECT * FROM promotional_banners ORDER BY sort_order ASC, id DESC'))
                return
            if method == 'POST':
                b = self._read_json()
                if not b.get('title') or not b.get('subtitle'):
                    self._send_json({'error': 'Banner title and subtitle are required.'}, 400)
                    return
                bid = execute_write('INSERT INTO promotional_banners (title, subtitle, badge_text, cta_label, target_category_slug, image_url, start_date, end_date) VALUES (?, ?, ?, ?, ?, ?, ?, ?)', (str(b['title']), str(b['subtitle']), str(b.get('badge_text') or 'Special Offer'), str(b.get('cta_label') or 'Order Now'), str(b.get('target_category_slug') or 'all'), str(b.get('image_url') or '/src/assets/images/photo_biryani_handi_1797061832948.jpg'), str(b.get('start_date') or '2025-01-01'), str(b.get('end_date') or '2028-12-31')))
                self._send_json(query_one('SELECT * FROM promotional_banners WHERE id = ?', (bid,)), 201)
                return

        m = re.match(r'^/api/admin/banners/(\d+)/$', path)
        if m:
            bid = int(m.group(1))
            if method == 'PUT':
                b = self._read_json()
                execute_write('UPDATE promotional_banners SET title = COALESCE(?, title), subtitle = COALESCE(?, subtitle), badge_text = COALESCE(?, badge_text), start_date = COALESCE(?, start_date), end_date = COALESCE(?, end_date), is_active = COALESCE(?, is_active) WHERE id = ?', (b.get('title'), b.get('subtitle'), b.get('badge_text'), b.get('start_date'), b.get('end_date'), (1 if b.get('is_active') else 0) if isinstance(b.get('is_active'), bool) else None, bid))
                self._send_json({'ok': True})
                return
            if method == 'DELETE':
                execute_write('DELETE FROM promotional_banners WHERE id = ?', (bid,))
                self._send_json({'ok': True})
                return

        if method == 'PUT' and path == '/api/admin/rotation/':
            b = self._read_json()
            interval = max(3, min(60, int(b.get('rotation_interval_sec') or 8)))
            ids = b.get('daily_special_ids')
            execute_write("UPDATE website_settings SET rotation_interval_sec = ?, daily_special_ids_json = COALESCE(?, daily_special_ids_json), updated_at = datetime('now') WHERE id = 1", (interval, json.dumps([int(x) for x in ids]) if isinstance(ids, list) else None))
            self._send_json({'ok': True, 'rotation_interval_sec': interval})
            return

        if method == 'POST' and path == '/api/admin/notifications/broadcast/':
            b = self._read_json()
            t, msg, cat = str(b.get('title') or '').strip(), str(b.get('message') or '').strip(), b.get('category') or 'promo'
            if not t or not msg:
                self._send_json({'error': 'Title and message are required.'}, 400)
                return
            sent, skipped = 0, 0
            for c in query_all("SELECT id, email, phone FROM users WHERE role = 'customer' AND is_active = 1"):
                out = dispatch_multi_channel_notification(int(c['id']), t, msg, cat, c['email'], c['phone'])
                if out['skippedPromo']:
                    skipped += 1
                elif out['deliveredChannels']:
                    sent += 1
            self._send_json({'sent_users': sent, 'skipped_no_consent': skipped})
            return

        if method == 'GET' and path == '/api/admin/scheduled-orders/':
            rows = query_all('SELECT so.*, u.full_name as customer_name, u.email as customer_email, u.phone as customer_phone FROM scheduled_orders so JOIN users u ON u.id = so.user_id ORDER BY so.scheduled_date ASC, so.id DESC')
            self._send_json([{**r, 'items': json.loads(str(r.get('items_json') or '[]')), 'address': json.loads(str(r.get('address_snapshot_json') or '{}'))} for r in rows])
            return

        m = re.match(r'^/api/admin/scheduled-orders/(\d+)/action/$', path)
        if method == 'POST' and m:
            sid = int(m.group(1))
            act = self._read_json().get('action')
            if act == 'remind':
                execute_write("UPDATE scheduled_orders SET status = 'REMINDED', last_reminded_at = datetime('now') WHERE id = ?", (sid,))
            elif act == 'dispatch':
                execute_write("UPDATE scheduled_orders SET status = 'DISPATCHED' WHERE id = ?", (sid,))
            elif act == 'cancel':
                execute_write("UPDATE scheduled_orders SET status = 'CANCELLED' WHERE id = ?", (sid,))
            self._send_json({'ok': True})
            return

        if method == 'GET' and path == '/api/admin/referrals/':
            refs = query_all('SELECT r.*, u1.full_name as referrer_name, u2.full_name as referred_name FROM referrals r JOIN users u1 ON u1.id = r.referrer_user_id LEFT JOIN users u2 ON u2.id = r.referred_user_id ORDER BY r.id DESC LIMIT 100')
            stats = query_all('SELECT platform, target_type, COUNT(*) as shares_count FROM social_shares GROUP BY platform, target_type ORDER BY shares_count DESC')
            self._send_json({'referrals': refs, 'shareStats': stats})
            return

        if path == '/api/admin/restaurants/':
            if method == 'GET':
                rests = query_all('SELECT * FROM restaurants ORDER BY id ASC')
                self._send_json([{**r, 'tables': query_all('SELECT * FROM restaurant_tables WHERE restaurant_id = ? ORDER BY table_number ASC', (r['id'],))} for r in rests])
                return
            if method == 'POST':
                b = self._read_json()
                name, addr, ph = str(b.get('name') or '').strip(), str(b.get('address') or '').strip(), str(b.get('phone') or '').strip()
                if not name or not addr or not ph:
                    self._send_json({'error': 'Name, address, and phone are required.'}, 400)
                    return
                slug = f"{re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') or 'kitchen'}-{secrets.token_hex(2)}"
                rid = execute_write('INSERT INTO restaurants (name, slug, cuisine, address, phone, menu_qr_token) VALUES (?, ?, ?, ?, ?, ?)', (name, slug, str(b.get('cuisine') or 'Multi-Cuisine'), addr, ph, sign_qr_token('menu', slug)))
                for t in range(1, max(1, min(20, int(b.get('tables_count') or 6))) + 1):
                    execute_write('INSERT INTO restaurant_tables (restaurant_id, table_number, qr_token) VALUES (?, ?, ?)', (rid, t, sign_qr_token('table', f'{slug}_t{t}')))
                self._send_json(query_one('SELECT * FROM restaurants WHERE id = ?', (rid,)), 201)
                return

        if method == 'POST' and path == '/api/admin/backup/':
            bdir = get_backups_root()
            bdir.mkdir(parents=True, exist_ok=True)
            bname = f"foodshop_{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H-%M-%SZ')}.db"
            dest = resolve_safe_path(bdir, bname)
            shutil.copy2(get_db_path(), dest)
            existing = sorted([f.name for f in bdir.iterdir() if f.name.endswith('.db')], reverse=True)[:10]
            self._send_json({'ok': True, 'filename': bname, 'size_bytes': dest.stat().st_size, 'backups': existing})
            return

        self._send_json({'error': f'Not found: {path}'}, 404)


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> None:
    _stop_previous_instance()
    if _try_run_native_django():
        return
    server = ReusableThreadingHTTPServer(('127.0.0.1', PORT), HarvestApiHandler)
    print(f'[HarvestBasket Python/SQLite API] Listening on http://127.0.0.1:{PORT} (foodshop.db)', flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
