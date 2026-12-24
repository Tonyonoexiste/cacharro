"""Cacharro: the user's Legrand lights ("with Netatmo", the ones in the Home + Control app).

They are driven through Netatmo Connect (dev.netatmo.com), with the user's own app id. The
sign-in is done by the user in the browser (inicio_sesion.legrand); only the tokens are kept,
in cuentas-luces.json, on this PC.

Same interface as pc_control: TOOLS, NAMES, run(name, args, said) and execute(action, args),
plus INSTANT (orders that don't need the AI) and the timetable (HORARIOS), which runs here.
Only lights are ever touched: never sockets, heaters or shutters.
"""

from __future__ import annotations

import difflib
import json
import logging
import math
import os
import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

from ultron.server.cacharro_extras import _fn, _plano, _y

logger = logging.getLogger(__name__)
API = "https://api.netatmo.com"
SCOPE = "read_magellan write_magellan"
# switches, dimmers, micromodules, latching relays, Zigbee and BTicino lights
_DE_LUZ = {"NLL", "NLLM", "NLF", "NLFN", "NLFE", "NLM", "NLIS", "NLPT", "Z3L", "BNLD", "BNIL", "BN3L"}
_REGULA = {"NLF", "NLFN", "NLFE", "BNLD"}
_PUEDE_SER = {"NLP", "NLPM", "NLPBS", "NLC"}  # sockets and cable outlets: only if set up as a light
_DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
_SIN_CONECTAR = "Aún no has conectado tus luces. Se hace en la ventana de Cacharro, en la pestaña Luces."
_CERROJO = threading.RLock()  # the tokens: each refresh cancels the one before
_HORAS = threading.RLock()
_CASA: dict[str, Any] = {"at": 0.0, "luces": [], "sitio": None}


class ErrorLuces(Exception):
    """Something the user can be told."""


# -- the account ---------------------------------------------------------------------------


def _file() -> Path:
    return Path(os.environ.get("OPENJARVIS_HOME") or Path.home() / ".openjarvis") / "cuentas-luces.json"


def _load() -> dict[str, Any]:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict[str, Any]) -> None:
    p = _file()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    os.replace(tmp, p)


def ids() -> tuple[str, str]:
    cid = os.environ.get("LEGRAND_CLIENT_ID", "").strip()
    sec = os.environ.get("LEGRAND_CLIENT_SECRET", "").strip()
    if not cid or not sec:
        raise RuntimeError("Faltan el «client ID» y el «client secret» de tu app de Netatmo.")
    return cid, sec


def conectado() -> bool:
    return bool(_load().get("refresh"))


def guardar_tokens(d: dict[str, Any]) -> None:
    if not d.get("refresh_token") or not d.get("access_token"):
        raise ErrorLuces("Netatmo no ha dado permiso: " + str(d.get("error_description") or d.get("error") or "sin motivo")[:120])
    with _CERROJO:
        _save({"refresh": d["refresh_token"], "access": d["access_token"], "hasta": time.time() + float(d.get("expires_in") or 10800) - 300})


def desconectar() -> None:
    with _CERROJO:
        _file().unlink(missing_ok=True)
        _CASA.update(at=0.0, luces=[], sitio=None)


def _token(gastado: str = "") -> str:
    """A valid access token; 'gastado' is one that has just been refused."""
    with _CERROJO:
        d = _load()
        if not d.get("refresh"):
            raise ErrorLuces(_SIN_CONECTAR)
        if d.get("access") and d["access"] != gastado and time.time() < d.get("hasta", 0):
            return d["access"]
        try:
            cid, sec = ids()
        except RuntimeError as exc:
            raise ErrorLuces(str(exc)) from None
        r = httpx.post(
            f"{API}/oauth2/token",
            data={"grant_type": "refresh_token", "refresh_token": d["refresh"], "client_id": cid, "client_secret": sec},
            timeout=15,
        )
        if r.status_code in (400, 401, 403):
            logger.warning("Legrand refused the refresh token (%s)", r.status_code)
            raise ErrorLuces("Legrand pide que vuelvas a dar permiso. Pulsa Conectar en la pestaña Luces.")
        r.raise_for_status()
        guardar_tokens(r.json())
        return _load()["access"]


