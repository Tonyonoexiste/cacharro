"""Configuración persistente de Cacharro (data/config.json)."""
import json
import secrets
import threading
from pathlib import Path

DATA = Path(__file__).parent / "data"
DATA.mkdir(exist_ok=True)
(DATA / "tokens").mkdir(exist_ok=True)
CONFIG_FILE = DATA / "config.json"

DEFAULTS = {
    "settings": {
        "gemini_api_key": "",     # o variable de entorno GEMINI_API_KEY
        "gemini_model": "gemini-flash-latest",  # alias que apunta siempre al Flash más nuevo
        "effort": "low",          # low = respuestas rápidas, ideal para voz
        "wake_words": ["hey cacharro", "oye cacharro", "cacharro"],
        "voice_enabled": False,
        "speak_replies": True,
        "user_name": "",
        "remote_access": False,   # True = escucha en la red (móvil, otros PCs) con clave
        "app_token": "",          # clave para la app del móvil (se genera sola)
    },
    # id -> {"enabled": bool, "config": {...}}
    "integrations": {
        "sistema": {"enabled": True, "config": {}},
        "gmail": {"enabled": True, "config": {"allow_send": False}},
        "calendar": {"enabled": False, "config": {}},
        "web": {"enabled": True, "config": {}},
    },
    # Apps extra añadidas por el usuario
    "webhooks": [],      # {"name", "description", "url", "method", "headers"}
    "mcp_servers": [],   # {"name", "url", "token"}
}

_lock = threading.Lock()


def load() -> dict:
    with _lock:
        if CONFIG_FILE.exists():
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        else:
            cfg = {}
        # Rellenar claves nuevas sin pisar las del usuario
        for k, v in DEFAULTS.items():
            if k not in cfg:
                cfg[k] = json.loads(json.dumps(v))
            elif isinstance(v, dict):
                for k2, v2 in v.items():
                    cfg[k].setdefault(k2, json.loads(json.dumps(v2)))
        if not cfg["settings"].get("app_token"):
            abc = "abcdefghjkmnpqrstuvwxyz23456789"   # sin letras que se confunden (l/1, o/0)
            cfg["settings"]["app_token"] = "".join(secrets.choice(abc) for _ in range(12))
            CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        return cfg


def save(cfg: dict) -> None:
    with _lock:
        CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
