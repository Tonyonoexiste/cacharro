"""Cacharro: several mail accounts: Gmail, Outlook and any other.

Accounts live in <config>/cuentas-correo.json (on this PC only, never in the repo):
  [{"correo": "a@gmail.com", "tipo": "gmail", "refresh": "<Google refresh token>"},
   {"correo": "c@gmail.com", "tipo": "gmail", "clave": "<app password>"},
   {"correo": "d@yahoo.es", "tipo": "otro", "clave": "…", "imap": [host, port], "smtp": [host, port]},
   {"correo": "b@outlook.com", "tipo": "outlook", "refresh": "<Microsoft refresh token>"}]

Gmail and Outlook sign in in the browser (inicio_sesion.py): Gmail then uses IMAP/SMTP
with OAuth (XOAUTH2), Outlook/Hotmail uses Microsoft Graph. The other way in is the address
and its password (anadir): IMAP/SMTP, finding the server by itself. Gmail, Yahoo and iCloud
want an app password there (myaccount.google.com/apppasswords); Microsoft no longer allows it.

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
import ssl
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
# providers whose server isn't imap.<domain>, or sends from another name: (domains or their first word, imap, smtp)
_OTROS = [
    ({"yahoo", "ymail", "rocketmail"}, "imap.mail.yahoo.com", "smtp.mail.yahoo.com"),
    ({"icloud.com", "me.com", "mac.com"}, "imap.mail.me.com", "smtp.mail.me.com"),
    ({"aol"}, "imap.aol.com", "smtp.aol.com"),
    ({"gmx.net", "gmx.de"}, "imap.gmx.net", "mail.gmx.net"),
    ({"gmx"}, "imap.gmx.com", "mail.gmx.com"),
]
_CON_CLAVE_APARTE = {"yahoo", "ymail", "rocketmail", "icloud", "me", "mac", "aol"}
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


def _servidores(correo: str) -> list[dict[str, tuple[str, int]]]:
    """Where that address's mail may be: the known one, or the usual names of its own domain."""
    dom = correo.rsplit("@", 1)[-1].lower()
    if dom in {"gmail.com", "googlemail.com"}:
        return [SERVIDORES["gmail"]]
    for doms, imap, smtp in _OTROS:
        if dom in doms or dom.split(".")[0] in doms:
            return [{"imap": (imap, 993), "smtp": (smtp, 465)}]
    # a company or school domain: its own server, or Google's
    return [
        {"imap": (f"imap.{dom}", 993), "smtp": (f"smtp.{dom}", 465)},
        {"imap": (f"mail.{dom}", 993), "smtp": (f"mail.{dom}", 465)},
        SERVIDORES["gmail"],
    ]


