"""Cacharro: several mail accounts, Gmail and Outlook.

Accounts live in <config>/cuentas-correo.json (on this PC only, never in the repo):
  [{"correo": "a@gmail.com", "tipo": "gmail", "clave": "<app password>"},
   {"correo": "b@outlook.com", "tipo": "outlook", "refresh": "<OAuth refresh token>"}]

Gmail signs in with an app password (myaccount.google.com/apppasswords).
Outlook/Hotmail no longer accepts passwords for IMAP/SMTP (Microsoft turned off
basic auth in 2024), so it signs in with Microsoft's device code: Cacharro shows a
code, the user opens microsoft.com/link and approves it themself; only the refresh
token is kept. That needs an app registration's client id (OUTLOOK_CLIENT_ID).

The old single GMAIL_ADDRESS / GMAIL_APP_PASSWORD in cloud-keys.env is still read
as the first account.
"""

from __future__ import annotations

import base64
import email
import imaplib
import json
import logging
import os
import re
import smtplib
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from email.header import decode_header, make_header
from email.message import EmailMessage
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SERVIDORES = {
    "gmail": {"imap": ("imap.gmail.com", 993), "smtp": ("smtp.gmail.com", 465)},
    "outlook": {"imap": ("outlook.office365.com", 993), "smtp": ("smtp-mail.outlook.com", 587)},
}
_MS = "https://login.microsoftonline.com/consumers/oauth2/v2.0"
_MS_SCOPE = (
    "https://outlook.office.com/IMAP.AccessAsUser.All "
    "https://outlook.office.com/SMTP.Send offline_access"
)
_TOKENS: dict[str, tuple[str, float]] = {}  # correo -> (access token, expires at)
_PENDIENTE: dict[str, Any] = {}  # the Outlook sign-in in progress


def _file() -> Path:
    from ultron.core.paths import get_config_dir

    return get_config_dir() / "cuentas-correo.json"


def _load() -> list[dict[str, str]]:
    try:
        cuentas = json.loads(_file().read_text(encoding="utf-8"))
        cuentas = [c for c in cuentas if isinstance(c, dict) and c.get("correo")]
    except (OSError, ValueError):
        cuentas = []
    # the old single Gmail from cloud-keys.env
    addr = os.environ.get("GMAIL_ADDRESS", "").strip()
    pw = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    if addr and pw and not any(c["correo"].lower() == addr.lower() for c in cuentas):
        cuentas.insert(0, {"correo": addr, "tipo": "gmail", "clave": pw})
    return cuentas


def _save(cuentas: list[dict[str, str]]) -> None:
    p = _file()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cuentas, indent=1), encoding="utf-8")


def tipo_de(correo: str) -> str:
    dom = correo.rsplit("@", 1)[-1].lower()
    if dom in {"gmail.com", "googlemail.com"}:
        return "gmail"
    if dom.split(".")[0] in {"outlook", "hotmail", "live", "msn"}:
        return "outlook"
    return "gmail"  # Google Workspace addresses use Gmail's servers


# -- accounts ------------------------------------------------------------------------


def listar() -> list[dict[str, str]]:
    """Accounts without secrets."""
    return [{"correo": c["correo"], "tipo": c.get("tipo", "gmail")} for c in _load()]


def direcciones() -> list[str]:
    return [c["correo"] for c in _load()]


def principal() -> str:
    d = direcciones()
    if not d:
        raise RuntimeError("No hay ningún correo añadido. Añádelo en Cacharro › Ajustes › Correos.")
    return d[0]


def _find(correo: str | None) -> dict[str, str]:
    cuentas = _load()
    if not cuentas:
        raise RuntimeError("No hay ningún correo añadido. Añádelo en Cacharro › Ajustes › Correos.")
    if not correo:
        return cuentas[0]
    for c in cuentas:
        if c["correo"].lower() == correo.strip().lower():
            return c
    raise RuntimeError(f"No tengo la cuenta {correo}.")


def _upsert(cuenta: dict[str, str]) -> None:
    with _LOCK:
        cuentas = [c for c in _load() if c["correo"].lower() != cuenta["correo"].lower()]
        cuentas.append(cuenta)
        _save(cuentas)


