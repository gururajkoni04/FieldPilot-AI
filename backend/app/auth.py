"""Authentication. AUTH_MODE=firebase verifies Firebase ID tokens (roles come from the `users`
collection, never from client claims). AUTH_MODE=dev issues HMAC-signed tokens for the synthetic
demo users and is for local development only."""
import base64
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass

from .config import get_settings


@dataclass(frozen=True)
class Actor:
    uid: str
    role: str  # worker | supervisor | agent
    name: str = ""


def hash_password(pw: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 120_000)
    return base64.b64encode(salt).decode() + "$" + base64.b64encode(h).decode()


def check_password(pw: str, stored: str) -> bool:
    try:
        s, _ = stored.split("$")
        return hmac.compare_digest(hash_password(pw, base64.b64decode(s)), stored)
    except Exception:
        return False


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def make_token(uid: str, ttl: int = 8 * 3600) -> str:
    body = _b64(json.dumps({"uid": uid, "exp": int(time.time()) + ttl}).encode())
    sig = _b64(hmac.new(get_settings().dev_token_secret.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def _verify_dev(token: str) -> str | None:
    try:
        body, sig = token.split(".")
        good = _b64(hmac.new(get_settings().dev_token_secret.encode(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, good):
            return None
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return data["uid"] if data["exp"] > time.time() else None
    except Exception:
        return None


def _verify_firebase(token: str) -> str | None:
    import firebase_admin
    from firebase_admin import auth as fb_auth
    if not firebase_admin._apps:
        firebase_admin.initialize_app(options={"projectId": get_settings().firebase_project_id or None})
    try:
        return fb_auth.verify_id_token(token)["uid"]
    except Exception:
        return None


def authenticate(store, token: str | None) -> Actor | None:
    """Resolve a bearer token to an Actor. Role is always read from the server-side users collection."""
    if not token:
        return None
    uid = _verify_firebase(token) if get_settings().auth_mode == "firebase" else _verify_dev(token)
    if not uid:
        return None
    u = store.get("users", uid)
    if not u or u.get("role") not in ("worker", "supervisor"):
        return None
    return Actor(uid=uid, role=u["role"], name=u.get("name", uid))