def _pide(metodo: str, ruta: str, **kw: Any) -> dict[str, Any]:
    try:
        tok = _token()
        for intento in (0, 1):
            r = httpx.request(metodo, f"{API}/api/{ruta}", headers={"Authorization": f"Bearer {tok}"}, timeout=12, **kw)
            d = r.json() if "json" in r.headers.get("content-type", "") else {}
            err = d.get("error") if isinstance(d.get("error"), dict) else {}
            if intento == 0 and (r.status_code == 401 or err.get("code") in (2, 3)):  # token expired
                tok = _token(tok)
                continue
            break
    except httpx.HTTPError as exc:
        logger.warning("Legrand %s failed: %s", ruta, type(exc).__name__)
        raise ErrorLuces("No consigo hablar con Legrand. Mira si hay internet.") from exc
    if r.status_code == 429 or err.get("code") == 26:
        raise ErrorLuces("Legrand dice que son demasiadas órdenes seguidas. Espera un momento.")
    if r.status_code >= 400 or err:
        logger.warning("Legrand %s: %s %s", ruta, r.status_code, str(err)[:200])
        if err.get("code") == 13 or r.status_code == 403:
            raise ErrorLuces("A Cacharro le falta permiso para las luces. Vuelve a pulsar Conectar en la pestaña Luces.")
        raise ErrorLuces("Legrand ha dado un error. Prueba otra vez.")
    return d


# -- the lights ----------------------------------------------------------------------------


def _es_luz(m: dict[str, Any]) -> bool:
    uso = m.get("appliance_type")
    if m.get("type") in _DE_LUZ:
        return uso in (None, "", "light", "other", "unknown")
    return m.get("type") in _PUEDE_SER and uso == "light"


def luces(nuevas: bool = False) -> list[dict[str, Any]]:
    """The lights and their rooms, kept for an hour (every order needs them)."""
    if not nuevas and _CASA["luces"] and time.time() - _CASA["at"] < 3600:
        return _CASA["luces"]
    casas = (_pide("GET", "homesdata").get("body") or {}).get("homes") or []
    xs, sitio = [], None
    for c in casas:
        salas = {s.get("id"): s.get("name", "") for s in c.get("rooms") or []}
        suyas = [
            {"id": m["id"], "nombre": (m.get("name") or "Luz").strip(), "sala": salas.get(m.get("room_id"), "").strip(), "casa": c["id"],
             "puente": m.get("bridge"), "regula": m.get("type") in _REGULA}
            for m in c.get("modules") or [] if m.get("id") and _es_luz(m)
        ]
        xs += suyas
        if suyas and not sitio and len(c.get("coordinates") or []) == 2:
            sitio = (float(c["coordinates"][1]), float(c["coordinates"][0]))  # it gives (lon, lat)
    _CASA.update(at=time.time(), luces=xs, sitio=sitio)
    return xs


def estado() -> list[dict[str, Any]]:
    """The lights with how they are now: on, brightness (0-100 or None) and whether they answer."""
    xs = luces()
    ahora: dict[str, dict[str, Any]] = {}
    for casa in {x["casa"] for x in xs}:
        cuerpo = _pide("GET", "homestatus", params={"home_id": casa}).get("body") or {}
        ahora |= {m["id"]: m for m in (cuerpo.get("home") or {}).get("modules") or [] if m.get("id")}
    out = []
    for x in xs:
        m = ahora.get(x["id"], {})
        regula = x["regula"] or m.get("brightness") is not None
        out.append({**x, "on": bool(m.get("on")), "brillo": m.get("brightness") if regula else None, "regula": regula,
                    "responde": m.get("reachable", bool(m)) is not False})
    return out


