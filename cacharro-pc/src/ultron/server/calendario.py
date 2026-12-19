"""Cacharro: Google Calendar and Outlook calendar, read and write.

Accounts live in <config>/cuentas-calendario.json (on this PC only, never in the repo):
  [{"tipo": "google", "cuenta": "a@gmail.com", "refresh": "..."},
   {"tipo": "outlook", "cuenta": "b@outlook.com", "refresh": "..."}]

Google: OAuth for an installed app. Google does not allow the device-code flow
for Calendar, so the sign-in opens the browser on this PC and comes back to a
one-off local port (loopback + PKCE). Needs a "Desktop app" OAuth client of the
user's own (GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET in cloud-keys.env).

Outlook: Microsoft's device code, like the mail (same OUTLOOK_CLIENT_ID), asking
for Microsoft Graph's Calendars.ReadWrite.

Only refresh tokens are stored. Creating, changing and deleting events is
always confirmed by the user first (assistant_tools returns {"confirm": ...}).
"""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_TOKENS: dict[str, tuple[str, float]] = {}
_IDS: dict[str, dict[str, Any]] = {}
_DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
_MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]  # short id (e1, e2…) -> event, from the last listing

_G_TOKEN = "https://oauth2.googleapis.com/token"
_G_API = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
_G_SCOPE = "openid email https://www.googleapis.com/auth/calendar.events"
_MS_SCOPE = "https://graph.microsoft.com/Calendars.ReadWrite offline_access openid email profile"
_GRAPH = "https://graph.microsoft.com/v1.0/me"


def _file() -> Path:
    from ultron.core.paths import get_config_dir

    return get_config_dir() / "cuentas-calendario.json"


def _load() -> list[dict[str, str]]:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return [c for c in d if isinstance(c, dict) and c.get("cuenta") and c.get("refresh")]
    except (OSError, ValueError):
        return []


def _save(cuentas: list[dict[str, str]]) -> None:
    p = _file()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cuentas, indent=1), encoding="utf-8")


def _key(c: dict[str, str]) -> str:
    return f"{c['tipo']}:{c['cuenta'].lower()}"


def _upsert(cuenta: dict[str, str]) -> None:
    with _LOCK:
        resto = [c for c in _load() if _key(c) != _key(cuenta)]
        _save(resto + [cuenta])


def listar() -> list[dict[str, str]]:
    return [{"cuenta": c["cuenta"], "tipo": c["tipo"]} for c in _load()]


def hay_cuentas() -> bool:
    return bool(_load())


def quitar(tipo: str, cuenta: str) -> None:
    with _LOCK:
        cuentas = _load()
        resto = [c for c in cuentas if _key(c) != f"{tipo}:{cuenta.strip().lower()}"]
        if len(resto) == len(cuentas):
            raise ValueError("No tengo ese calendario")
        _save(resto)
    _TOKENS.pop(f"{tipo}:{cuenta.strip().lower()}", None)


def _email_de(jwt: str) -> str:
    from ultron.server.correo import _correo_del_token

    return _correo_del_token(jwt)


def estado_conexion() -> dict[str, Any]:
    from ultron.server import inicio_sesion

    return inicio_sesion.estado()


# -- sign-in: in the browser, together with the mail (inicio_sesion.py) -----------------------


def _google_ids() -> tuple[str, str]:
    from ultron.server import inicio_sesion

    return inicio_sesion.google_ids()


def google_empezar() -> dict[str, Any]:
    from ultron.server import inicio_sesion

    return inicio_sesion.google()


def outlook_empezar() -> dict[str, Any]:
    from ultron.server import inicio_sesion

    return inicio_sesion.microsoft()


# -- tokens ------------------------------------------------------------------------------------


