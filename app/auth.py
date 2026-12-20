import base64
import hashlib
import hmac
import os
import secrets
import time

from fastapi import HTTPException, Request

SESSION_COOKIE_NAME = "corrector_session"
SESSION_TTL_SECONDS = 7 * 24 * 60 * 60  # 7 días


def _get_credentials() -> tuple[str, str]:
    user = os.getenv("APP_USER", "").strip()
    password = os.getenv("APP_PASSWORD", "").strip()
    return user, password


def is_auth_enabled() -> bool:
    user, password = _get_credentials()
    return bool(user and password)


def _get_signing_key() -> bytes:
    secret = os.getenv("APP_SESSION_SECRET", "").strip()
    if secret:
        return secret.encode("utf-8")
    user, password = _get_credentials()
    return hashlib.sha256(f"{user}:{password}:corrector-pau".encode("utf-8")).digest()


def verify_credentials(username: str, password: str) -> bool:
    expected_user, expected_password = _get_credentials()
    if not (expected_user and expected_password):
        return False
    return secrets.compare_digest(username.strip(), expected_user) and secrets.compare_digest(
        password, expected_password
    )


def create_session_token(username: str, ttl_seconds: int = SESSION_TTL_SECONDS) -> str:
    exp = int(time.time()) + ttl_seconds
    payload = f"{username}|{exp}".encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(payload).decode("ascii")
    sig = hmac.new(_get_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload_b64}.{sig}"


def verify_session_token(token: str | None) -> str | None:
    if not token or "." not in token:
        return None
    payload_b64, sig = token.rsplit(".", 1)
    expected_sig = hmac.new(_get_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not secrets.compare_digest(sig, expected_sig):
        return None
    try:
        payload = base64.urlsafe_b64decode(payload_b64.encode("ascii")).decode("utf-8")
        username, exp_str = payload.rsplit("|", 1)
        if int(exp_str) < int(time.time()):
            return None
        return username
    except Exception:
        return None


def get_current_user(request: Request) -> str | None:
    if not is_auth_enabled():
        return "anonymous"
    token = request.cookies.get(SESSION_COOKIE_NAME)
    return verify_session_token(token)


def require_auth(request: Request) -> str:
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Sesión no iniciada o caducada.")
    return user
