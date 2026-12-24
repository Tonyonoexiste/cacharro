"""Cacharro: sign in to Google or Microsoft in the browser (Chrome if it's installed).

One sign-in connects both the mail and the calendar of that account:
  google()    -> Gmail (IMAP/SMTP with OAuth) + Google Calendar
  microsoft() -> Outlook/Hotmail mail + Outlook calendar (Microsoft Graph)
  legrand()   -> the Legrand lights (Netatmo Connect), kept by cacharro_luces.py

The browser comes back to a one-off port on 127.0.0.1 (OAuth "loopback" + PKCE), so no
password ever passes through Cacharro; only the refresh token is kept, on this PC, in
cuentas-correo.json and cuentas-calendario.json.

It needs, once, the user's own app ids: GOOGLE_CLIENT_ID/GOOGLE_CLIENT_SECRET (a Google
Cloud "Desktop app" client) and OUTLOOK_CLIENT_ID (a Microsoft app registration with the
"Mobile and desktop applications" redirect http://localhost). See CACHARRO.md.
"""

from __future__ import annotations

import base64
import hashlib
import html
import logging
import os
import secrets
import shutil
import socket
import subprocess
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Callable

import httpx

logger = logging.getLogger(__name__)

G_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
G_TOKEN = "https://oauth2.googleapis.com/token"
G_SCOPE = "openid email https://www.googleapis.com/auth/calendar.events https://mail.google.com/"
MS = "https://login.microsoftonline.com/consumers/oauth2/v2.0"
MS_SCOPE = (
    "openid email profile offline_access https://graph.microsoft.com/Calendars.ReadWrite "
    "https://graph.microsoft.com/Mail.Read https://graph.microsoft.com/Mail.Send"
)

_PENDIENTE: dict[str, Any] = {}
LEGRAND_PORT = 8767  # Netatmo wants the exact address in the app's settings: http://localhost:8767/
_SERVIDOR: dict[str, Any] = {}  # the one waiting on that port


def estado() -> dict[str, Any]:
    return dict(_PENDIENTE)


def google_ids() -> tuple[str, str]:
    cid = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    sec = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    if not cid or not sec:
        raise RuntimeError(
            "Falta, una sola vez, el ID de cliente de Google (ID y secreto). "
            "Ponlo en Ajustes › Cuentas; cómo sacarlo: CACHARRO.md › «Cuentas»."
        )
    return cid, sec


def ms_id() -> str:
    cid = os.environ.get("OUTLOOK_CLIENT_ID", "").strip()
    if not cid:
        raise RuntimeError(
            "Falta, una sola vez, el ID de aplicación de Microsoft. "
            "Ponlo en Ajustes › Cuentas; cómo sacarlo: CACHARRO.md › «Cuentas»."
        )
    return cid


def _chrome() -> str | None:
    for p in (
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    ):
        if p.is_file():
            return str(p)
    return shutil.which("chrome")