def _token(c: dict[str, str]) -> str:
    key = _key(c)
    tok, hasta = _TOKENS.get(key, ("", 0.0))
    if tok and time.time() < hasta:
        return tok
    from ultron.server import inicio_sesion

    d = inicio_sesion.refrescar(c["tipo"], c["refresh"], None if c["tipo"] == "google" else _MS_SCOPE)
    if "access_token" not in d:
        raise RuntimeError(
            f"El calendario de {c['cuenta']} pide volver a conectarse: {d.get('error_description') or d.get('error')}"
        )
    if d.get("refresh_token") and d["refresh_token"] != c["refresh"]:
        _upsert({**c, "refresh": d["refresh_token"]})
    _TOKENS[key] = (d["access_token"], time.time() + int(d.get("expires_in", 3600)) - 60)
    return d["access_token"]


def _http(c: dict[str, str], method: str, url: str, **kw: Any) -> Any:
    headers = {"Authorization": f"Bearer {_token(c)}", **kw.pop("headers", {})}
    r = httpx.request(method, url, headers=headers, timeout=20, **kw)
    if r.status_code >= 400:
        try:
            err = r.json().get("error")
            msg = err.get("message") if isinstance(err, dict) else err
        except ValueError:
            msg = r.text[:200]
        raise RuntimeError(f"El calendario ({c['cuenta']}) respondió {r.status_code}: {msg}")
    return r.json() if r.content else {}


# -- events --------------------------------------------------------------------------------------


def _local(dt: datetime) -> datetime:
    return dt.astimezone() if dt.tzinfo else dt.replace(tzinfo=datetime.now().astimezone().tzinfo)


def _g_parse(v: dict[str, str]) -> tuple[datetime, bool]:
    if "dateTime" in v:
        return datetime.fromisoformat(v["dateTime"].replace("Z", "+00:00")).astimezone(), False
    return datetime.combine(date.fromisoformat(v["date"]), datetime.min.time()).astimezone(), True


def _ms_parse(v: dict[str, str]) -> datetime:
    return datetime.fromisoformat(v["dateTime"][:19]).replace(tzinfo=timezone.utc).astimezone()


def _listar_cuenta(c: dict[str, str], start: datetime, end: datetime) -> list[dict[str, Any]]:
    out = []
    if c["tipo"] == "google":
        d = _http(
            c, "GET", _G_API,
            params={"timeMin": start.isoformat(), "timeMax": end.isoformat(), "singleEvents": "true",
                    "orderBy": "startTime", "maxResults": 50},
        )
        for e in d.get("items", []):
            s, todo = _g_parse(e.get("start", {}))
            f, _ = _g_parse(e.get("end", {}))
            out.append({"cuenta": c, "id": e["id"], "titulo": e.get("summary", "(sin título)"),
                        "inicio": s, "fin": f, "todo_el_dia": todo, "lugar": e.get("location", "")})
    else:
        d = _http(
            c, "GET", f"{_GRAPH}/calendarView",
            params={"startDateTime": start.astimezone(timezone.utc).isoformat(),
                    "endDateTime": end.astimezone(timezone.utc).isoformat(), "$top": 50,
                    "$orderby": "start/dateTime", "$select": "id,subject,start,end,location,isAllDay"},
            headers={"Prefer": 'outlook.timezone="UTC"'},
        )
        for e in d.get("value", []):
            out.append({"cuenta": c, "id": e["id"], "titulo": e.get("subject") or "(sin título)",
                        "inicio": _ms_parse(e["start"]), "fin": _ms_parse(e["end"]),
                        "todo_el_dia": bool(e.get("isAllDay")),
                        "lugar": (e.get("location") or {}).get("displayName", "")})
    return out


def eventos(start: datetime, end: datetime) -> list[dict[str, Any]]:
    """Events of every connected calendar, with short ids (e1, e2…) for changing them."""
    todos, errores = [], []
    for c in _load():
        try:
            todos += _listar_cuenta(c, start, end)
        except Exception as exc:
            logger.warning("Calendar %s failed: %s", c["tipo"], exc)
            errores.append({"cuenta": c["cuenta"], "error": str(exc)})
    todos.sort(key=lambda e: e["inicio"])
    _IDS.clear()
    out = []
    for i, e in enumerate(todos, 1):
        _IDS[f"e{i}"] = e
        w = e["inicio"]
        out.append({
            "id": f"e{i}",
            "title": str(e["titulo"])[:120],
            "when": f"{_DIAS[w.weekday()]} {w.day} {_MESES[w.month - 1]}"
            + (" (todo el día)" if e["todo_el_dia"] else f" {w:%H:%M}-{e['fin']:%H:%M}"),
            "location": str(e["lugar"])[:80],
            "calendar": f"{e['cuenta']['cuenta']} ({e['cuenta']['tipo']})",
        })
    return out + errores


