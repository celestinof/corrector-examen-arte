import base64
import hashlib
import json
import os
import secrets
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
SETTINGS_FILE = DATA_DIR / "settings.enc.json"
MASTER_KEY_FILE = DATA_DIR / ".master.key"


def _get_fernet() -> Fernet:
    """Obtiene o deriva la clave Fernet (AES-128-CBC + HMAC-SHA256) para cifrar las API keys."""
    secret = (
        os.getenv("ENCRYPTION_KEY", "").strip()
        or os.getenv("APP_SESSION_SECRET", "").strip()
    )
    if secret:
        digest = hashlib.sha256(secret.encode("utf-8")).digest()
        return Fernet(base64.urlsafe_b64encode(digest))

    user = os.getenv("APP_USER", "").strip()
    password = os.getenv("APP_PASSWORD", "").strip()
    if user and password:
        digest = hashlib.sha256(f"{user}:{password}:fernet-key".encode("utf-8")).digest()
        return Fernet(base64.urlsafe_b64encode(digest))

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if MASTER_KEY_FILE.exists():
        raw_key = MASTER_KEY_FILE.read_bytes().strip()
        return Fernet(raw_key)

    new_key = Fernet.generate_key()
    MASTER_KEY_FILE.write_bytes(new_key)
    try:
        os.chmod(MASTER_KEY_FILE, 0o600)
    except OSError:
        pass
    return Fernet(new_key)


def _encrypt(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def _decrypt(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, Exception):
        return ""


def _mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:4]}...{key[-4:]}"


def _read_raw_store() -> dict[str, Any]:
    if not SETTINGS_FILE.exists():
        return {}
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_raw_store(data: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(SETTINGS_FILE, 0o600)
    except OSError:
        pass


def get_effective_settings() -> dict[str, Any]:
    """Devuelve las claves descifradas y modelos efectivos (prioridad: panel cifrado > env)."""
    store = _read_raw_store()
    enc_keys = store.get("encrypted_keys", {})
    models = store.get("models", {})

    panel_gemini = _decrypt(enc_keys.get("gemini", ""))
    panel_groq = _decrypt(enc_keys.get("groq", ""))
    panel_openrouter = _decrypt(enc_keys.get("openrouter", ""))

    env_gemini = os.getenv("GEMINI_API_KEY", "").strip()
    env_groq = os.getenv("GROQ_API_KEY", "").strip()
    env_openrouter = os.getenv("OPENROUTER_API_KEY", "").strip()

    return {
        "gemini_api_key": panel_gemini or env_gemini,
        "groq_api_key": panel_groq or env_groq,
        "openrouter_api_key": panel_openrouter or env_openrouter,
        "gemini_model": models.get("gemini_model") or os.getenv("GEMINI_MODEL", "gemini-3.5-flash").strip(),
        "gemini_fallback_model": models.get("gemini_fallback_model") or os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite").strip(),
        "groq_vision_model": models.get("groq_vision_model") or os.getenv("GROQ_VISION_MODEL", "meta-llama/llama-4-maverick-17b-128e-instruct").strip(),
        "groq_model": models.get("groq_model") or os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip(),
        "openrouter_model": models.get("openrouter_model") or os.getenv("OPENROUTER_MODEL", "google/gemini-3.5-flash").strip(),
        "sources": {
            "gemini": "panel" if panel_gemini else ("env" if env_gemini else "none"),
            "groq": "panel" if panel_groq else ("env" if env_groq else "none"),
            "openrouter": "panel" if panel_openrouter else ("env" if env_openrouter else "none"),
        },
    }


def get_public_settings_summary() -> dict[str, Any]:
    """Devuelve el estado de las claves enmascaradas (nunca en claro) y los modelos configurados."""
    eff = get_effective_settings()
    return {
        "keys": {
            "gemini": {
                "configured": bool(eff["gemini_api_key"]),
                "masked": _mask_key(eff["gemini_api_key"]),
                "source": eff["sources"]["gemini"],
            },
            "groq": {
                "configured": bool(eff["groq_api_key"]),
                "masked": _mask_key(eff["groq_api_key"]),
                "source": eff["sources"]["groq"],
            },
            "openrouter": {
                "configured": bool(eff["openrouter_api_key"]),
                "masked": _mask_key(eff["openrouter_api_key"]),
                "source": eff["sources"]["openrouter"],
            },
        },
        "models": {
            "gemini_model": eff["gemini_model"],
            "gemini_fallback_model": eff["gemini_fallback_model"],
            "groq_vision_model": eff["groq_vision_model"],
            "groq_model": eff["groq_model"],
            "openrouter_model": eff["openrouter_model"],
        },
    }


def save_encrypted_settings(
    *,
    gemini_api_key: str | None = None,
    groq_api_key: str | None = None,
    openrouter_api_key: str | None = None,
    clear_gemini: bool = False,
    clear_groq: bool = False,
    clear_openrouter: bool = False,
    models: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Cifra las claves API nuevas con Fernet y guarda la configuración en disco."""
    store = _read_raw_store()
    enc_keys: dict[str, str] = dict(store.get("encrypted_keys", {}))
    stored_models: dict[str, str] = dict(store.get("models", {}))

    if clear_gemini:
        enc_keys.pop("gemini", None)
    elif gemini_api_key and gemini_api_key.strip():
        enc_keys["gemini"] = _encrypt(gemini_api_key.strip())

    if clear_groq:
        enc_keys.pop("groq", None)
    elif groq_api_key and groq_api_key.strip():
        enc_keys["groq"] = _encrypt(groq_api_key.strip())

    if clear_openrouter:
        enc_keys.pop("openrouter", None)
    elif openrouter_api_key and openrouter_api_key.strip():
        enc_keys["openrouter"] = _encrypt(openrouter_api_key.strip())

    if models:
        for k, v in models.items():
            cleaned = (v or "").strip()
            if cleaned:
                stored_models[k] = cleaned

    _write_raw_store({"encrypted_keys": enc_keys, "models": stored_models})
    return get_public_settings_summary()