def anadir_gmail(correo: str, clave: str, probar: bool = True) -> None:
    correo, clave = correo.strip(), clave.replace(" ", "").strip()
    if not _EMAIL.match(correo):
        raise ValueError("Ese correo no es válido")
    if len(clave) < 8:
        raise ValueError("Falta la contraseña de aplicación (16 letras)")
    cuenta = {"correo": correo, "tipo": "gmail", "clave": clave}
    if probar:
        try:
            with _imap(cuenta):
                pass
        except imaplib.IMAP4.error:
            raise ValueError(
                "Google no acepta esa contraseña. Tiene que ser una contraseña de aplicación "
                "(myaccount.google.com/apppasswords), no la normal."
            ) from None
        except OSError as exc:
            raise ValueError(f"No conecto con Gmail: {exc}") from None
    _upsert(cuenta)


def quitar(correo: str) -> None:
    with _LOCK:
        cuentas = _load()
        resto = [c for c in cuentas if c["correo"].lower() != correo.strip().lower()]
        if len(resto) == len(cuentas):
            raise ValueError("No tengo esa cuenta")
        _save(resto)
        if os.environ.get("GMAIL_ADDRESS", "").strip().lower() == correo.strip().lower():
            from ultron.server.cacharro_api import _write_keys

            _write_keys({"GMAIL_ADDRESS": "", "GMAIL_APP_PASSWORD": ""})
    _TOKENS.pop(correo.lower(), None)


# -- Outlook sign-in (device code) ------------------------------------------------------------


def _client_id() -> str:
    cid = os.environ.get("OUTLOOK_CLIENT_ID", "").strip()
    if not cid:
        raise RuntimeError(
            "Para Outlook falta el ID de aplicación de Microsoft (OUTLOOK_CLIENT_ID). "
            "Mira CACHARRO.md › Outlook."
        )
    return cid


def _post(url: str, data: dict[str, str]) -> dict[str, Any]:
    req = urllib.request.Request(url, urllib.parse.urlencode(data).encode(), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read())
        except ValueError:
            return {"error": f"http {exc.code}"}


def outlook_empezar() -> dict[str, Any]:
    """Start a Microsoft sign-in; returns the code and the page where the user types it."""
    d = _post(f"{_MS}/devicecode", {"client_id": _client_id(), "scope": _MS_SCOPE})
    if "device_code" not in d:
        raise RuntimeError(f"Microsoft no dio un código: {d.get('error_description') or d.get('error')}")
    _PENDIENTE.clear()
    _PENDIENTE.update(
        estado="esperando",
        codigo=d["user_code"],
        web=d.get("verification_uri", "https://microsoft.com/link"),
        hasta=time.time() + int(d.get("expires_in", 900)),
        mensaje="",
    )
    threading.Thread(
        target=_outlook_esperar, args=(d["device_code"], int(d.get("interval", 5))), daemon=True
    ).start()
    return outlook_estado()


def _outlook_esperar(device_code: str, intervalo: int) -> None:
    while time.time() < _PENDIENTE.get("hasta", 0) and _PENDIENTE.get("estado") == "esperando":
        time.sleep(intervalo)
        d = _post(
            f"{_MS}/token",
            {
                "client_id": os.environ.get("OUTLOOK_CLIENT_ID", "").strip(),
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "device_code": device_code,
            },
        )
        err = d.get("error")
        if err == "authorization_pending":
            continue
        if err == "slow_down":
            intervalo += 5
            continue
        if err or "refresh_token" not in d:
            _PENDIENTE.update(estado="error", mensaje=d.get("error_description") or str(err))
            return
        correo = _correo_del_token(d.get("id_token", "")) or _correo_del_token(d["access_token"])
        if not correo:
            _PENDIENTE.update(estado="error", mensaje="Microsoft no dijo qué correo es")
            return
        _upsert({"correo": correo, "tipo": "outlook", "refresh": d["refresh_token"]})
        _TOKENS[correo.lower()] = (d["access_token"], time.time() + int(d.get("expires_in", 3600)) - 60)
        _PENDIENTE.update(estado="hecho", correo=correo)
        logger.info("Outlook account added")
        return
    if _PENDIENTE.get("estado") == "esperando":
        _PENDIENTE.update(estado="error", mensaje="El código ha caducado")


def _correo_del_token(jwt: str) -> str:
    try:
        part = jwt.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except (IndexError, ValueError):
        return ""
    for k in ("email", "preferred_username", "upn", "unique_name"):
        v = str(claims.get(k, ""))
        if _EMAIL.match(v):
            return v
    return ""


def outlook_estado() -> dict[str, Any]:
    return {k: v for k, v in _PENDIENTE.items() if k != "hasta"}