def pon(cuales: list[dict[str, Any]], on: bool, brillo: int | None = None) -> None:
    por_casa: dict[str, list[dict[str, Any]]] = {}
    for x in cuales:
        m: dict[str, Any] = {"id": x["id"]}
        if on and brillo is not None and x["regula"]:
            m["brightness"] = max(1, min(100, int(brillo)))
        else:
            m["on"] = on
        if x.get("puente"):
            m["bridge"] = x["puente"]
        por_casa.setdefault(x["casa"], []).append(m)
    malas: set[str] = set()
    for casa, mods in por_casa.items():
        d = _pide("POST", "setstate", json={"home": {"id": casa, "modules": mods}})
        malas |= {str(e.get("id")) for e in (d.get("body") or {}).get("errors") or [] if isinstance(e, dict)}
    if malas:
        fallan = [x["nombre"] for x in cuales if x["id"] in malas] or ["Alguna luz"]
        raise ErrorLuces(f"{_y(fallan)} no responde{'n' if len(fallan) > 1 else ''}.")


_LUZ = r"\b(luz|luces|lampara|lamparas|bombilla|bombillas)\b"
_TODAS = {"", "todas", "todo", "casa", "la casa", "toda la casa", "de casa", "de la casa", "de toda la casa", "todas las luces"}


def _sin_luz(q: str) -> str:
    """'la luz del salon' -> 'salon'."""
    q = re.sub(r"^(?:(?:toda|todas|todo|la|las|el|los|mi|mis) )*(?:(?:luz|luces|lampara|lamparas|bombilla|bombillas)\b ?)?", "", q)
    return re.sub(r"^(?:(?:del|de|en|la|las|el|los|mi) )+", "", q + " ").strip()


def busca(donde: str, exacto: bool = False) -> tuple[list[dict[str, Any]], str]:
    """The lights meant and how to call them out loud. ([], "") if none; several that aren't
    a room, for a singular, come back as ([…], "") : ask which."""
    xs = luces()
    q = _plano(donde)
    corto = _sin_luz(q)
    if not exacto and corto in _TODAS:
        if re.search(r"\b(luz|lampara|bombilla)\b", q) and len(xs) > 1 and "casa" not in q:
            return xs, ""
        return xs, "todas las luces" if len(xs) > 1 else "la luz"
    for t in dict.fromkeys((q, re.sub(r"^(el|la|los|las) ", "", q), corto)):
        if not t:
            continue
        if una := [x for x in xs if _plano(x["nombre"]) == t]:
            if len(una) == 1:
                return una, una[0]["nombre"]
            if {_plano(x["sala"]) for x in una} != {t}:
                return una, ""
        if sala := [x for x in xs if _plano(x["sala"]) == t]:
            return sala, ("las luces" if len(sala) > 1 else "la luz") + f" de {sala[0]['sala']}"
    if exacto:
        return [], ""
    palabras = set(corto.split())
    if una := [x for x in xs if palabras and palabras <= set(_plano(f"{x['nombre']} {x['sala']}").split())]:
        salas = {x["sala"] for x in una}
        if len(una) == 1:
            return una, una[0]["nombre"]
        if "luces" in q.split() and len(salas) == 1:
            return una, f"las luces de {una[0]['sala']}"
        return una, ""
    parecido = {_plano(n): n for x in xs for n in (x["nombre"], x["sala"]) if n}  # misheard: "el sarón"
    if cerca := difflib.get_close_matches(corto, list(parecido), 1, 0.78):
        return busca(parecido[cerca[0]], exacto=True)
    return [], ""


def _busca_varias(donde: str, exacto: bool = False) -> tuple[list[dict[str, Any]], str]:
    """Also 'el salón y la cocina'."""
    cuales, nombre = busca(donde, exacto)
    partes = re.split(r"\s*,\s*|\s+y\s+", donde)
    if cuales or len(partes) < 2:
        return cuales, nombre
    juntas: dict[str, dict[str, Any]] = {}
    nombres = []
    for p in partes:
        c, n = busca(p, exacto)
        if not c or not n:
            return [], ""
        juntas |= {x["id"]: x for x in c}
        nombres.append(n)
    return list(juntas.values()), _y(nombres)