def anadir(correo: str, clave: str) -> None:
    """Add an account with its address and password, once the server has accepted them.
    ValueError, in words for the user, if it can't."""
    correo, clave = correo.strip(), clave.strip()
    if not _EMAIL.match(correo):
        raise ValueError("Ese correo no está bien escrito.")
    if tipo_de(correo) == "outlook":
        raise ValueError("Microsoft ya no deja entrar en Outlook y Hotmail con la contraseña. Usa el botón «Iniciar sesión con Microsoft».")
    dom = correo.rsplit("@", 1)[-1].lower()
    if dom in {"proton.me", "protonmail.com", "pm.me", "tutanota.com", "tuta.com"}:
        raise ValueError("Ese correo va cifrado y no deja que entren otros programas.")
    if not clave:
        raise ValueError("Falta la contraseña.")
    # Google shows its 16 letters in groups of four
    if re.fullmatch(r"[a-z]{4}( [a-z]{4}){3}", clave):
        clave = clave.replace(" ", "")
    rechazada = False
    for srv in _servidores(correo):
        gmail = srv is SERVIDORES["gmail"]
        cuenta: dict[str, Any] = {"correo": correo, "tipo": "gmail" if gmail else "otro", "clave": clave}
        if not gmail:
            cuenta["imap"], cuenta["smtp"] = list(srv["imap"]), list(srv["smtp"])
        try:
            with _imap(cuenta):
                pass
        except imaplib.IMAP4.error:
            rechazada = True
            if dom in {"gmail.com", "googlemail.com"}:
                raise ValueError(
                    "Google no acepta esa contraseña. No vale la normal: tiene que ser la de 16 letras que "
                    "te da en myaccount.google.com/apppasswords."
                ) from None
            if dom.split(".")[0] in _CON_CLAVE_APARTE:
                raise ValueError(
                    "No acepta esa contraseña. Este correo pide una «contraseña de aplicación», que se crea "
                    "en la seguridad de tu cuenta; la normal no vale."
                ) from None
            break  # that is its server; the password is wrong, so it isn't sent to any other
        except (OSError, UnicodeError) as exc:
            logger.info("No mail server at %s: %s", srv["imap"][0], exc)
            continue
        if not gmail:
            _busca_smtp(cuenta)
        _upsert(cuenta)
        return
    if rechazada:
        raise ValueError("El correo o la contraseña no son correctos. Si están bien, puede que tengas que activar IMAP en los ajustes de tu correo.")
    raise ValueError(f"No consigo conectar con el correo de {dom}. Comprueba que la dirección está bien y que tienes internet.")


def _busca_smtp(cuenta: dict[str, Any]) -> None:
    """Some providers send through 465, others through 587. Reading works either way."""
    host = cuenta["smtp"][0]
    for port in (465, 587):
        cuenta["smtp"] = [host, port]
        try:
            with _smtp(cuenta):
                return
        except (OSError, smtplib.SMTPException) as exc:
            logger.info("Can't send through %s:%s: %s", host, port, exc)
    cuenta["smtp"] = [host, 465]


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


def _seguro() -> ssl.SSLContext:
    """Checks the server's certificate. Windows downloads its roots little by little, so a new PC
    lacks some; certifi has them all."""
    import certifi

    ctx = ssl.create_default_context()
    ctx.load_verify_locations(certifi.where())
    return ctx


class _imap:
    def __init__(self, cuenta: dict[str, str]):
        self.c = cuenta

    def __enter__(self) -> imaplib.IMAP4_SSL:
        host, port = self.c.get("imap") or SERVIDORES["gmail"]["imap"]
        # imaplib doesn't check the certificate by itself, and here goes a password
        self.imap = imaplib.IMAP4_SSL(host, port, ssl_context=_seguro(), timeout=15)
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


class _smtp:
    """Signed in and ready to send."""

    def __init__(self, cuenta: dict[str, Any]):
        self.c = cuenta

    def __enter__(self) -> smtplib.SMTP:
        host, port = self.c.get("smtp") or SERVIDORES["gmail"]["smtp"]
        seguro = _seguro()
        if port == 465:
            self.smtp: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=15, context=seguro)
        else:
            self.smtp = smtplib.SMTP(host, port, timeout=15)
        try:
            if port != 465:
                self.smtp.starttls(context=seguro)  # raises if the server can't: never the password in the clear
            if self.c.get("refresh"):  # signed in with Google in the browser
                self.smtp.ehlo()
                auth = base64.b64encode(_xoauth(self.c["correo"], _token(self.c))).decode()
                code, resp = self.smtp.docmd("AUTH", "XOAUTH2 " + auth)
                if code != 235:
                    raise RuntimeError(f"Gmail no deja enviar: {resp.decode(errors='replace')}")
            else:
                self.smtp.login(self.c["correo"], self.c.get("clave", ""))
        except BaseException:
            self.smtp.close()
            raise
        return self.smtp

    def __exit__(self, *exc: Any) -> None:
        try:
            self.smtp.quit()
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
    with _smtp(c) as smtp:
        smtp.send_message(msg)
    return c["correo"]
