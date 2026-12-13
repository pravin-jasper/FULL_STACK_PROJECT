"""SQLite connection and safe path helpers for HarvestBasket Django REST API."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3
try:
    from django.conf import settings as _django_settings
except ImportError:
    _django_settings = None

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def get_db_path() -> Path:
    if _django_settings is not None:
        return Path(_django_settings.DATABASES['default']['NAME']).resolve()
    return (PROJECT_ROOT / 'foodshop.db').resolve()


def get_media_root() -> Path:
    if _django_settings is not None and hasattr(_django_settings, 'MEDIA_ROOT'):
        return Path(_django_settings.MEDIA_ROOT).resolve()
    return (PROJECT_ROOT / 'media').resolve()


def get_backups_root() -> Path:
    if _django_settings is not None and hasattr(_django_settings, 'BACKUPS_ROOT'):
        return Path(_django_settings.BACKUPS_ROOT).resolve()
    return (PROJECT_ROOT / 'backups').resolve()


def _dict_factory(cursor: sqlite3.Cursor, row: tuple) -> dict:
    return {col[0]: row[idx] for idx, col in enumerate(cursor.description)}


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(get_db_path()), check_same_thread=False)
    conn.row_factory = _dict_factory
    conn.execute('PRAGMA journal_mode = WAL;')
    conn.execute('PRAGMA foreign_keys = ON;')
    return conn


def query_all(sql: str, params: tuple | list = ()) -> list[dict]:
    conn = get_connection()
    try:
        cur = conn.execute(sql, tuple(params))
        return cur.fetchall()
    finally:
        conn.close()


def query_one(sql: str, params: tuple | list = ()) -> dict | None:
    conn = get_connection()
    try:
        cur = conn.execute(sql, tuple(params))
        return cur.fetchone()
    finally:
        conn.close()


def execute_write(sql: str, params: tuple | list = ()) -> int:
    conn = get_connection()
    try:
        cur = conn.execute(sql, tuple(params))
        conn.commit()
        return int(cur.lastrowid or 0)
    finally:
        conn.close()


@contextmanager
def db_transaction():
    """Atomic IMMEDIATE transaction on foodshop.db."""
    conn = get_connection()
    try:
        conn.execute('BEGIN IMMEDIATE')
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def resolve_safe_path(base_dir: Path, filename: str) -> Path:
    base_resolved = base_dir.resolve()
    target = (base_resolved / filename).resolve()
    if base_resolved not in target.parents and target != base_resolved:
        raise ValueError('Unsafe file path rejected.')
    return target