def _elige(donde: str) -> tuple[list[dict[str, Any]], str]:
    cuales, nombre = _busca_varias(donde)
    if not cuales:
        if not luces():
            raise ErrorLuces("Estás conectado, pero no veo ninguna luz en tu casa de Home + Control.")
        luces(nuevas=True)  # perhaps it has just been added or renamed
        cuales, nombre = _busca_varias(donde)
    if not cuales:
        raise ErrorLuces(f"No encuentro esa luz. Tienes: {_y(_nombres(luces()))}.")
    if not nombre:
        raise ErrorLuces(f"¿Cuál? Tienes: {_y(_nombres(cuales))}.")
    return cuales, nombre


def _nombres(xs: list[dict[str, Any]]) -> list[str]:
    veces = [x["nombre"] for x in xs]
    return [f"{x['nombre']} de {x['sala']}" if veces.count(x["nombre"]) > 1 and x["sala"] else x["nombre"] for x in xs][:12]


def ordena(donde: str, on: bool, brillo: int | None = None, cambio: int = 0, menos: str = "") -> str:
    """Do it, and what to say."""
    cuales, nombre = _elige(donde)
    if menos:
        fuera, cual = _elige(menos)
        cuales = [x for x in cuales if x["id"] not in {f["id"] for f in fuera}]
        if not cuales:
            return "Entonces no queda ninguna luz que tocar."
        nombre += f" menos {cual}"
    if cambio:
        regulan = [x for x in estado() if x["id"] in {c["id"] for c in cuales} and x["regula"]]
        if not regulan:
            return "Esa luz solo se enciende y se apaga; no se puede regular."
        base = max((x["brillo"] or 0) if x["on"] else 0 for x in regulan)
        brillo, cuales, on = max(5, min(100, base + cambio)), regulan, True
    if brillo is not None and brillo <= 0:
        on, brillo = False, None
    if on and brillo is not None and not any(x["regula"] for x in cuales):
        if brillo < 100:  # some lights only show they can be dimmed in their state
            cuales = [x for x in estado() if x["id"] in {c["id"] for c in cuales}]
        if brillo < 100 and not any(x["regula"] for x in cuales):
            return "Esa luz solo se enciende y se apaga; no se puede regular."
    pon(cuales, on, brillo)
    if on and brillo is not None:
        return f"Pongo {nombre} al {brillo} por ciento."
    return f"{'Enciendo' if on else 'Apago'} {nombre}."


def encendidas() -> str:
    xs = [x for x in estado() if x["on"]]
    return "No hay ninguna luz encendida." if not xs else ("Está encendida: " if len(xs) == 1 else "Están encendidas: ") + _y(_nombres(xs)) + "."


# -- the timetable ---------------------------------------------------------------------------


def _sol(dia: date, lat: float, lon: float, sale: bool) -> datetime | None:
    """Sunrise or sunset, local time (NOAA's short formula, good to a couple of minutes)."""
    n = dia.timetuple().tm_yday
    g = 2 * math.pi / 365 * (n - 1 + ((6 if sale else 18) - lon / 15) / 24)
    ecu = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    dec = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
           + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    la = math.radians(lat)
    c = math.cos(math.radians(90.833)) / (math.cos(la) * math.cos(dec)) - math.tan(la) * math.tan(dec)
    if abs(c) > 1:
        return None
    ha = math.degrees(math.acos(c))
    minutos = 720 - 4 * (lon + (ha if sale else -ha)) - ecu
    return (datetime(dia.year, dia.month, dia.day, tzinfo=timezone.utc) + timedelta(minutes=minutos)).astimezone().replace(tzinfo=None)


def _toca(h: dict[str, Any], dia: date) -> datetime | None:
    """When it goes off that day (None: it doesn't)."""
    if h.get("dia"):
        if h["dia"] != dia.isoformat():
            return None
    elif dia.weekday() not in h["dias"]:
        return None
    if h["hora"] in ("anochecer", "amanecer"):
        if not _CASA["sitio"]:
            luces(nuevas=True)
        return _sol(dia, *_CASA["sitio"], h["hora"] == "amanecer") if _CASA["sitio"] else None
    return datetime.combine(dia, datetime.strptime(h["hora"], "%H:%M").time())


def horarios() -> list[dict[str, Any]]:
    from ultron.server.assistant_tools import _kv

    try:
        return json.loads(_kv("cacharro_luces") or "[]")
    except ValueError:
        return []


