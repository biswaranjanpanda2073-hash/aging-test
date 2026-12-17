import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, HTTPException, Request

from . import config
from .db_sync import _execute_neon_sql_http, get_pg_connection, release_pg_connection

logger = logging.getLogger(__name__)

VALID_ROLES = ('admin', 'supervisor', 'quality', 'operator')
USERNAME_REGEX = re.compile(r'^[a-zA-Z0-9._-]{3,32}$')
PIN_REGEX = re.compile(r'^\d{4,6}$')

_PBKDF2_ITERATIONS = 120_000


def normalize_username(username: str) -> str:
    return username.strip().lower()


def validate_username(username: str) -> str:
    cleaned = normalize_username(username)
    if not USERNAME_REGEX.fullmatch(cleaned):
        raise HTTPException(422, 'Username must be 3-32 characters (letters, numbers, ., _, -).')
    return cleaned


def validate_pin(pin: str) -> str:
    cleaned = pin.strip()
    if not PIN_REGEX.fullmatch(cleaned):
        raise HTTPException(422, 'PIN must be 4 to 6 digits.')
    return cleaned


def validate_role(role: str) -> str:
    cleaned = role.strip().lower()
    if cleaned not in VALID_ROLES:
        raise HTTPException(422, f"Role must be one of: {', '.join(VALID_ROLES)}.")
    return cleaned


def hash_pin(pin: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac('sha256', pin.encode('utf-8'), salt.encode('utf-8'), _PBKDF2_ITERATIONS)
    return f'pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt}${dk.hex()}'


def verify_pin(pin: str, stored_hash: str) -> bool:
    try:
        algo, iter_str, salt, digest_hex = stored_hash.split('$', 3)
        if algo != 'pbkdf2_sha256':
            return False
        iterations = int(iter_str)
        dk = hashlib.pbkdf2_hmac('sha256', pin.encode('utf-8'), salt.encode('utf-8'), iterations)
        return hmac.compare_digest(dk.hex(), digest_hex)
    except Exception:
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def _b64url_decode(text: str) -> bytes:
    padding = '=' * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode((text + padding).encode('ascii'))


def create_token(user: dict[str, Any], ttl_seconds: int = config.TOKEN_TTL_SECONDS) -> str:
    now = int(time.time())
    payload = {
        'sub': int(user['id']),
        'username': str(user['username']),
        'full_name': str(user['full_name']),
        'role': str(user['role']),
        'iat': now,
        'exp': now + ttl_seconds,
    }
    header_b64 = _b64url_encode(json.dumps({'alg': 'HS256', 'typ': 'JWT'}, separators=(',', ':')).encode('utf-8'))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(',', ':')).encode('utf-8'))
    signing_input = f'{header_b64}.{payload_b64}'.encode('ascii')
    sig = hmac.new(config.AUTH_SECRET.encode('utf-8'), signing_input, hashlib.sha256).digest()
    return f'{header_b64}.{payload_b64}.{_b64url_encode(sig)}'


def verify_token(token: str) -> dict[str, Any]:
    try:
        parts = token.split('.')
        if len(parts) != 3:
            raise ValueError('Malformed token')
        header_b64, payload_b64, sig_b64 = parts
        signing_input = f'{header_b64}.{payload_b64}'.encode('ascii')
        expected_sig = hmac.new(config.AUTH_SECRET.encode('utf-8'), signing_input, hashlib.sha256).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            raise ValueError('Invalid signature')
        payload = json.loads(_b64url_decode(payload_b64).decode('utf-8'))
        if int(payload.get('exp', 0)) < int(time.time()):
            raise ValueError('Token expired')
        if payload.get('role') not in VALID_ROLES:
            raise ValueError('Invalid role')
        return payload
    except Exception as exc:
        raise HTTPException(401, 'Invalid or expired session. Please log in again.') from exc


