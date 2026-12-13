"""DRF APIViews for Accounts, Passkeys, Catalog, Dynamic Storefront, Chatbot & Restaurants."""
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
import secrets
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core_api.authentication import (
    IsAuthenticatedUser,
    hash_password,
    sign_jwt,
    verify_jwt,
    verify_password,
)
from core_api.db import db_transaction, execute_write, query_all, query_one
from core_api.serializers import (
    AddressSerializer,
    ChangePasswordSerializer,
    LoginSerializer,
    ProfileUpdateSerializer,
    RegisterSerializer,
    SandboxSessionSerializer,
)
from core_api.services import (
    dispatch_multi_channel_notification,
    get_or_create_notification_prefs,
    get_or_create_wishlist,
    get_website_settings,
    handle_food_chatbot_query,
    queue_email,
    serialize_product_row,
)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')


def _b64url_decode(encoded: str) -> bytes:
    padding = '=' * ((4 - len(encoded) % 4) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


class WebsiteSettingsView(APIView):
    permission_classes = [AllowAny]

    def get(self, _request):
        return Response(get_website_settings())


class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        ser = RegisterSerializer(data=request.data)
        if not ser.is_valid():
            err = ser.errors.get('error') or 'Please complete all valid registration fields (8+ char password).'
            return Response({'error': err[0] if isinstance(err, list) else str(err)}, status=status.HTTP_400_BAD_REQUEST)

        data = ser.validated_data
        email = data['email'].strip().lower()
        if query_one('SELECT id FROM users WHERE email = ?', (email,)):
            return Response({'error': 'An account with this email already exists.'}, status=status.HTTP_409_CONFLICT)

        referred_by_id = None
        clean_ref = (data.get('referral_code') or '').strip().upper()
        if clean_ref:
            owner = query_one('SELECT id FROM users WHERE referral_code = ?', (clean_ref,))
            if owner:
                referred_by_id = int(owner['id'])

        verify_code = str(secrets.randbelow(899999) + 100000)
        full_name = data['full_name'].strip()
        phone = data['phone'].strip()

        with db_transaction() as conn:
            cur = conn.execute(
                '''
                INSERT INTO users (
                    full_name, email, phone, password_hash, role, email_verified, email_verification_token, referred_by_user_id
                ) VALUES (?, ?, ?, ?, 'customer', 0, ?, ?)
                ''',
                (full_name, email, phone, hash_password(data['password']), verify_code, referred_by_id),
            )
            user_id = int(cur.lastrowid)
            prefix = (''.join(ch for ch in full_name.upper() if ch.isalpha()) or 'HB')[:4]
            my_ref_code = f'{prefix}{100 + user_id}'
            conn.execute('UPDATE users SET referral_code = ? WHERE id = ?', (my_ref_code, user_id))
            conn.execute('INSERT INTO user_profiles (user_id) VALUES (?)', (user_id,))
            if referred_by_id:
                conn.execute(
                    "INSERT INTO referrals (referrer_user_id, referred_user_id, referral_code, visit_count, status) VALUES (?, ?, ?, 1, 'REGISTERED')",
                    (referred_by_id, user_id, clean_ref),
                )

        get_or_create_notification_prefs(user_id)
        dispatch_multi_channel_notification(
            user_id=user_id,
            email=email,
            phone=phone,
            title='Welcome & Verify Your HarvestBasket Email',
            message=f'Hi {full_name}, your account is ready! Email verification code: {verify_code}. Use WELCOME50 for ₹50 off your first feast.',
            category='account',
        )

        user = query_one(
            'SELECT id, full_name, email, phone, role, email_verified, referral_code, reward_points FROM users WHERE id = ?',
            (user_id,),
        )
        is_prod = os.environ.get('DJANGO_DEBUG', 'True').lower() in ('0', 'false')
        return Response(
            {
                'user': user,
                'preview_verification_code': None if is_prod else verify_code,
                'access': sign_jwt(user_id, 'customer', 'access'),
                'refresh': sign_jwt(user_id, 'customer', 'refresh'),
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        ser = LoginSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'error': 'Email and password are required.'}, status=status.HTTP_400_BAD_REQUEST)
        email = ser.validated_data['email'].strip().lower()
        password = ser.validated_data['password']
        row = query_one('SELECT id, full_name, email, phone, password_hash, role, is_active FROM users WHERE email = ?', (email,))
        if not row or not verify_password(password, row['password_hash']):
            return Response({'error': 'Invalid email or password.'}, status=status.HTTP_401_UNAUTHORIZED)
        if not row['is_active']:
            return Response({'error': 'Your account has been suspended. Please contact support.'}, status=status.HTTP_403_FORBIDDEN)
        return Response(
            {
                'user': {
                    'id': row['id'],
                    'full_name': row['full_name'],
                    'email': row['email'],
                    'phone': row['phone'],
                    'role': row['role'],
                },
                'access': sign_jwt(int(row['id']), str(row['role']), 'access'),
                'refresh': sign_jwt(int(row['id']), str(row['role']), 'refresh'),
            }
        )


class SandboxSessionView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        ser = SandboxSessionSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'error': 'Valid role required.'}, status=status.HTTP_400_BAD_REQUEST)
        role = ser.validated_data['role']
        row = query_one(
            'SELECT id, full_name, email, phone, role, is_active FROM users WHERE role = ? AND is_active = 1 ORDER BY id ASC LIMIT 1',
            (role,),
        )
        if not row:
            return Response({'error': 'No active portal account found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(
            {
                'user': row,
                'access': sign_jwt(int(row['id']), str(row['role']), 'access'),
                'refresh': sign_jwt(int(row['id']), str(row['role']), 'refresh'),
            }
        )


class RefreshTokenView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        refresh = request.data.get('refresh', '')
        decoded = verify_jwt(refresh) if refresh else None
        if not decoded or decoded.get('type') != 'refresh':
            return Response({'error': 'Invalid or expired refresh token.'}, status=status.HTTP_401_UNAUTHORIZED)
        user = query_one('SELECT id, role, is_active FROM users WHERE id = ?', (int(decoded['sub']),))
        if not user or not user['is_active']:
            return Response({'error': 'Account inactive.'}, status=status.HTTP_401_UNAUTHORIZED)
        return Response({'access': sign_jwt(int(user['id']), str(user['role']), 'access')})


class LogoutView(APIView):
    permission_classes = [AllowAny]

    def post(self, _request):
        return Response({'ok': True})


class ForgotPasswordView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        email = str(request.data.get('email') or '').strip().lower()
        if not email:
            return Response({'error': 'Email address is required.'}, status=status.HTTP_400_BAD_REQUEST)
        user = query_one('SELECT id, email, full_name FROM users WHERE email = ?', (email,))
        if not user:
            return Response({'message': 'If an account matches that email, a reset token has been generated.'})
        raw_token = secrets.token_hex(24)
        token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
        execute_write(
            'INSERT INTO password_reset_tokens (user_id, token_hash, expires_at) VALUES (?, ?, ?)',
            (user['id'], token_hash, expires_at),
        )
        queue_email(user['email'], 'HarvestBasket Password Reset', f"Hi {user['full_name']}, use this 15-minute reset token: {raw_token}")
        is_prod = os.environ.get('DJANGO_DEBUG', 'True').lower() in ('0', 'false')
        return Response(
            {
                'message': 'Password reset token generated (valid for 15 minutes).',
                'preview_reset_token': None if is_prod else raw_token,
            }
        )


class ResetPasswordView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        token = str(request.data.get('token') or '').strip()
        new_password = str(request.data.get('new_password') or '')
        if not token or len(new_password) < 8:
            return Response({'error': 'Valid reset token and 8+ character password are required.'}, status=status.HTTP_400_BAD_REQUEST)
        token_hash = hashlib.sha256(token.encode('utf-8')).hexdigest()
        record = query_one('SELECT id, user_id, expires_at, used FROM password_reset_tokens WHERE token_hash = ?', (token_hash,))
        now_iso = datetime.now(timezone.utc).isoformat()
        if not record or record['used'] or str(record['expires_at']) < now_iso:
            return Response({'error': 'Reset token is invalid or expired.'}, status=status.HTTP_400_BAD_REQUEST)
        with db_transaction() as conn:
            conn.execute("UPDATE users SET password_hash = ?, updated_at = datetime('now') WHERE id = ?", (hash_password(new_password), record['user_id']))
            conn.execute('UPDATE password_reset_tokens SET used = 1 WHERE id = ?', (record['id'],))
        return Response({'message': 'Password updated successfully. You can now log in.'})


class VerifyEmailView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        code_input = str(request.data.get('verification_code') or '').strip()
        user = query_one('SELECT id, email, full_name, email_verified, email_verification_token FROM users WHERE id = ?', (request.user.id,))
        if not code_input:
            new_code = str(secrets.randbelow(899999) + 100000)
            execute_write('UPDATE users SET email_verification_token = ? WHERE id = ?', (new_code, user['id']))
            dispatch_multi_channel_notification(
                user_id=int(user['id']),
                email=user['email'],
                title='Verify Your HarvestBasket Email',
                message=f"Hi {user['full_name']}, your email verification code is {new_code}.",
                category='account',
            )
            is_prod = os.environ.get('DJANGO_DEBUG', 'True').lower() in ('0', 'false')
            return Response({'sent': True, 'preview_code': None if is_prod else new_code})

        if user.get('email_verification_token') and code_input != user['email_verification_token']:
            return Response({'error': 'Invalid email verification code.'}, status=status.HTTP_400_BAD_REQUEST)
        execute_write('UPDATE users SET email_verified = 1, email_verification_token = NULL WHERE id = ?', (user['id'],))
        return Response({'verified': True})


class ProfileView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request):
        profile = query_one(
            '''
            SELECT u.id, u.full_name, u.email, u.phone, u.role, u.email_verified, u.referral_code, u.reward_points, u.created_at,
                   up.avatar_color, up.dietary_pref, up.bio
            FROM users u
            LEFT JOIN user_profiles up ON up.user_id = u.id
            WHERE u.id = ?
            ''',
            (request.user.id,),
        )
        addresses = query_all('SELECT * FROM addresses WHERE user_id = ? ORDER BY is_default DESC, id DESC', (request.user.id,))
        passkeys = query_all('SELECT id, credential_id, device_name, created_at FROM biometric_credentials WHERE user_id = ?', (request.user.id,))
        emails = query_all('SELECT id, subject, body, status, created_at FROM email_outbox WHERE recipient_email = ? ORDER BY id DESC LIMIT 15', (request.user.email,))
        return Response({'profile': profile, 'addresses': addresses, 'passkeys': passkeys, 'emails': emails})

    def put(self, request):
        ser = ProfileUpdateSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'error': 'Full name and phone are required.'}, status=status.HTTP_400_BAD_REQUEST)
        d = ser.validated_data
        with db_transaction() as conn:
            conn.execute("UPDATE users SET full_name = ?, phone = ?, updated_at = datetime('now') WHERE id = ?", (d['full_name'].strip(), d['phone'].strip(), request.user.id))
            conn.execute(
                '''
                INSERT INTO user_profiles (user_id, dietary_pref, bio, updated_at)
                VALUES (?, ?, ?, datetime('now'))
                ON CONFLICT(user_id) DO UPDATE SET dietary_pref = excluded.dietary_pref, bio = excluded.bio, updated_at = datetime('now')
                ''',
                (request.user.id, d['dietary_pref'], d.get('bio', '')),
            )
        return Response({'ok': True})


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        ser = ChangePasswordSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'error': 'Current password and 8+ character new password required.'}, status=status.HTTP_400_BAD_REQUEST)
        row = query_one('SELECT password_hash FROM users WHERE id = ?', (request.user.id,))
        if not verify_password(ser.validated_data['current_password'], row['password_hash']):
            return Response({'error': 'Current password is incorrect.'}, status=status.HTTP_400_BAD_REQUEST)
        execute_write("UPDATE users SET password_hash = ?, updated_at = datetime('now') WHERE id = ?", (hash_password(ser.validated_data['new_password']), request.user.id))
        return Response({'ok': True})


