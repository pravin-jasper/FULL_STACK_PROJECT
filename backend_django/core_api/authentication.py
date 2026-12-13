"""DRF JWT authentication, PBKDF2-SHA512 passwords, and RBAC permission classes."""
import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import secrets
import time
try:
    from django.conf import settings as _django_settings
except ImportError:
    _django_settings = None

try:
    from rest_framework.authentication import BaseAuthentication
    from rest_framework.exceptions import AuthenticationFailed
    from rest_framework.permissions import BasePermission
except ImportError:
    BaseAuthentication = object
    BasePermission = object

    class AuthenticationFailed(Exception):
        pass

from core_api.db import query_one

_RUNTIME_HMAC_FALLBACK = secrets.token_hex(48)


def get_jwt_secret() -> str:
    env_secret = os.environ.get('JWT_SECRET', '')
    if len(env_secret) >= 16:
        return env_secret
    cfg_secret = getattr(_django_settings, 'SECRET_KEY', '') if _django_settings is not None else ''
    return cfg_secret or _RUNTIME_HMAC_FALLBACK


def get_app_hmac_secret() -> str:
    qr_secret = os.environ.get('QR_HMAC_SECRET', '')
    if len(qr_secret) >= 16:
        return qr_secret
    return get_jwt_secret()


def get_razorpay_secret() -> str:
    return os.environ.get('RAZORPAY_KEY_SECRET') or f'rzp_sandbox_{get_app_hmac_secret()}'


def get_razorpay_webhook_secret() -> str:
    return os.environ.get('RAZORPAY_WEBHOOK_SECRET') or f'rzp_whsec_{get_app_hmac_secret()}'


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac('sha512', password.encode('utf-8'), salt.encode('utf-8'), 120000, dklen=64).hex()
    return f'pbkdf2_sha512${salt}${derived}'


def verify_password(password: str, stored_hash: str) -> bool:
    parts = (stored_hash or '').split('$')
    if len(parts) != 3 or parts[0] != 'pbkdf2_sha512':
        return False
    _, salt, original_hex = parts
    derived_hex = hashlib.pbkdf2_hmac('sha512', password.encode('utf-8'), salt.encode('utf-8'), 120000, dklen=64).hex()
    return hmac.compare_digest(original_hex, derived_hex)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def _b64url_decode(data: str) -> bytes:
    padding = '=' * ((4 - len(data) % 4) % 4)
    return base64.urlsafe_b64decode(data + padding)


def sign_jwt(user_id: int, role: str, token_type: str = 'access') -> str:
    now = int(time.time())
    ttl = 60 * 60 * 12 if token_type == 'access' else 60 * 60 * 24 * 7
    header = _b64url_encode(json.dumps({'alg': 'HS256', 'typ': 'JWT'}, separators=(',', ':')).encode('utf-8'))
    payload = _b64url_encode(
        json.dumps({'sub': user_id, 'role': role, 'type': token_type, 'iat': now, 'exp': now + ttl}, separators=(',', ':')).encode('utf-8')
    )
    sig = _b64url_encode(
        hmac.new(get_jwt_secret().encode('utf-8'), f'{header}.{payload}'.encode('utf-8'), hashlib.sha256).digest()
    )
    return f'{header}.{payload}.{sig}'


def verify_jwt(token: str) -> dict | None:
    try:
        parts = token.split('.')
        if len(parts) != 3:
            return None
        header, payload, sig = parts
        expected_sig = _b64url_encode(
            hmac.new(get_jwt_secret().encode('utf-8'), f'{header}.{payload}'.encode('utf-8'), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(sig, expected_sig):
            return None
        decoded = json.loads(_b64url_decode(payload).decode('utf-8'))
        if not decoded.get('exp') or int(decoded['exp']) < int(time.time()):
            return None
        return decoded
    except Exception:
        return None


@dataclass
class HarvestUser:
    id: int
    email: str
    full_name: str
    phone: str
    role: str
    is_active: int

    @property
    def is_authenticated(self) -> bool:
        return True


def lookup_active_user(user_id: int) -> HarvestUser | None:
    row = query_one(
        'SELECT id, email, full_name, phone, role, is_active FROM users WHERE id = ?',
        (user_id,),
    )
    if not row or not row.get('is_active'):
        return None
    return HarvestUser(
        id=int(row['id']),
        email=str(row['email']),
        full_name=str(row['full_name']),
        phone=str(row['phone']),
        role=str(row['role']),
        is_active=int(row['is_active']),
    )


class HarvestJWTAuthentication(BaseAuthentication):
    """Custom DRF JWT Authentication supporting Bearer headers and ?token= query downloads."""

    def authenticate(self, request):
        auth_header = request.META.get('HTTP_AUTHORIZATION', '')
        query_token = request.query_params.get('token', '') if hasattr(request, 'query_params') else ''
        raw_token = ''
        if auth_header.startswith('Bearer '):
            raw_token = auth_header[7:].strip()
        elif query_token:
            raw_token = str(query_token).strip()

        if not raw_token:
            return None

        payload = verify_jwt(raw_token)
        if not payload or payload.get('type') != 'access':
            raise AuthenticationFailed('Invalid or expired access token')

        user = lookup_active_user(int(payload['sub']))
        if not user:
            raise AuthenticationFailed('Account inactive or not found')
        return (user, raw_token)

    def authenticate_header(self, request):
        return 'Bearer'


class IsAuthenticatedUser(BasePermission):
    def has_permission(self, request, view) -> bool:
        return bool(request.user and getattr(request.user, 'is_authenticated', False))


class IsAdminRole(BasePermission):
    def has_permission(self, request, view) -> bool:
        return bool(request.user and getattr(request.user, 'is_authenticated', False) and request.user.role == 'admin')


class IsDeliveryRole(BasePermission):
    def has_permission(self, request, view) -> bool:
        return bool(request.user and getattr(request.user, 'is_authenticated', False) and request.user.role == 'delivery')


class IsDeliveryOrAdminRole(BasePermission):
    def has_permission(self, request, view) -> bool:
        return bool(
            request.user
            and getattr(request.user, 'is_authenticated', False)
            and request.user.role in ('delivery', 'admin')
        )