class UserStore:
    """Manages users in Neon PostgreSQL with an in-memory fallback for tests/offline dev."""

    def __init__(self, use_db: bool | None = None):
        self.use_db = (config.is_db_enabled() and bool(config.DATABASE_URL)) if use_db is None else use_db
        self._bootstrapped = False
        self._mem_next_id = 1
        self._mem_users: dict[int, dict[str, Any]] = {}

    def _public_user(self, row: dict[str, Any]) -> dict[str, Any]:
        return {
            'id': int(row['id']),
            'username': row['username'],
            'full_name': row['full_name'],
            'role': row['role'],
            'is_active': bool(row['is_active']),
            'last_login_at': row['last_login_at'].isoformat() if hasattr(row.get('last_login_at'), 'isoformat') else row.get('last_login_at'),
            'created_at': row['created_at'].isoformat() if hasattr(row.get('created_at'), 'isoformat') else row.get('created_at'),
        }

    def _run_sql(self, query: str, params: list[Any] | None = None, fetch: str = 'none') -> Any:
        params = params or []
        conn = get_pg_connection()
        if conn is not None:
            try:
                cur = conn.cursor()
                cur.execute(query, params)
                result = None
                if fetch == 'one':
                    row = cur.fetchone()
                    if row is not None:
                        cols = [d[0] for d in cur.description]
                        result = dict(zip(cols, row))
                elif fetch == 'all':
                    rows = cur.fetchall()
                    cols = [d[0] for d in cur.description]
                    result = [dict(zip(cols, r)) for r in rows]
                conn.commit()
                cur.close()
                return result
            except Exception as e:
                conn.rollback()
                raise e
            finally:
                release_pg_connection(conn)

        # Neon Serverless HTTP fallback (convert %s placeholders to $1, $2...)
        if config.DATABASE_URL and 'neon.tech' in config.DATABASE_URL:
            idx = 0
            pg_query = query
            while '%s' in pg_query:
                idx += 1
                pg_query = pg_query.replace('%s', f'${idx}', 1)
            res = _execute_neon_sql_http(pg_query, params)
            if res is None:
                raise HTTPException(503, 'Database unavailable.')
            rows = res.get('rows') or []
            if fetch == 'one':
                return rows[0] if rows else None
            if fetch == 'all':
                return rows
            return None

        raise HTTPException(503, 'Database connection is not configured.')

    def ensure_bootstrap(self) -> None:
        if self._bootstrapped:
            return

        admin_username = normalize_username(config.ADMIN_USERNAME or 'admin')
        admin_pin = (config.ADMIN_PIN or '123456').strip()
        if not PIN_REGEX.fullmatch(admin_pin):
            admin_pin = '123456'

        if not self.use_db:
            if not self._mem_users:
                now = datetime.now(timezone.utc).isoformat()
                uid = self._mem_next_id
                self._mem_next_id += 1
                self._mem_users[uid] = {
                    'id': uid,
                    'username': admin_username,
                    'full_name': 'System Admin',
                    'role': 'admin',
                    'pin_hash': hash_pin(admin_pin),
                    'is_active': True,
                    'last_login_at': None,
                    'created_at': now,
                }
            self._bootstrapped = True
            return

        # Ensure table exists and seed initial admin if empty (1 query)
        try:
            existing = self._run_sql('SELECT id FROM public.users LIMIT 1', fetch='one')
            if existing is None:
                self._run_sql(
                    """
                    INSERT INTO public.users (username, full_name, role, pin_hash, is_active)
                    VALUES (%s, %s, %s, %s, TRUE)
                    ON CONFLICT (username) DO NOTHING
                    """,
                    [admin_username, 'System Admin', 'admin', hash_pin(admin_pin)],
                )
            self._bootstrapped = True
        except Exception as e:
            logger.warning('User bootstrap skipped or failed: %s', e)

    def authenticate(self, username: str, pin: str) -> dict[str, Any]:
        self.ensure_bootstrap()
        uname = normalize_username(username)
        cleaned_pin = pin.strip()

        if not self.use_db:
            user = next((u for u in self._mem_users.values() if u['username'] == uname), None)
            if not user or not verify_pin(cleaned_pin, user['pin_hash']):
                raise HTTPException(401, 'Invalid username or PIN.')
            if not user['is_active']:
                raise HTTPException(403, 'Account is disabled. Contact an Admin.')
            user['last_login_at'] = datetime.now(timezone.utc).isoformat()
            return self._public_user(user)

        row = self._run_sql(
            'SELECT id, username, full_name, role, pin_hash, is_active, last_login_at, created_at FROM public.users WHERE username = %s',
            [uname],
            fetch='one',
        )
        if not row or not verify_pin(cleaned_pin, row['pin_hash']):
            raise HTTPException(401, 'Invalid username or PIN.')
        if not row['is_active']:
            raise HTTPException(403, 'Account is disabled. Contact an Admin.')

        now = datetime.now(timezone.utc)
        self._run_sql('UPDATE public.users SET last_login_at = %s WHERE id = %s', [now.isoformat(), row['id']])
        row['last_login_at'] = now.isoformat()
        return self._public_user(row)

    def list_users(self) -> list[dict[str, Any]]:
        self.ensure_bootstrap()
        if not self.use_db:
            return [self._public_user(u) for u in sorted(self._mem_users.values(), key=lambda x: x['id'])]
        rows = self._run_sql(
            'SELECT id, username, full_name, role, is_active, last_login_at, created_at FROM public.users ORDER BY id ASC',
            fetch='all',
        )
        return [self._public_user(r) for r in (rows or [])]

    def create_user(self, username: str, full_name: str, role: str, pin: str) -> dict[str, Any]:
        self.ensure_bootstrap()
        uname = validate_username(username)
        name = full_name.strip()
        if not name or len(name) > 80:
            raise HTTPException(422, 'Full name is required (max 80 characters).')
        valid_role = validate_role(role)
        valid_pin = validate_pin(pin)
        pin_hashed = hash_pin(valid_pin)

        if not self.use_db:
            if any(u['username'] == uname for u in self._mem_users.values()):
                raise HTTPException(409, f'Username "{uname}" already exists.')
            now = datetime.now(timezone.utc).isoformat()
            uid = self._mem_next_id
            self._mem_next_id += 1
            user = {
                'id': uid,
                'username': uname,
                'full_name': name,
                'role': valid_role,
                'pin_hash': pin_hashed,
                'is_active': True,
                'last_login_at': None,
                'created_at': now,
            }
            self._mem_users[uid] = user
            return self._public_user(user)

        existing = self._run_sql('SELECT id FROM public.users WHERE username = %s', [uname], fetch='one')
        if existing:
            raise HTTPException(409, f'Username "{uname}" already exists.')

        row = self._run_sql(
            """
            INSERT INTO public.users (username, full_name, role, pin_hash, is_active)
            VALUES (%s, %s, %s, %s, TRUE)
            RETURNING id, username, full_name, role, is_active, last_login_at, created_at
            """,
            [uname, name, valid_role, pin_hashed],
            fetch='one',
        )
        return self._public_user(row)

    def update_user(
        self,
        user_id: int,
        actor_id: int,
        full_name: str | None = None,
        role: str | None = None,
        is_active: bool | None = None,
        pin: str | None = None,
    ) -> dict[str, Any]:
        self.ensure_bootstrap()
        if user_id == actor_id:
            if is_active is False:
                raise HTTPException(400, 'You cannot deactivate your own account.')
            if role is not None and role.strip().lower() != 'admin':
                raise HTTPException(400, 'You cannot demote your own admin role.')

        if not self.use_db:
            user = self._mem_users.get(user_id)
            if not user:
                raise HTTPException(404, 'User not found.')
            if full_name is not None:
                name = full_name.strip()
                if not name or len(name) > 80:
                    raise HTTPException(422, 'Full name is required (max 80 characters).')
                user['full_name'] = name
            if role is not None:
                user['role'] = validate_role(role)
            if is_active is not None:
                user['is_active'] = bool(is_active)
            if pin is not None and pin.strip() != '':
                user['pin_hash'] = hash_pin(validate_pin(pin))
            return self._public_user(user)

        existing = self._run_sql(
            'SELECT id, username, full_name, role, is_active, last_login_at, created_at FROM public.users WHERE id = %s',
            [user_id],
            fetch='one',
        )
        if not existing:
            raise HTTPException(404, 'User not found.')

        updates: list[str] = []
        params: list[Any] = []
        if full_name is not None:
            name = full_name.strip()
            if not name or len(name) > 80:
                raise HTTPException(422, 'Full name is required (max 80 characters).')
            updates.append('full_name = %s')
            params.append(name)
        if role is not None:
            updates.append('role = %s')
            params.append(validate_role(role))
        if is_active is not None:
            updates.append('is_active = %s')
            params.append(bool(is_active))
        if pin is not None and pin.strip() != '':
            updates.append('pin_hash = %s')
            params.append(hash_pin(validate_pin(pin)))

        if not updates:
            return self._public_user(existing)

        params.append(user_id)
        row = self._run_sql(
            f"""
            UPDATE public.users
            SET {', '.join(updates)}
            WHERE id = %s
            RETURNING id, username, full_name, role, is_active, last_login_at, created_at
            """,
            params,
            fetch='one',
        )
        return self._public_user(row)

    def change_own_pin(self, user_id: int, current_pin: str, new_pin: str) -> None:
        self.ensure_bootstrap()
        valid_new_pin = validate_pin(new_pin)
        if not self.use_db:
            user = self._mem_users.get(user_id)
            if not user or not verify_pin(current_pin.strip(), user['pin_hash']):
                raise HTTPException(401, 'Current PIN is incorrect.')
            user['pin_hash'] = hash_pin(valid_new_pin)
            return

        row = self._run_sql('SELECT id, pin_hash FROM public.users WHERE id = %s', [user_id], fetch='one')
        if not row or not verify_pin(current_pin.strip(), row['pin_hash']):
            raise HTTPException(401, 'Current PIN is incorrect.')
        self._run_sql('UPDATE public.users SET pin_hash = %s WHERE id = %s', [hash_pin(valid_new_pin), user_id])


def extract_bearer_token(request: Request) -> str:
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        raise HTTPException(401, 'Authentication required. Please log in.')
    return auth_header[7:].strip()


def require_roles(*allowed_roles: str):
    """FastAPI dependency factory enforcing RBAC when app.state.require_auth is enabled."""
    def dependency(request: Request) -> dict[str, Any]:
        if not getattr(request.app.state, 'require_auth', True):
            return {'sub': 0, 'username': 'system', 'full_name': 'System', 'role': 'admin'}
        token = extract_bearer_token(request)
        payload = verify_token(token)
        if allowed_roles and payload.get('role') not in allowed_roles:
            raise HTTPException(403, f"Access denied. Requires role: {', '.join(allowed_roles)}.")
        return payload

    return Depends(dependency)