def evento(eid: str) -> dict[str, Any]:
    e = _IDS.get(str(eid).strip().lower())
    if not e:
        raise LookupError("No sé qué evento es. Mira antes el calendario (calendar_events) y usa su id (e1, e2…).")
    return e


def cuenta(nombre: str | None) -> dict[str, str]:
    cuentas = _load()
    if not cuentas:
        raise RuntimeError("No hay ningún calendario conectado. Conéctalo en Cacharro › Ajustes › Cuentas.")
    n = (nombre or "").strip().lower()
    if n:
        for c in cuentas:
            if n in (c["cuenta"].lower(), c["tipo"]) or n in c["cuenta"].lower():
                return c
        if n in {"google", "gmail"}:
            raise RuntimeError("No hay ningún Google Calendar conectado.")
    return cuentas[0]


def _cuerpo(c: dict[str, str], titulo: str | None, inicio: datetime | None, fin: datetime | None,
            lugar: str | None) -> dict[str, Any]:
    b: dict[str, Any] = {}
    if c["tipo"] == "google":
        if titulo is not None:
            b["summary"] = titulo
        if lugar is not None:
            b["location"] = lugar
        if inicio is not None and fin is not None:
            b["start"] = {"dateTime": _local(inicio).isoformat()}
            b["end"] = {"dateTime": _local(fin).isoformat()}
    else:
        if titulo is not None:
            b["subject"] = titulo
        if lugar is not None:
            b["location"] = {"displayName": lugar}
        if inicio is not None and fin is not None:
            fmt = "%Y-%m-%dT%H:%M:%S"
            b["start"] = {"dateTime": _local(inicio).astimezone(timezone.utc).strftime(fmt), "timeZone": "UTC"}
            b["end"] = {"dateTime": _local(fin).astimezone(timezone.utc).strftime(fmt), "timeZone": "UTC"}
            b["isAllDay"] = False
    return b


def crear(nombre_cuenta: str | None, titulo: str, inicio: datetime, minutos: int, lugar: str = "") -> str:
    c = cuenta(nombre_cuenta)
    fin = inicio + timedelta(minutes=minutos)
    body = _cuerpo(c, titulo, inicio, fin, lugar or None)
    url = _G_API if c["tipo"] == "google" else f"{_GRAPH}/events"
    _http(c, "POST", url, json=body)
    return c["cuenta"]


def modificar(eid: str, titulo: str | None, inicio: datetime | None, minutos: int | None,
              lugar: str | None) -> dict[str, Any]:
    e = evento(eid)
    c = e["cuenta"]
    fin = None
    if inicio is not None or minutos:
        base = inicio or e["inicio"]
        dur = timedelta(minutes=minutos) if minutos else (e["fin"] - e["inicio"])
        if e["todo_el_dia"] and not minutos:
            dur = timedelta(hours=1)
        inicio, fin = base, base + dur
    body = _cuerpo(c, titulo, inicio, fin, lugar)
    if not body:
        raise ValueError("No hay nada que cambiar")
    url = f"{_G_API}/{e['id']}" if c["tipo"] == "google" else f"{_GRAPH}/events/{e['id']}"
    _http(c, "PATCH", url, json=body)
    return e


def borrar(eid: str) -> dict[str, Any]:
    e = evento(eid)
    c = e["cuenta"]
    url = f"{_G_API}/{e['id']}" if c["tipo"] == "google" else f"{_GRAPH}/events/{e['id']}"
    _http(c, "DELETE", url)
    _IDS.pop(str(eid).strip().lower(), None)
    return e