def abrir(url: str) -> None:
    """Open the sign-in page in Chrome (a normal tab, with the user's own Google session)."""
    exe = _chrome()
    if exe:
        subprocess.Popen([exe, url], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # noqa: S603
    else:
        webbrowser.open(url)


class _Servidor(HTTPServer):
    allow_reuse_address = os.name != "nt"  # on Windows that would share the port with whoever has it

    def fuera(self) -> None:
        self.shutdown()
        self.server_close()


def _pagina(ok: bool, texto: str) -> bytes:
    color = "#1eff8c" if ok else "#ff5a4f"
    return (
        "<!doctype html><meta charset=utf-8><title>Cacharro</title>"
        "<body style='background:#05080b;color:#d8e3ee;font:18px sans-serif;display:grid;"
        f"place-items:center;height:90vh'><div style='text-align:center'><h2 style='color:{color}'>"
        f"Cacharro</h2><p>{texto}</p></div></body>"
    ).encode()


def _vuelta(
    tipo: str,
    auth_url: str,
    params: dict[str, str],
    redirect_host: str,
    canjear: Callable[[str, str, str], dict[str, Any]],
    guardar: Callable[[dict[str, Any]], str],
    port: int = 0,
    listo: str = "Listo: Cacharro ya tiene el correo y el calendario de {}.",
) -> dict[str, Any]:
    """The loopback dance: local port, browser, code -> tokens -> saved account."""
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    if port and (viejo := _SERVIDOR.pop("legrand", None)):  # asked again: the old one goes
        viejo.fuera()
    if not port:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
    redirect = f"http://{redirect_host}:{port}/"
    url = auth_url + "?" + urllib.parse.urlencode(
        {
            **params,
            "redirect_uri": redirect,
            "response_type": "code",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": state,
        }
    )
    _PENDIENTE.clear()
    _PENDIENTE.update(tipo=tipo, estado="esperando", url=url, mensaje="")

    class Vuelta(BaseHTTPRequestHandler):
        def log_message(self, *a: Any) -> None:
            pass

        def do_GET(self) -> None:  # noqa: N802
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            ok, texto, fin = False, "Algo ha fallado.", False
            if not q:  # e.g. the browser asking for /favicon.ico
                self.send_response(404)
                self.end_headers()
                return
            if q.get("state", [""])[0] != state:
                texto = "Respuesta no válida."
            elif "error" in q:
                fin = True
                texto = "No se ha dado permiso."
                _PENDIENTE.update(estado="error", mensaje=q.get("error_description", ["No diste permiso"])[0][:200])
            elif "code" in q:
                fin = True
                try:
                    cuenta = guardar(canjear(q["code"][0], verifier, redirect))
                    _PENDIENTE.update(estado="hecho", cuenta=cuenta)
                    ok = True
                    texto = listo.format(html.escape(cuenta)) + " Puedes cerrar esta pestaña."
                except Exception as exc:
                    logger.warning("%s sign-in failed: %s", tipo, exc)
                    _PENDIENTE.update(estado="error", mensaje=str(exc)[:200])
                    texto = html.escape(str(exc)[:200])
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(_pagina(ok, texto))
            if fin:
                threading.Thread(target=srv.fuera, daemon=True).start()

    srv = _Servidor(("127.0.0.1", port), Vuelta)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if tipo == "legrand":
        _SERVIDOR["legrand"] = srv

    def caducar() -> None:
        time.sleep(600)
        if _PENDIENTE.get("estado") == "esperando" and _PENDIENTE.get("url") == url:
            _PENDIENTE.update(estado="error", mensaje="Ha pasado demasiado tiempo; vuelve a intentarlo")
        srv.fuera()

    threading.Thread(target=caducar, daemon=True).start()
    abrir(url)
    return estado()


def _correo_de(d: dict[str, Any]) -> str:
    from ultron.server.correo import _correo_del_token

    cuenta = _correo_del_token(d.get("id_token", ""))
    if not cuenta:
        raise RuntimeError("No se ha podido saber qué cuenta es")
    if not d.get("refresh_token"):
        raise RuntimeError(d.get("error_description") or d.get("error") or "No se dio permiso")
    return cuenta


def google() -> dict[str, Any]:
    cid, sec = google_ids()

    def canjear(code: str, verifier: str, redirect: str) -> dict[str, Any]:
        return httpx.post(
            G_TOKEN,
            data={
                "client_id": cid,
                "client_secret": sec,
                "code": code,
                "code_verifier": verifier,
                "grant_type": "authorization_code",
                "redirect_uri": redirect,
            },
            timeout=20,
        ).json()

    def guardar(d: dict[str, Any]) -> str:
        from ultron.server import calendario, correo

        cuenta = _correo_de(d)
        granted = d.get("scope", "")
        if "calendar" in granted:
            calendario._upsert({"tipo": "google", "cuenta": cuenta, "refresh": d["refresh_token"]})
        if "mail.google.com" in granted:
            correo._upsert({"correo": cuenta, "tipo": "gmail", "refresh": d["refresh_token"]})
        logger.info("Google account connected")
        return cuenta

    return _vuelta(
        "google",
        G_AUTH,
        {"client_id": cid, "scope": G_SCOPE, "access_type": "offline", "prompt": "consent select_account"},
        "127.0.0.1",
        canjear,
        guardar,
    )


def microsoft() -> dict[str, Any]:
    cid = ms_id()

    def canjear(code: str, verifier: str, redirect: str) -> dict[str, Any]:
        return httpx.post(
            f"{MS}/token",
            data={
                "client_id": cid,
                "code": code,
                "code_verifier": verifier,
                "grant_type": "authorization_code",
                "redirect_uri": redirect,
                "scope": MS_SCOPE,
            },
            timeout=20,
        ).json()

    def guardar(d: dict[str, Any]) -> str:
        from ultron.server import calendario, correo

        cuenta = _correo_de(d)
        calendario._upsert({"tipo": "outlook", "cuenta": cuenta, "refresh": d["refresh_token"]})
        correo._upsert({"correo": cuenta, "tipo": "outlook", "refresh": d["refresh_token"]})
        logger.info("Microsoft account connected")
        return cuenta

    # Microsoft accepts any port on "localhost" when the app registers http://localhost
    return _vuelta(
        "outlook",
        f"{MS}/authorize",
        {"client_id": cid, "scope": MS_SCOPE, "prompt": "select_account"},
        "localhost",
        canjear,
        guardar,
    )


def legrand() -> dict[str, Any]:
    from ultron.server import cacharro_luces as luces

    cid, sec = luces.ids()

    def canjear(code: str, verifier: str, redirect: str) -> dict[str, Any]:
        return httpx.post(
            f"{luces.API}/oauth2/token",
            data={
                "client_id": cid,
                "client_secret": sec,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect,
                "scope": luces.SCOPE,
            },
            timeout=20,
        ).json()

    def guardar(d: dict[str, Any]) -> str:
        luces.guardar_tokens(d)
        n = len(luces.luces(nuevas=True))
        logger.info("Legrand connected: %d lights", n)
        return f"{n} luz" if n == 1 else f"{n} luces"

    return _vuelta(
        "legrand",
        f"{luces.API}/oauth2/authorize",
        {"client_id": cid, "scope": luces.SCOPE},
        "localhost",
        canjear,
        guardar,
        LEGRAND_PORT,
        "Listo: Cacharro ya ve {}.",
    )


def refrescar(tipo: str, refresh: str, scope: str | None = None) -> dict[str, Any]:
    """A fresh access token from a refresh token ("google" or "outlook")."""
    if tipo in ("google", "gmail"):
        cid, sec = google_ids()
        data = {"client_id": cid, "client_secret": sec, "refresh_token": refresh, "grant_type": "refresh_token"}
        return httpx.post(G_TOKEN, data=data, timeout=20).json()
    data = {"client_id": ms_id(), "grant_type": "refresh_token", "refresh_token": refresh}
    if scope:
        data["scope"] = scope
    return httpx.post(f"{MS}/token", data=data, timeout=20).json()
