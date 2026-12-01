"""Shared by the ops scripts: talk to the dashboard API when DASHBOARD_PASSWORD is set.

Signs a session cookie with SECRET_KEY from .env, the same way backend/app/security.py does,
so no password is typed or stored. Standard library only.
"""
import base64, hashlib, hmac, json, time
from pathlib import Path

ENV = Path(__file__).resolve().parent.parent / ".env"


def env_value(key, default=""):
    try:
        for ln in ENV.read_text(encoding="utf-8").splitlines():
            if ln.split("=", 1)[0].strip() == key:
                return ln.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return default


def _b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def cookie_header():
    """{'Cookie': 'sf_session=...'} when login is on, else {}."""
    secret = env_value("SECRET_KEY")
    if not env_value("DASHBOARD_PASSWORD") or not secret:
        return {}
    body = _b64(json.dumps({"sub": "owner", "exp": int(time.time()) + 86400}, separators=(",", ":")).encode())
    mac = _b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())
    return {"Cookie": f"sf_session={body}.{mac}"}
