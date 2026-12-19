"""Cacharro: several mail accounts, Gmail and Outlook.

Accounts live in <config>/cuentas-correo.json (on this PC only, never in the repo):
  [{"correo": "a@gmail.com", "tipo": "gmail", "refresh": "<Google refresh token>"},
   {"correo": "c@gmail.com", "tipo": "gmail", "clave": "<app password>"},
   {"correo": "b@outlook.com", "tipo": "outlook", "refresh": "<Microsoft refresh token>"}]

Gmail and Outlook sign in in the browser (inicio_sesion.py): Gmail then uses IMAP/SMTP
with OAuth (XOAUTH2), Outlook/Hotmail uses Microsoft Graph. A Gmail app password
(myaccount.google.com/apppasswords) still works as the other way in.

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
_MS_SCOPE = "https://graph.microsoft.com/Mail.Read https://graph.microsoft.com/Mail.Send offline_access"
_GRAPH = "https://graph.microsoft.com/v1.0/me"
_TOKENS: dict[str, tuple[str, float]] = {}  # correo -> (access token, expires at)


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
        raise RuntimeError("No hay ningún correo añadido. Añádelo en Cacharro › Ajustes › Cuentas.")
    return d[0]


def _find(correo: str | None) -> dict[str, str]:
    cuentas = _load()
    if not cuentas:
        raise RuntimeError("No hay ningún correo añadido. Añádelo en Cacharro › Ajustes › Cuentas.")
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


# -- sign-in (in the browser: inicio_sesion.py) ----------------------------------------------


def outlook_empezar() -> dict[str, Any]:
    from ultron.server import inicio_sesion

    return inicio_sesion.microsoft()


def google_empezar() -> dict[str, Any]:
    from ultron.server import inicio_sesion

    return inicio_sesion.google()


def outlook_estado() -> dict[str, Any]:
    from ultron.server import inicio_sesion

    return inicio_sesion.estado()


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


def _token(cuenta: dict[str, str]) -> str:
    from ultron.server import inicio_sesion

    key = cuenta["correo"].lower()
    tok, hasta = _TOKENS.get(key, ("", 0.0))
    if tok and time.time() < hasta:
        return tok
    tipo = cuenta.get("tipo", "gmail")
    d = inicio_sesion.refrescar(tipo, cuenta.get("refresh", ""), None if tipo == "gmail" else _MS_SCOPE)
    if "access_token" not in d:
        raise RuntimeError(
            f"{cuenta['correo']} pide volver a iniciar sesión (Ajustes › Cuentas): "
            f"{d.get('error_description') or d.get('error')}"
        )
    if d.get("refresh_token") and d["refresh_token"] != cuenta.get("refresh"):
        _upsert({**cuenta, "refresh": d["refresh_token"]})
    _TOKENS[key] = (d["access_token"], time.time() + int(d.get("expires_in", 3600)) - 60)
    return d["access_token"]


def _graph(cuenta: dict[str, str], method: str, path: str, **kw: Any) -> Any:
    import httpx

    r = httpx.request(
        method, _GRAPH + path, headers={"Authorization": f"Bearer {_token(cuenta)}"}, timeout=20, **kw
    )
    if r.status_code >= 400:
        raise RuntimeError(f"Outlook respondió {r.status_code}: {r.text[:200]}")
    return r.json() if r.content else {}


def _xoauth(correo: str, tok: str) -> bytes:
    return f"user={correo}\x01auth=Bearer {tok}\x01\x01".encode()


# -- reading and sending -----------------------------------------------------------------------


class _imap:
    def __init__(self, cuenta: dict[str, str]):
        self.c = cuenta

    def __enter__(self) -> imaplib.IMAP4_SSL:
        host, port = SERVIDORES["gmail"]["imap"]
        self.imap = imaplib.IMAP4_SSL(host, port, timeout=20)
        if self.c.get("refresh"):  # signed in with Google in the browser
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


def _no_leidos_outlook(cuenta: dict[str, str], limit: int) -> dict[str, Any]:
    total = _graph(cuenta, "GET", "/mailFolders/inbox", params={"$select": "unreadItemCount"})
    d = _graph(
        cuenta,
        "GET",
        "/mailFolders/inbox/messages",
        params={
            "$filter": "isRead eq false",
            "$top": str(limit),
            "$orderby": "receivedDateTime desc",
            "$select": "from,subject,receivedDateTime,bodyPreview",
        },
    )
    out = []
    for m in d.get("value", []):
        f = (m.get("from") or {}).get("emailAddress") or {}
        out.append(
            {
                "from": f"{f.get('name', '')} <{f.get('address', '')}>".strip(),
                "subject": m.get("subject") or "(sin asunto)",
                "date": m.get("receivedDateTime", ""),
                "preview": re.sub(r"\s+", " ", m.get("bodyPreview") or "").strip()[:300],
            }
        )
    return {"cuenta": cuenta["correo"], "unread_total": int(total.get("unreadItemCount", len(out))), "messages": out}


def _no_leidos(cuenta: dict[str, str], limit: int) -> dict[str, Any]:
    if cuenta.get("tipo") == "outlook":
        return _no_leidos_outlook(cuenta, limit)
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
        raise RuntimeError("No hay ningún correo añadido. Añádelo en Cacharro › Ajustes › Cuentas.")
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
    if c.get("tipo") == "outlook":
        _graph(
            c,
            "POST",
            "/sendMail",
            json={
                "message": {
                    "subject": subject,
                    "body": {"contentType": "Text", "content": body},
                    "toRecipients": [{"emailAddress": {"address": a.strip()}} for a in to.split(",") if a.strip()],
                },
                "saveToSentItems": True,
            },
        )
        return c["correo"]
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = c["correo"], to, subject
    msg.set_content(body)
    host, port = SERVIDORES["gmail"]["smtp"]
    with smtplib.SMTP_SSL(host, port, timeout=30) as smtp:
        if c.get("refresh"):  # signed in with Google in the browser
            smtp.ehlo()
            auth = base64.b64encode(_xoauth(c["correo"], _token(c))).decode()
            code, resp = smtp.docmd("AUTH", "XOAUTH2 " + auth)
            if code != 235:
                raise RuntimeError(f"Gmail no deja enviar: {resp.decode(errors='replace')}")
        else:
            smtp.login(c["correo"], c.get("clave", ""))
        smtp.send_message(msg)
    return c["correo"]