def _guarda(hs: list[dict[str, Any]]) -> None:
    from ultron.server.assistant_tools import _kv

    _kv("cacharro_luces", json.dumps(hs, ensure_ascii=False))


def nuevo_horario(donde: str, on: bool, hora: str, dias: list[int] | None = None, brillo: int | None = None, una_vez: bool = False) -> dict[str, Any]:
    hora = _plano(hora) if not re.search(r"\d", hora) else hora.strip()
    if hora not in ("anochecer", "amanecer"):
        m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", hora)
        if not m or int(m[1]) > 23 or int(m[2]) > 59:
            raise ErrorLuces("Esa hora no la entiendo. Pon por ejemplo 21:30, «anochecer» o «amanecer».")
        hora = f"{int(m[1]):02d}:{m[2]}"
    _, nombre = _elige(donde)
    if hora in ("anochecer", "amanecer") and not _CASA["sitio"]:
        luces(nuevas=True)
        if not _CASA["sitio"]:
            raise ErrorLuces("Tu casa no tiene la dirección puesta en Home + Control, así que no sé cuándo anochece. Usa una hora.")
    dias = sorted({int(d) for d in dias or [] if 0 <= int(d) <= 6}) or list(range(7))
    h: dict[str, Any] = {"id": uuid.uuid4().hex[:8], "donde": donde.strip()[:80], "nombre": nombre, "on": bool(on),
                         "brillo": max(1, min(100, int(brillo))) if on and brillo else None, "hora": hora, "dias": dias, "hecho": ""}
    ahora = datetime.now()
    if una_vez:
        h["dia"] = ahora.date().isoformat()
        cuando = _toca(h, ahora.date())
        if cuando is None or cuando <= ahora - timedelta(minutes=1):
            h["dia"] = (ahora.date() + timedelta(days=1)).isoformat()
    else:
        cuando = _toca(h, ahora.date())
        if cuando and cuando <= ahora:  # today's has gone by: from tomorrow on
            h["hecho"] = ahora.date().isoformat()
    with _HORAS:
        hs = horarios()
        if len(hs) >= 40:
            raise ErrorLuces("Ya tienes 40 horarios. Borra alguno antes.")
        _guarda([*hs, h])
    return h


def borra_horario(ident: str) -> bool:
    with _HORAS:
        hs = horarios()
        quedan = [h for h in hs if h["id"] != ident]
        _guarda(quedan)
    return len(quedan) < len(hs)


def cuenta(h: dict[str, Any]) -> str:
    """'enciendo Salón a las 21:30, de lunes a viernes'."""
    que = f"pongo {h['nombre']} al {h['brillo']} %" if h.get("brillo") else f"{'enciendo' if h['on'] else 'apago'} {h['nombre']}"
    hora = {"anochecer": "al anochecer", "amanecer": "al amanecer"}.get(h["hora"]) or (
        f"a la{'' if re.match(r'(01|13):', h['hora']) else 's'} {h['hora'].lstrip('0') if not h['hora'].startswith('00') else h['hora']}")
    if h.get("dia"):
        d = date.fromisoformat(h["dia"])
        cuando = "hoy" if d == date.today() else "mañana" if d == date.today() + timedelta(days=1) else f"el {d.day}/{d.month}"
    else:
        cuando = {(0, 1, 2, 3, 4, 5, 6): "todos los días", (0, 1, 2, 3, 4): "de lunes a viernes", (5, 6): "los fines de semana"}.get(
            tuple(h["dias"])) or "los " + _y([_DIAS[d] + ("s" if d > 4 else "") for d in h["dias"]])
    return f"{que} {hora}, {cuando}"


def _repasa(ahora: datetime) -> None:
    """Do what is due. More than 10 minutes late (the PC was off) it is skipped."""
    hoy = ahora.date().isoformat()
    for h in horarios():
        try:
            if h.get("dia", "9") < hoy:
                borra_horario(h["id"])
                continue
            if h.get("hecho") == hoy:
                continue
            cuando = _toca(h, ahora.date())
            if cuando is None or not cuando <= ahora < cuando + timedelta(minutes=10):
                continue
            ordena(h["donde"], h["on"], h.get("brillo"))
            logger.info("Lights by timetable: done")
        except Exception as exc:  # tried again on the next round, for 10 minutes
            logger.warning("Lights by timetable failed: %s", exc if isinstance(exc, ErrorLuces) else type(exc).__name__)
            continue
        if h.get("dia"):
            borra_horario(h["id"])
        else:
            with _HORAS:
                _guarda([{**x, "hecho": hoy} if x["id"] == h["id"] else x for x in horarios()])