def _token(cuenta: dict[str, str]) -> str:
    key = cuenta["correo"].lower()
    tok, hasta = _TOKENS.get(key, ("", 0.0))
    if tok and time.time() < hasta:
        return tok
    d = _post(
        f"{_MS}/token",
        {
            "client_id": _client_id(),
            "grant_type": "refresh_token",
            "refresh_token": cuenta.get("refresh", ""),
            "scope": _MS_SCOPE,
        },
    )
    if "access_token" not in d:
        raise RuntimeError(
            f"Outlook ({cuenta['correo']}) pide volver a iniciar sesión: "
            f"{d.get('error_description') or d.get('error')}"
        )
    if d.get("refresh_token") and d["refresh_token"] != cuenta.get("refresh"):
        _upsert({**cuenta, "refresh": d["refresh_token"]})
    _TOKENS[key] = (d["access_token"], time.time() + int(d.get("expires_in", 3600)) - 60)
    return d["access_token"]


def _xoauth(correo: str, tok: str) -> bytes:
    return f"user={correo}\x01auth=Bearer {tok}\x01\x01".encode()


# -- reading and sending -----------------------------------------------------------------------


class _imap:
    def __init__(self, cuenta: dict[str, str]):
        self.c = cuenta

    def __enter__(self) -> imaplib.IMAP4_SSL:
        tipo = self.c.get("tipo", "gmail")
        host, port = SERVIDORES[tipo]["imap"]
        self.imap = imaplib.IMAP4_SSL(host, port, timeout=20)
        if tipo == "outlook":
            tok = _token(self.c)
            self.imap.authenticate("XOAUTH2", lambda _: _xoauth(self.c["correo"], tok))
        else:
            self.imap.login(self.c["correo"], self.c.get("clave", ""))
        return self.imap

    def __exit__(self, *exc: Any) -> None:
        try:
            self.imap.logout()
        except Exception:
            pass


def _text(header: str | None) -> str:
    return str(make_header(decode_header(header or ""))).strip()


def _preview(msg: email.message.Message, limit: int = 300) -> str:
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_type() == "text/plain" and not part.get_filename():
            raw = part.get_payload(decode=True) or b""
            body = raw.decode(part.get_content_charset() or "utf-8", "replace")
            return re.sub(r"\s+", " ", body).strip()[:limit]
    return ""


def _no_leidos(cuenta: dict[str, str], limit: int) -> dict[str, Any]:
    with _imap(cuenta) as imap:
        imap.select("INBOX", readonly=True)
        _, data = imap.search(None, "UNSEEN")
        ids = data[0].split()
        out = []
        for mid in reversed(ids[-limit:]):
            _, parts = imap.fetch(mid, "(BODY.PEEK[])")
            msg = email.message_from_bytes(parts[0][1])
            out.append(
                {
                    "from": _text(msg.get("From")),
                    "subject": _text(msg.get("Subject")) or "(sin asunto)",
                    "date": msg.get("Date", ""),
                    "preview": _preview(msg),
                }
            )
    return {"cuenta": cuenta["correo"], "unread_total": len(ids), "messages": out}


def revisar(limit: int = 5, cuenta: str | None = None) -> dict[str, Any]:
    """Unread inbox messages of one account, or of all of them. Read-only: nothing is marked read."""
    limit = max(1, min(int(limit or 5), 10))
    cuentas = [_find(cuenta)] if cuenta and cuenta.strip().lower() not in {"all", "todas", "todos"} else _load()
    if not cuentas:
        raise RuntimeError("No hay ningún correo añadido. Añádelo en Cacharro › Ajustes › Correos.")
    out = []
    for c in cuentas:
        try:
            out.append(_no_leidos(c, limit))
        except Exception as exc:
            logger.warning("Reading %s failed: %s", c.get("tipo"), exc)
            out.append({"cuenta": c["correo"], "error": str(exc)})
    return {"cuentas": out}


def enviar(to: str, subject: str, body: str, desde: str | None = None) -> str:
    """Send from one account (the first one by default). Returns the address used."""
    c = _find(desde)
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = c["correo"], to, subject
    msg.set_content(body)
    tipo = c.get("tipo", "gmail")
    host, port = SERVIDORES[tipo]["smtp"]
    if tipo == "outlook":
        with smtplib.SMTP(host, port, timeout=30) as smtp:
            smtp.starttls()
            smtp.ehlo()
            auth = base64.b64encode(_xoauth(c["correo"], _token(c))).decode()
            code, resp = smtp.docmd("AUTH", "XOAUTH2 " + auth)
            if code != 235:
                raise RuntimeError(f"Outlook no deja enviar: {resp.decode(errors='replace')}")
            smtp.send_message(msg)
    else:
        with smtplib.SMTP_SSL(host, port, timeout=30) as smtp:
            smtp.login(c["correo"], c.get("clave", ""))
            smtp.send_message(msg)
    return c["correo"]
