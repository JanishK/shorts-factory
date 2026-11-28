"""Dashboard sessions and encryption of stored OAuth tokens.

* Login is required when DASHBOARD_PASSWORD is set (single operator).
* Sessions are HMAC-signed cookies; nothing session-related is stored.
* OAuth tokens are encrypted with a key derived from SECRET_KEY (Fernet,
  AES-128-CBC + HMAC). Without SECRET_KEY, YouTube cannot be connected.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from collections import defaultdict, deque

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings

log = logging.getLogger(__name__)
COOKIE = "sf_session"
SESSION_DAYS = 7
_ephemeral = secrets.token_urlsafe(32)
_failures: dict[str, deque] = defaultdict(deque)
MAX_FAILURES, WINDOW_S = 5, 15 * 60


def auth_enabled() -> bool:
    return bool(get_settings().dashboard_password)


def _signing_key() -> bytes:
    return (get_settings().secret_key or _ephemeral).encode()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign(payload: dict) -> str:
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    mac = _b64(hmac.new(_signing_key(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{mac}"


def verify(token: str | None) -> dict | None:
    if not token or "." not in token:
        return None
    body, mac = token.rsplit(".", 1)
    good = _b64(hmac.new(_signing_key(), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(mac, good):
        return None
    try:
        data = json.loads(_unb64(body))
    except ValueError:
        return None
    return data if data.get("exp", 0) > time.time() else None


def new_session() -> str:
    return sign({"sub": "owner", "exp": int(time.time()) + SESSION_DAYS * 86400})


def check_password(candidate: str, client: str) -> bool:
    """Constant-time compare with a simple per-client lockout after repeated failures."""
    now = time.time()
    q = _failures[client]
    while q and now - q[0] > WINDOW_S:
        q.popleft()
    if len(q) >= MAX_FAILURES:
        raise PermissionError("Too many failed attempts. Try again in 15 minutes.")
    ok = hmac.compare_digest(candidate.encode(), get_settings().dashboard_password.encode())
    if not ok:
        q.append(now)
    else:
        q.clear()
    return ok


def _fernet() -> Fernet:
    key = get_settings().secret_key
    if not key:
        raise RuntimeError("SECRET_KEY is not set")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"shorts-factory-token:" + key.encode()).digest()))


def encrypt(data: dict) -> str:
    return _fernet().encrypt(json.dumps(data).encode()).decode()


def decrypt(token: str) -> dict:
    try:
        return json.loads(_fernet().decrypt(token.encode()))
    except InvalidToken as e:
        raise RuntimeError("Stored token cannot be decrypted (was SECRET_KEY changed?). Reconnect YouTube.") from e