def _bucle() -> None:
    while True:
        time.sleep(20)
        try:
            if horarios() and conectado():
                _repasa(datetime.now())
        except Exception:
            logger.warning("Lights timetable error", exc_info=True)


def start() -> None:
    threading.Thread(target=_bucle, name="cacharro-luces", daemon=True).start()


# -- by voice ----------------------------------------------------------------------------------

_S = {"type": "string"}
_ON = {"type": "boolean"}
_PCT = {"type": "integer", "description": "0-100, only if the user gave one"}
_DONDE = {"type": "string", "description": "the light or room as the user said it, in Spanish; 'todas' for the whole house"}
TOOLS = [
    _fn("set_lights", "Turn the user's home lights (Legrand) on or off now, or dim them.", {"where": _DONDE, "on": _ON, "brightness": _PCT, "except": {"type": "string", "description": "lights or room to leave alone ('todas menos la cocina' -> 'la cocina')"}}, ["where", "on"]),
    _fn("list_lights", "The user's home lights, their rooms, which are on, and the timetable."),
    _fn("schedule_lights", "Turn home lights on or off at a time, by themselves: 'apaga la luz del salón en 10 minutos', "
        "'enciende el pasillo al anochecer todos los días'. time = local 'HH:MM', 'anochecer' (sunset) or 'amanecer' (sunrise). "
        "once = true for a single time (the next time it is that hour), false to repeat; days 0=Monday…6=Sunday, empty = every day.",
        {"where": _DONDE, "on": _ON, "brightness": _PCT, "time": _S, "once": _ON, "days": {"type": "array", "items": {"type": "integer"}}},
        ["where", "on", "time", "once"]),
    _fn("delete_light_schedule", "Delete one entry of the lights' timetable by its id (from list_lights), when the user asks.", {"id": _S}, ["id"]),
]
NAMES = {t["function"]["name"] for t in TOOLS}

# what the AI has to work out: times, days, conditions
_CUANDO = re.compile(r"\b(a las?|al (anochecer|amanecer|mediodia)|cuando|manana|esta (noche|tarde)|todos los|todas las (noches|tardes|mananas)|cada|dentro|en \w+ (minutos?|horas?|segundos?)|"
                     r"en (un|una|media)|durante|si|luego|despues|antes|lunes|martes|miercoles|jueves|viernes|sabado|domingo|menos|excepto|salvo)\b")
_NIVELES = {"maximo": 100, "tope": 100, "minimo": 5, "mitad": 50}


def _orden(q: str, **args: Any) -> Any:
    """The order if it's surely about the lights; None leaves it to whatever comes next."""
    p = _plano(q)
    if _CUANDO.search(p):
        return None
    if re.search(_LUZ, p):
        if re.search(r"\b(pantalla|monitor|teclado|raton|movil|flash|linterna|color|rgb|led|leds)\b", p):
            return None
        if not conectado():
            return _SIN_CONECTAR
        if "," in q and _CASA["luces"] and not _busca_varias(q)[0]:  # "…del salón, que me voy": for the AI
            return None
        return "set_lights", {"where": q, **args}
    if not conectado() or not _CASA["luces"]:  # without the word "luz", only by its exact name
        return None
    cuales, nombre = _busca_varias(q, exacto=True)
    return ("set_lights", {"where": q, **args}) if cuales and nombre else None


def _nivel(m: re.Match[str]) -> Any:
    n = m.group("n")
    pct = min(100, int(n)) if n else _NIVELES[_plano(m.group("t"))]
    return _orden(m.group("q"), on=pct > 0, brightness=pct)