class AddressListCreateView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request):
        return Response(query_all('SELECT * FROM addresses WHERE user_id = ? ORDER BY is_default DESC, id DESC', (request.user.id,)))

    def post(self, request):
        ser = AddressSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'error': 'All address fields are required.'}, status=status.HTTP_400_BAD_REQUEST)
        d = ser.validated_data
        with db_transaction() as conn:
            if d.get('is_default'):
                conn.execute('UPDATE addresses SET is_default = 0 WHERE user_id = ?', (request.user.id,))
            cur = conn.execute(
                '''
                INSERT INTO addresses (user_id, recipient_name, phone, street, city, state, postal_code, instructions, is_default)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    request.user.id,
                    d['recipient_name'],
                    d['phone'],
                    d['street'],
                    d['city'],
                    d['state'],
                    d['postal_code'],
                    d.get('instructions', ''),
                    1 if d.get('is_default') else 0,
                ),
            )
            addr_id = int(cur.lastrowid)
        return Response(query_one('SELECT * FROM addresses WHERE id = ?', (addr_id,)), status=status.HTTP_201_CREATED)


class AddressDetailView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def put(self, request, addr_id: int):
        ser = AddressSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'error': 'All address fields are required.'}, status=status.HTTP_400_BAD_REQUEST)
        d = ser.validated_data
        with db_transaction() as conn:
            if d.get('is_default'):
                conn.execute('UPDATE addresses SET is_default = 0 WHERE user_id = ?', (request.user.id,))
            conn.execute(
                '''
                UPDATE addresses
                SET recipient_name = ?, phone = ?, street = ?, city = ?, state = ?, postal_code = ?, instructions = ?, is_default = ?
                WHERE id = ? AND user_id = ?
                ''',
                (
                    d['recipient_name'],
                    d['phone'],
                    d['street'],
                    d['city'],
                    d['state'],
                    d['postal_code'],
                    d.get('instructions', ''),
                    1 if d.get('is_default') else 0,
                    addr_id,
                    request.user.id,
                ),
            )
        return Response({'ok': True})

    def delete(self, request, addr_id: int):
        execute_write('DELETE FROM addresses WHERE id = ? AND user_id = ?', (addr_id, request.user.id))
        return Response({'ok': True})


# ---------------- BIOMETRIC WEBAUTHN PASSKEYS ----------------
class BiometricRegisterOptionsView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        challenge = _b64url_encode(secrets.token_bytes(32))
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
        execute_write(
            'INSERT INTO webauthn_challenges (challenge, user_id, type, expires_at) VALUES (?, ?, ?, ?)',
            (challenge, request.user.id, 'register', expires_at),
        )
        existing = query_all('SELECT credential_id FROM biometric_credentials WHERE user_id = ?', (request.user.id,))
        return Response(
            {
                'challenge': challenge,
                'rp': {'name': 'HarvestBasket Food Shop'},
                'user': {
                    'id': _b64url_encode(str(request.user.id).encode('utf-8')),
                    'name': request.user.email,
                    'displayName': request.user.full_name,
                },
                'pubKeyCredParams': [{'type': 'public-key', 'alg': -7}],
                'excludeCredentials': [{'type': 'public-key', 'id': c['credential_id']} for c in existing],
            }
        )


class BiometricRegisterVerifyView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        challenge = request.data.get('challenge')
        credential_id = request.data.get('credential_id')
        client_data_json = request.data.get('client_data_json')
        public_key_spki = request.data.get('public_key_spki') or 'webauthn-attestation'
        device_name = request.data.get('device_name') or 'Biometric Passkey'
        if not challenge or not credential_id or not client_data_json:
            return Response({'error': 'Incomplete WebAuthn registration payload.'}, status=status.HTTP_400_BAD_REQUEST)

        ch_row = query_one(
            'SELECT * FROM webauthn_challenges WHERE challenge = ? AND user_id = ? AND type = ?',
            (challenge, request.user.id, 'register'),
        )
        if not ch_row or ch_row['used'] or str(ch_row['expires_at']) < datetime.now(timezone.utc).isoformat():
            return Response({'error': 'Registration challenge expired or already used.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            client_data = json.loads(_b64url_decode(client_data_json).decode('utf-8'))
            if client_data.get('type') != 'webauthn.create' or client_data.get('challenge') != challenge:
                return Response({'error': 'WebAuthn clientData challenge mismatch.'}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            return Response({'error': 'Invalid clientDataJSON.'}, status=status.HTTP_400_BAD_REQUEST)

        with db_transaction() as conn:
            conn.execute('UPDATE webauthn_challenges SET used = 1 WHERE id = ?', (ch_row['id'],))
            conn.execute(
                'INSERT INTO biometric_credentials (user_id, credential_id, public_key_spki, device_name) VALUES (?, ?, ?, ?)',
                (request.user.id, credential_id, public_key_spki, device_name),
            )
        return Response({'ok': True, 'message': 'Passkey registered securely.'})


class BiometricLoginOptionsView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        email = str(request.data.get('email') or '').strip().lower()
        user = query_one('SELECT id FROM users WHERE email = ?', (email,)) if email else None
        challenge = _b64url_encode(secrets.token_bytes(32))
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
        execute_write(
            'INSERT INTO webauthn_challenges (challenge, user_id, type, expires_at) VALUES (?, ?, ?, ?)',
            (challenge, user['id'] if user else None, 'login', expires_at),
        )
        creds = query_all('SELECT credential_id FROM biometric_credentials WHERE user_id = ?', (user['id'],)) if user else []
        return Response(
            {'challenge': challenge, 'allowCredentials': [{'type': 'public-key', 'id': c['credential_id']} for c in creds]}
        )


class BiometricLoginVerifyView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        challenge = request.data.get('challenge')
        credential_id = request.data.get('credential_id')
        client_data_json = request.data.get('client_data_json')
        authenticator_data = request.data.get('authenticator_data')
        if not challenge or not credential_id or not client_data_json or not authenticator_data:
            return Response({'error': 'Incomplete WebAuthn assertion payload.'}, status=status.HTTP_400_BAD_REQUEST)

        ch_row = query_one('SELECT * FROM webauthn_challenges WHERE challenge = ? AND type = ?', (challenge, 'login'))
        if not ch_row or ch_row['used'] or str(ch_row['expires_at']) < datetime.now(timezone.utc).isoformat():
            return Response({'error': 'Login challenge expired or already used.'}, status=status.HTTP_400_BAD_REQUEST)

        cred = query_one(
            '''
            SELECT bc.*, u.id as u_id, u.full_name, u.email, u.phone, u.role, u.is_active
            FROM biometric_credentials bc
            JOIN users u ON u.id = bc.user_id
            WHERE bc.credential_id = ?
            ''',
            (credential_id,),
        )
        if not cred or not cred['is_active']:
            return Response({'error': 'Registered passkey not found.'}, status=status.HTTP_401_UNAUTHORIZED)

        try:
            client_data = json.loads(_b64url_decode(client_data_json).decode('utf-8'))
            if client_data.get('type') != 'webauthn.get' or client_data.get('challenge') != challenge:
                return Response({'error': 'WebAuthn challenge verification failed.'}, status=status.HTTP_401_UNAUTHORIZED)
            auth_buf = _b64url_decode(authenticator_data)
            if len(auth_buf) < 37 or (auth_buf[32] & 0x01) == 0:
                return Response({'error': 'User presence bit missing in authenticator data.'}, status=status.HTTP_401_UNAUTHORIZED)
        except Exception:
            return Response({'error': 'Passkey verification failed.'}, status=status.HTTP_401_UNAUTHORIZED)

        execute_write('UPDATE webauthn_challenges SET used = 1 WHERE id = ?', (ch_row['id'],))
        execute_write('UPDATE biometric_credentials SET counter = counter + 1 WHERE id = ?', (cred['id'],))
        return Response(
            {
                'user': {
                    'id': cred['u_id'],
                    'full_name': cred['full_name'],
                    'email': cred['email'],
                    'phone': cred['phone'],
                    'role': cred['role'],
                },
                'access': sign_jwt(int(cred['u_id']), str(cred['role']), 'access'),
                'refresh': sign_jwt(int(cred['u_id']), str(cred['role']), 'refresh'),
            }
        )


class BiometricDeleteView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def delete(self, request, cred_id: int):
        execute_write('DELETE FROM biometric_credentials WHERE id = ? AND user_id = ?', (cred_id, request.user.id))
        return Response({'ok': True})


# ---------------- CATEGORIES & PRODUCTS ----------------
class CategoryListView(APIView):
    permission_classes = [AllowAny]

    def get(self, _request):
        cats = query_all(
            '''
            SELECT c.*, COUNT(p.id) as product_count
            FROM categories c
            LEFT JOIN food_products p ON p.category_id = c.id AND p.is_available = 1
            GROUP BY c.id
            ORDER BY c.sort_order ASC, c.id ASC
            '''
        )
        return Response(cats)


class ProductListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        qp = request.query_params
        search = str(qp.get('search') or '').strip()
        category = str(qp.get('category') or '').strip()
        veg_filter = str(qp.get('veg') or '').strip()
        min_price = qp.get('min_price')
        max_price = qp.get('max_price')
        min_rating = qp.get('min_rating')
        include_unavailable = qp.get('include_unavailable') == 'true'
        available_only = qp.get('available_only') == 'true'
        featured = qp.get('featured') == 'true'
        bestseller = qp.get('bestseller') == 'true'
        sort = str(qp.get('sort') or 'popular')
        page = max(1, int(qp.get('page') or 1))
        page_size = min(100, max(1, int(qp.get('page_size') or 24)))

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

        total_row = query_one(
            f'SELECT COUNT(*) as total FROM food_products p JOIN categories c ON c.id = p.category_id WHERE {where_sql}',
            params,
        )
        total = int(total_row['total'])
        offset = (page - 1) * page_size
        rows = query_all(
            f'''
            SELECT p.*, c.name as category_name, c.slug as category_slug
            FROM food_products p
            JOIN categories c ON c.id = p.category_id
            WHERE {where_sql}
            ORDER BY {order_by}
            LIMIT ? OFFSET ?
            ''',
            [*params, page_size, offset],
        )
        return Response(
            {
                'total': total,
                'page': page,
                'page_size': page_size,
                'total_pages': max(1, math.ceil(total / page_size)),
                'items': [serialize_product_row(r) for r in rows],
            }
        )


class ProductSearchView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        q = str(request.query_params.get('q') or '').strip()
        if not q:
            return Response({'items': []})
        pat = f'%{q}%'
        rows = query_all(
            '''
            SELECT p.*, c.name as category_name, c.slug as category_slug
            FROM food_products p
            JOIN categories c ON c.id = p.category_id
            WHERE p.is_available = 1 AND p.stock > 0 AND (p.name LIKE ? OR p.ingredients LIKE ? OR c.name LIKE ?)
            ORDER BY p.sales_count DESC
            LIMIT 20
            ''',
            (pat, pat, pat),
        )
        return Response({'items': [serialize_product_row(r) for r in rows]})


class ProductDetailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, product_id: int):
        product = query_one(
            '''
            SELECT p.*, c.name as category_name, c.slug as category_slug
            FROM food_products p
            JOIN categories c ON c.id = p.category_id
            WHERE p.id = ?
            ''',
            (product_id,),
        )
        if not product:
            return Response({'error': 'Food product not found.'}, status=status.HTTP_404_NOT_FOUND)
        if request.user:
            execute_write(
                '''
                INSERT INTO recently_viewed_products (user_id, product_id, viewed_at)
                VALUES (?, ?, datetime('now'))
                ON CONFLICT(user_id, product_id) DO UPDATE SET viewed_at = datetime('now')
                ''',
                (request.user.id, product_id),
            )
        reviews = query_all(
            '''
            SELECT r.*, u.full_name as reviewer_name
            FROM product_reviews r
            JOIN users u ON u.id = r.user_id
            WHERE r.product_id = ? AND r.is_approved = 1
            ORDER BY r.id DESC
            ''',
            (product_id,),
        )
        out = serialize_product_row(product)
        out['reviews'] = reviews
        return Response(out)


class RecommendationsView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        pref_cats: list[int] = []
        if request.user:
            rows = query_all(
                '''
                SELECT DISTINCT p.category_id
                FROM (
                    SELECT oi.product_id FROM order_items oi JOIN orders o ON o.id = oi.order_id WHERE o.user_id = ?
                    UNION
                    SELECT wi.product_id FROM wishlist_items wi JOIN wishlists w ON w.id = wi.wishlist_id WHERE w.user_id = ?
                    UNION
                    SELECT rv.product_id FROM recently_viewed_products rv WHERE rv.user_id = ?
                ) src
                JOIN food_products p ON p.id = src.product_id
                LIMIT 5
                ''',
                (request.user.id, request.user.id, request.user.id),
            )
            pref_cats = [int(r['category_id']) for r in rows]

        if pref_cats:
            placeholders = ','.join('?' for _ in pref_cats)
            rows = query_all(
                f'''
                SELECT p.*, c.name as category_name, c.slug as category_slug
                FROM food_products p
                JOIN categories c ON c.id = p.category_id
                WHERE p.is_available = 1 AND p.stock > 0
                ORDER BY (CASE WHEN p.category_id IN ({placeholders}) THEN 0 ELSE 1 END), p.sales_count DESC, p.rating DESC
                LIMIT 8
                ''',
                pref_cats,
            )
        else:
            rows = query_all(
                '''
                SELECT p.*, c.name as category_name, c.slug as category_slug
                FROM food_products p
                JOIN categories c ON c.id = p.category_id
                WHERE p.is_available = 1 AND p.stock > 0
                ORDER BY p.sales_count DESC, p.rating DESC
                LIMIT 8
                '''
            )
        return Response({'items': [serialize_product_row(r) for r in rows]})


class RecentlyViewedView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request):
        rows = query_all(
            '''
            SELECT p.*, c.name as category_name, c.slug as category_slug, rv.viewed_at
            FROM recently_viewed_products rv
            JOIN food_products p ON p.id = rv.product_id
            JOIN categories c ON c.id = p.category_id
            WHERE rv.user_id = ?
            ORDER BY rv.viewed_at DESC
            LIMIT 10
            ''',
            (request.user.id,),
        )
        return Response({'items': [serialize_product_row(r) for r in rows]})


class WishlistView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request):
        wid = get_or_create_wishlist(request.user.id)
        rows = query_all(
            '''
            SELECT p.*, c.name as category_name, c.slug as category_slug
            FROM wishlist_items wi
            JOIN food_products p ON p.id = wi.product_id
            JOIN categories c ON c.id = p.category_id
            WHERE wi.wishlist_id = ?
            ORDER BY wi.id DESC
            ''',
            (wid,),
        )
        return Response({'items': [serialize_product_row(r) for r in rows]})


class WishlistToggleView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        product_id = int(request.data.get('product_id') or 0)
        wid = get_or_create_wishlist(request.user.id)
        existing = query_one('SELECT id FROM wishlist_items WHERE wishlist_id = ? AND product_id = ?', (wid, product_id))
        if existing:
            execute_write('DELETE FROM wishlist_items WHERE wishlist_id = ? AND product_id = ?', (wid, product_id))
            return Response({'added': False})
        execute_write('INSERT INTO wishlist_items (wishlist_id, product_id) VALUES (?, ?)', (wid, product_id))
        return Response({'added': True})


class CouponsPublicView(APIView):
    permission_classes = [AllowAny]

    def get(self, _request):
        return Response(
            query_all(
                "SELECT id, code, description, discount_type, discount_value, min_order_amount, max_discount, expires_at FROM coupons WHERE is_active = 1 AND expires_at > datetime('now')"
            )
        )


class DynamicStorefrontView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        cfg = get_website_settings()
        today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        banners = query_all(
            '''
            SELECT * FROM promotional_banners
            WHERE is_active = 1 AND start_date <= ? AND end_date >= ?
            ORDER BY sort_order ASC, id ASC
            ''',
            (today, today),
        )
        featured = [
            serialize_product_row(r)
            for r in query_all(
                '''
                SELECT p.*, c.name as category_name, c.slug as category_slug
                FROM food_products p
                JOIN categories c ON c.id = p.category_id
                WHERE p.is_featured = 1 AND p.is_available = 1 AND p.stock > 0
                ORDER BY p.sales_count DESC
                LIMIT 12
                '''
            )
        ]

        try:
            special_ids = [int(x) for x in json.loads(cfg.get('daily_special_ids_json') or '[]')]
        except Exception:
            special_ids = []

        if special_ids:
            placeholders = ','.join('?' for _ in special_ids)
            daily_specials = [
                serialize_product_row(r)
                for r in query_all(
                    f'''
                    SELECT p.*, c.name as category_name, c.slug as category_slug
                    FROM food_products p
                    JOIN categories c ON c.id = p.category_id
                    WHERE p.id IN ({placeholders}) AND p.is_available = 1 AND p.stock > 0
                    ''',
                    special_ids,
                )
            ]
        else:
            daily_specials = featured[:6]

        recs = RecommendationsView().get(request).data['items']
        return Response(
            {
                'rotation_interval_sec': int(cfg.get('rotation_interval_sec') or 8),
                'banners': banners,
                'featured_dishes': featured,
                'daily_specials': daily_specials,
                'recommendations': recs,
            }
        )


class TestimonialsView(APIView):
    permission_classes = [AllowAny]

    def get(self, _request):
        return Response(
            query_all(
                '''
                SELECT r.id, r.rating, r.comment, r.photo_url, r.created_at,
                       u.full_name as reviewer_name,
                       p.id as product_id, p.name as product_name, p.image_url as product_image
                FROM product_reviews r
                JOIN users u ON u.id = r.user_id
                JOIN food_products p ON p.id = r.product_id
                WHERE r.is_approved = 1 AND r.rating >= 4
                ORDER BY (CASE WHEN r.photo_url IS NOT NULL THEN 0 ELSE 1 END), r.id DESC
                LIMIT 8
                '''
            )
        )


class ChatbotHistoryView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        session_id = str(request.query_params.get('session_id') or 'guest')
        rows = (
            query_all('SELECT * FROM chatbot_conversations WHERE user_id = ? ORDER BY id ASC LIMIT 50', (request.user.id,))
            if request.user
            else query_all('SELECT * FROM chatbot_conversations WHERE session_id = ? AND user_id IS NULL ORDER BY id ASC LIMIT 50', (session_id,))
        )
        return Response([{**r, 'products': json.loads(str(r.get('products_json') or '[]'))} for r in rows])


class ChatbotMessageView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        msg = str(request.data.get('message') or '').strip()
        session_id = str(request.data.get('session_id') or 'guest')
        if not msg:
            return Response({'error': 'Message cannot be empty.'}, status=status.HTTP_400_BAD_REQUEST)
        uid = request.user.id if request.user else None
        execute_write('INSERT INTO chatbot_conversations (user_id, session_id, role, message) VALUES (?, ?, ?, ?)', (uid, session_id, 'user', msg))
        answer = handle_food_chatbot_query(msg, uid)
        execute_write(
            'INSERT INTO chatbot_conversations (user_id, session_id, role, message, products_json) VALUES (?, ?, ?, ?, ?)',
            (uid, session_id, 'assistant', answer['reply'], json.dumps(answer['products'])),
        )
        return Response(answer)


class ChatbotEscalateView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        summary = str(request.data.get('summary') or '').strip() or 'Escalated from Food Assistant Chatbot'
        session_id = str(request.data.get('session_id') or 'guest')
        recent = query_all(
            'SELECT role, message FROM chatbot_conversations WHERE user_id = ? OR session_id = ? ORDER BY id DESC LIMIT 6',
            (request.user.id, session_id),
        )
        transcript = '\n'.join(f"{'Customer' if m['role'] == 'user' else 'Bot'}: {m['message']}" for m in reversed(recent))
        with db_transaction() as conn:
            cur = conn.execute(
                "INSERT INTO support_conversations (user_id, subject, status, escalated_from_chatbot) VALUES (?, ?, 'OPEN', 1)",
                (request.user.id, summary),
            )
            conv_id = int(cur.lastrowid)
            conn.execute(
                'INSERT INTO support_messages (conversation_id, sender_id, sender_role, message, delivery_status) VALUES (?, ?, ?, ?, ?)',
                (conv_id, request.user.id, request.user.role, f'[Escalated Chatbot Transcript]\n{transcript or "Customer requested human support."}', 'delivered'),
            )
        return Response({'conversation_id': conv_id}, status=status.HTTP_201_CREATED)


class RestaurantsPublicView(APIView):
    permission_classes = [AllowAny]

    def get(self, _request):
        rests = query_all('SELECT * FROM restaurants WHERE is_active = 1 ORDER BY id ASC')
        return Response(
            [
                {**r, 'tables': query_all('SELECT * FROM restaurant_tables WHERE restaurant_id = ? ORDER BY table_number ASC', (r['id'],))}
                for r in rests
            ]
        )
