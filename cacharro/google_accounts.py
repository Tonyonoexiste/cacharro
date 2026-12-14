"""Cuentas de Google (varias). Cada cuenta guarda su token en data/tokens/<email>.json.

Requisito: data/credentials.json = cliente OAuth de tipo "Aplicación de escritorio"
creado en Google Cloud Console (ver README).
"""
import json
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from store import DATA

CLIENT_FILE = DATA / "credentials.json"
TOKENS = DATA / "tokens"
SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",   # leer, etiquetar, borradores y enviar
    "https://www.googleapis.com/auth/calendar",
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
]


def _token_path(email: str) -> Path:
    return TOKENS / f"{email}.json"


def has_client() -> bool:
    return CLIENT_FILE.exists()


def list_accounts() -> list[str]:
    return sorted(p.stem for p in TOKENS.glob("*.json"))


def add_account() -> str:
    """Abre el navegador para que el usuario autorice una cuenta. Devuelve el email."""
    if not has_client():
        raise RuntimeError("Falta data/credentials.json (cliente OAuth de Google). Mira el README.")
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent select_account",
                                  success_message="Cuenta conectada a Cacharro. Ya puedes cerrar esta pestaña.")
    email = build("gmail", "v1", credentials=creds).users().getProfile(userId="me").execute()["emailAddress"]
    _token_path(email).write_text(creds.to_json(), encoding="utf-8")
    return email


def remove_account(email: str) -> None:
    p = _token_path(email)
    if p.exists():
        p.unlink()


def creds_for(email: str) -> Credentials:
    p = _token_path(email)
    if not p.exists():
        raise ValueError(f"No hay ninguna cuenta conectada llamada {email}. Cuentas: {list_accounts()}")
    creds = Credentials.from_authorized_user_info(json.loads(p.read_text(encoding="utf-8")), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        p.write_text(creds.to_json(), encoding="utf-8")
    return creds


def service(api: str, version: str, email: str):
    return build(api, version, credentials=creds_for(email), cache_discovery=False)


def resolve(account: str | None) -> list[str]:
    """'todas'/vacío -> todas las cuentas; si no, la que coincida (email completo o parte)."""
    accounts = list_accounts()
    if not accounts:
        raise ValueError("No hay cuentas de Google conectadas. Añádelas desde el panel de Cacharro.")
    if not account or account.lower() in ("todas", "all", "*"):
        return accounts
    matches = [a for a in accounts if account.lower() in a.lower()]
    if not matches:
        raise ValueError(f"No encuentro la cuenta '{account}'. Cuentas conectadas: {accounts}")
    return matches