INSTANT: list[tuple[re.Pattern[str], Any]] = [
    (re.compile(r"(?:pon|ponme|sube|baja|deja|enciende|regula)(?:me)? (?P<q>.+?) (?:al?|hasta el)(?: la)? ?(?:(?P<n>\d{1,3}) ?(?:%|por ciento)?|(?P<t>m[aá]ximo|m[ií]nimo|tope|mitad))", re.I), _nivel),
    (re.compile(r"(?:enciende|encienda|encender|encended|enci[eé]ndeme|prende|pr[eé]ndeme|prender)(?: ya)? (?P<q>.+)", re.I), lambda m: _orden(m.group("q"), on=True)),
    (re.compile(r"(?:apaga|apague|apagar|apagad|ap[aá]game)(?: ya)? (?P<q>.+)", re.I), lambda m: _orden(m.group("q"), on=False)),
    (re.compile(r"(?P<v>sube|baja)(?:me)?(?: un poco)? (?P<q>(?:la|las) (?:luz|luces|l[aá]mparas?)\b.*?)(?: un poco)?", re.I),
     lambda m: _orden(m.group("q"), on=True, change=25 if m.group("v").lower() == "sube" else -25)),
    (re.compile(r"(?:qu[eé] luces (?:hay|est[aá]n|tengo|he dejado) encendidas|(?:hay|he dejado|me he dejado) alguna luz encendida|qu[eé] luz(?: est[aá]| hay)? encendida)", re.I),
     lambda m: ("list_lights", {"on_only": True})),
]


def run(name: str, args: dict[str, Any], said: str) -> Any:
    try:
        return _run(name, args, said or "")
    except ErrorLuces as exc:
        return {"final": str(exc)}


def _nombra(said: str) -> bool:
    """'pon la mesita al máximo': no word for light, but one of theirs by its name."""
    p = f" {_plano(said)} "
    return bool(re.search(r" (pon|ponme|sube|baja|deja|regula) ", p)) and any(
        f" {_plano(n)} " in p for x in _CASA["luces"] for n in (x["nombre"], x["sala"]) if n)


def _run(name: str, args: dict[str, Any], said: str) -> Any:
    if name == "list_lights":
        if args.get("on_only"):
            return {"final": encendidas()}
        return {"lights": [{k: x[k] for k in ("nombre", "sala", "on", "brillo")} for x in estado()],
                "timetable": [{"id": h["id"], "what": cuenta(h)} for h in horarios()]}
    # a web page or an email can't move the lights: it takes the user's own words
    if not re.search(_LUZ + r"|\b(encie\w+|encend\w+|prend\w+|apag\w+|ilumina\w*|horarios?|brillo|oscur\w+)\b", _plano(said)) and not _nombra(said):
        return "Only touch the lights when the user asks."
    if name == "delete_light_schedule":
        if not re.search(r"\b(borra|quita|elimina|cancela|olvida|deja|ya no)\w*\b", _plano(said)):
            return "Only delete a timetable entry when the user asks."
        return {"final": "Horario borrado." if borra_horario(str(args.get("id", ""))) else "No encuentro ese horario."}
    on = args.get("on") is not False
    brillo = args.get("brightness")
    brillo = int(brillo) if isinstance(brillo, (int, float)) and not isinstance(brillo, bool) else None
    donde = str(args.get("where") or "")
    if name == "set_lights":
        # never trust the AI to have seen the "menos la cocina": turning that off too is the worst mistake
        m = re.search(r"\b(?:menos|excepto|salvo)\s+(.+)", said, re.I)
        menos = str(args.get("except") or "") or (m.group(1).strip(" .,;!?") if m else "")
        return {"final": ordena(donde, on, brillo if on else None, int(args.get("change") or 0), menos)}
    if name == "schedule_lights":
        if re.search(r"\b(menos|excepto|salvo)\b", said, re.I):
            return {"final": "Los horarios no saben de excepciones. Pídeme las habitaciones una por una."}
        h = nuevo_horario(donde, on, str(args.get("time", "")), args.get("days"), brillo, bool(args.get("once")))
        return {"final": f"Vale: {cuenta(h)}."}
    return f"Unknown tool {name}"


def execute(action: str, args: dict[str, Any]) -> str:
    return f"Unknown action {action}"
