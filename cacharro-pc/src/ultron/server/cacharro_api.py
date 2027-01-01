"""Cacharro: the API behind the Cacharro apps (PC window and Android).

GET  /cacharro                 the PC app (sphere + tabs), this PC only
GET  /api/ping                 {"ok": true, "name": "Cacharro"}
POST /api/chat {"text"}        {"reply": "..."}
GET  /api/cacharro/estado      voice state, last exchange and colours (for the sphere)
POST /api/cacharro/escuchar    ask the PC to listen now (no wake word)
POST /api/cacharro/juego {"on"}  game mode on or off (…/juego/estado: the desktop app says how it is)
GET  /api/cacharro/memoria     what it remembers about the user; POST {"accion": "anadir"|"cambiar"|"quitar"|"vaciar", …}
GET  /api/cacharro/listas      the shopping list, the notes and the routines
POST /api/cacharro/listas {"accion": "anadir"|"cambiar"|"marcar"|"quitar"|"limpiar", …}
POST /api/cacharro/rutinas {"accion": "guardar"|"borrar", "frase", "pasos"}
GET  /api/cacharro/luces       the Legrand lights, their timetable and the sign-in state
POST /api/cacharro/luces {"accion": "conectar"|"desconectar"|"poner"|"horario"|"borrar_horario", …}
POST /api/cacharro/gesto {"que"}  show a reaction now, to see it (GET: the last one)
POST /api/cacharro/callar      stop talking on the PC (GET: when it was last asked)
POST /api/cacharro/voces {"nombre","datos": base64}  add an audio of the user's as a voice
POST /api/cacharro/voces/borrar {"voz"}
POST /api/cacharro/voces/instalar  get the natural voices' engine (GET: how it goes)
POST /api/cacharro/voz {"texto","voz"?}  MP3 of the chosen voice saying it (phone, "Probar")
GET  /api/cacharro/ajustes     settings, secrets masked
PUT  /api/cacharro/ajustes     change settings (AI provider and key, Gmail, colour, voice)
GET  /api/cacharro/desktop     what the tray app applies (colour, voice, listen request)
GET  /api/cacharro/correos     mail accounts (Gmail and Outlook) and the Outlook sign-in state
POST /api/cacharro/correos     add one: {"tipo":"google"|"outlook"} (sign in in Chrome: mail + calendar)
                               or {"tipo":"clave","correo","clave"} (any mail, with its password)
POST /api/cacharro/correos/quitar {"correo"}  remove one
GET  /api/cacharro/calendarios connected calendars (Google and Outlook) and the sign-in state
POST /api/cacharro/calendarios {"tipo":"google"|"outlook"}  connect one (Google opens this PC's browser)
POST /api/cacharro/calendarios/quitar {"tipo","cuenta"}  disconnect one
GET  /api/cacharro/imagen      the picture shown instead of the sphere (404: the sphere)
POST /api/cacharro/imagen {"datos": base64}  add one and use it: its background is removed and its
                               mouth found. The mouth can be moved with PUT ajustes "boca"
POST /api/cacharro/imagen/quitar  back to the sphere (the picture stays in the history)
POST /api/cacharro/imagen/fondo {"quitar": bool}  with or without its background
POST /api/cacharro/imagen/boca {"gemini": bool}   find its mouth again (gemini: sends it to Google)
GET  /api/cacharro/imagenes    the history, newest first
GET  /api/cacharro/imagenes/{id}/mini  a small PNG
POST /api/cacharro/imagenes/usar {"id"}    use one again
POST /api/cacharro/imagenes/borrar {"id"}  delete one for good

From another device every request needs the phone key (X-Cacharro-Token or
X-Ultron-Phone): phone_link.guard_middleware checks it, looking at the
caller's real IP, before anything here runs. On this PC a page from another
site can't drive it: a foreign Origin is refused and writes must be JSON.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from ultron import cacharro_caracter, cacharro_censura, cacharro_gestos, cacharro_voz_local
from ultron.server import cacharro_actualiza, cacharro_extras, cacharro_memoria

logger = logging.getLogger(__name__)
router = APIRouter()

APP_DIR = Path(__file__).with_name("cacharro_app")
IDLE_RESET_S = 600  # a new conversation after 10 minutes of silence
_HISTORY: list[dict[str, Any]] = []
_LAST = {"at": 0.0}
_LOCK = threading.Lock()
_LOOK_LOCK = threading.Lock()  # cacharro.json and the pictures: read, change, write
_LISTEN = {"at": 0.0}
_APAGAR = {"at": 0.0}
_CALLAR = {"at": 0.0}
_GESTO: dict[str, Any] = {"que": "", "at": 0.0}
_EXCHANGE: dict[str, Any] = {"tu": "", "cacharro": "", "at": 0.0}
_LOG: list[dict[str, Any]] = []

DEFAULTS = {"color": "#00e5ff", "acento": "#ff9a1e", "voz": "es-ES-AlvaroNeural", "fx": 0.0, "bola": True, "bola_auto": False, "bola_nombre": True,
            "imagen": 0, "imagen_id": "", "boca": [], "ojos": None, "poses": {}, "gestos": True,
            "personaje": "derecha", "personaje_tam": 0.4, "nombre": "Cacharro", "censura": None, "juego_auto": True, "caracter": {}}
# imagen: changes whenever the picture does (0 = the sphere); imagen_id: which one of the history;
# boca: [x, y, width], 0..1; ojos: [x, y, x, y] (None = not looked for yet); poses: its pictures for each moment (cacharro_imagen.poses); gestos: it reacts to what it's told; personaje: the corner of the desktop the picture leans out of
# ("derecha", "izquierda" or "" = inside the ball); personaje_tam: its height, part of the screen's
VOCES = {
    "es-ES-AlvaroNeural": "Álvaro (España)",
    "es-ES-ElviraNeural": "Elvira (España)",
    "es-ES-XimenaNeural": "Ximena (España)",
    # Cacharro: the free service has only those 3 Spain voices; these are them in another tone.
    "es-ES-AlvaroNeural@grave": "Álvaro (España) · más grave",
    "es-ES-AlvaroNeural@tranquila": "Álvaro (España) · tranquilo",
    "es-ES-AlvaroNeural@rapida": "Álvaro (España) · rápido",
    "es-ES-ElviraNeural@grave": "Elvira (España) · más grave",
    "es-ES-ElviraNeural@aguda": "Elvira (España) · más aguda",
    "es-ES-ElviraNeural@tranquila": "Elvira (España) · tranquila",
    "es-ES-XimenaNeural@grave": "Ximena (España) · más grave",
    "es-ES-XimenaNeural@aguda": "Ximena (España) · más aguda",
    "es-ES-XimenaNeural@rapida": "Ximena (España) · rápida",
    "es-MX-JorgeNeural": "Jorge (México)",
    "es-MX-DaliaNeural": "Dalia (México)",
    "es-AR-TomasNeural": "Tomás (Argentina)",
    "es-CO-GonzaloNeural": "Gonzalo (Colombia)",
}


def voces() -> dict[str, str]:
    """The free voices, then the user's Azure Spain voices (if they added a key)."""
    from ultron import ultron_voice

    az = {k: f"{v} (España, Azure)" for k, v in sorted(ultron_voice.azure_voces().items(), key=lambda x: x[1])}
    return {**cacharro_voz_local.voces(), **VOCES, **az}


PROVEEDORES = {"gemini": "GEMINI_API_KEY", "nvidia": "NVIDIA_API_KEY"}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _home() -> Path:
    from ultron.core.paths import get_config_dir

    return get_config_dir()


# -- stored settings ----------------------------------------------------------------


def look() -> dict[str, Any]:
    """Colour, voice and robot effect (cacharro.json, shared by PC and phone)."""
    try:
        d = json.loads((_home() / "cacharro.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return {**DEFAULTS, **{k: v for k, v in d.items() if k in DEFAULTS}}


def poner_nombre(n: str) -> str:
    """The name it answers to; ValueError if it isn't a good one."""
    from ultron import cacharro_nombre

    n = cacharro_nombre.limpiar(n)
    with _LOOK_LOCK:
        _save_look({**look(), "nombre": n})
    return n


def _save_look(d: dict[str, Any]) -> None:
    p = _home() / "cacharro.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=1), encoding="utf-8")


def _keys_file() -> Path:
    return _home() / "cloud-keys.env"


def _read_keys() -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        for line in _keys_file().read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


def _write_keys(changes: dict[str, str]) -> None:
    """Update cloud-keys.env in place (comments and other keys kept) and this process."""
    p = _keys_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        lines = p.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        lines = []
    left = dict(changes)
    for i, line in enumerate(lines):
        k = line.split("=", 1)[0].strip()
        if "=" in line and not line.lstrip().startswith("#") and k in left:
            lines[i] = f"{k}={left.pop(k)}"
    lines += [f"{k}={v}" for k, v in left.items()]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    for k, v in changes.items():
        if v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)


def _value(name: str) -> str:
    return os.environ.get(name) or _read_keys().get(name, "")


def _hint(secret: str) -> str:
    return f"…{secret[-4:]}" if secret else ""


def _is_local(request: Request) -> bool:
    from ultron import phone_link

    client = request.client.host if request.client else ""
    return phone_link.is_local(request.headers) and client in ("127.0.0.1", "::1", "testclient")


def _addresses() -> list[dict[str, str]]:
    port = os.environ.get("ULTRON_API_PORT", "8765")
    out = []
    try:
        ip = subprocess.run(
            ["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=4,
            creationflags=NOWIN,
        ).stdout.split()
        out += [{"dir": f"{i}:{port}", "tipo": "Tailscale (desde cualquier sitio)"} for i in ip[:1]]
    except Exception:
        pass
    try:
        for i in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not i.startswith(("127.", "169.254.", "100.")):
                out.append({"dir": f"{i}:{port}", "tipo": "wifi de casa"})
    except OSError:
        pass
    return out


# -- guards ------------------------------------------------------------------------------


def _guard(request: Request, json_body: bool = False) -> None:
    from ultron.server.ultron_brain import _ALLOWED_ORIGINS

    origin = request.headers.get("origin")
    if origin is not None and origin not in _ALLOWED_ORIGINS and not _own_origin(request, origin):
        raise HTTPException(status_code=403, detail="Origin not allowed")
    if json_body and not request.headers.get("content-type", "").lower().startswith(
        "application/json"
    ):
        raise HTTPException(status_code=415, detail="JSON required")


def _own_origin(request: Request, origin: str) -> bool:
    """The Cacharro window itself (http://127.0.0.1:PORT/cacharro) sends its own origin."""
    host = request.headers.get("host", "")
    return _is_local(request) and origin in (f"http://{host}",)


# -- the PC app ----------------------------------------------------------------------------


@router.get("/cacharro", include_in_schema=False)
def app_page(request: Request) -> FileResponse:
    _guard(request)
    return FileResponse(APP_DIR / "index.html", headers={"Cache-Control": "no-store"})


@router.get("/api/ping")
def ping(request: Request) -> dict[str, Any]:
    _guard(request)
    return {"ok": True, "name": "Cacharro"}


# -- conversation ---------------------------------------------------------------------------


class _Chat(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)


def registrar(quien: str, tu: str, cacharro: str) -> None:
    """Remember an exchange (voice, phone or text) for the sphere's subtitles and the chat tab."""
    from ultron.cacharro_censura import tapa

    tu, cacharro = tapa((tu or "").strip()), tapa((cacharro or "").strip())
    if not (tu or cacharro):
        return
    now = time.time()
    _EXCHANGE.update(tu=tu, cacharro=cacharro, at=now)
    _LOG.append({"de": quien, "tu": tu, "cacharro": cacharro, "at": now})
    del _LOG[:-60]


def reacciona() -> bool:
    lk = look()
    return bool(lk["gestos"] and lk["imagen"])


def gesto(que: str) -> None:
    """React: the character shows it for a few seconds (the sphere has no face: nothing)."""
    if que in cacharro_gestos.GESTOS and reacciona():
        _GESTO.update(que=que, at=time.time())


class _Gesto(BaseModel):
    que: str = Field(max_length=12)


@router.post("/api/cacharro/gesto")
def probar_gesto(req: _Gesto, request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    if req.que not in cacharro_gestos.GESTOS:
        raise HTTPException(400, "Esa reacción no existe.")
    if not look()["imagen"]:
        raise HTTPException(400, "Las reacciones salen en la cara de un personaje. Pon primero una imagen.")
    _GESTO.update(que=req.que, at=time.time())
    return _GESTO


@router.get("/api/cacharro/gesto")
def ver_gesto(request: Request) -> dict[str, Any]:
    _guard(request)
    return _GESTO


@router.post("/api/chat")
def chat(req: _Chat, request: Request) -> dict[str, str]:
    _guard(request, json_body=True)
    from ultron.server import assistant_tools
    from ultron.server.ultron_brain import reply

    quien = "pc" if _is_local(request) else "movil"
    with _LOCK:  # one request at a time keeps the history in order
        if time.time() - _LAST["at"] > IDLE_RESET_S:
            _HISTORY.clear()
        _HISTORY.append({"role": "user", "content": req.text.strip()})
        try:
            text, _pending = reply("texto", _HISTORY[-12:])
        except Exception:
            logger.exception("Cacharro text request failed")
            _HISTORY.pop()
            return {"reply": "Perdona, ahora mismo no consigo pensar. Inténtalo otra vez."}
        text = (text or "").strip() or "Hecho."
        _HISTORY.append({"role": "assistant", "content": text})
        _LAST["at"] = time.time()
    assistant_tools.remember_said(text)
    registrar(quien, req.text, text)
    logger.info("%s %s -> %s", "📱" if quien == "movil" else "⌨️", req.text[:80], text[:80])
    return {"reply": text}


@router.get("/api/cacharro/estado")
def estado(request: Request) -> dict[str, Any]:
    _guard(request)
    from ultron.server import sentinel_mode

    lk, pres = look(), sentinel_mode.presence()
    return {
        "estado": pres.get("state", "idle"),
        "ultimo": dict(_EXCHANGE),
        "color": lk["color"],
        "acento": lk["acento"],
        "imagen": lk["imagen"],
        "boca": lk["boca"],
        "ojos": lk["ojos"] or [],
        "poses": lk["poses"],
        "pregunta": pres.get("pregunta", False),
        "gesto": _GESTO,
        "nombre": lk["nombre"],
        "juego": cacharro_extras.JUEGO,
        "actualizacion": cacharro_actualiza.ESTADO if _is_local(request) else None,
        "version": int((APP_DIR / "index.html").stat().st_mtime),  # the open window reloads when it changes
    }


@router.get("/api/cacharro/historial")
def historial(request: Request) -> dict[str, Any]:
    _guard(request)
    return {"mensajes": _LOG[-40:]}


@router.post("/api/cacharro/escuchar")
def escuchar(request: Request) -> dict[str, bool]:
    _guard(request, json_body=True)
    _LISTEN["at"] = time.time()
    return {"ok": True}


@router.post("/api/cacharro/callar")
def callar(request: Request) -> dict[str, bool]:
    _guard(request, json_body=True)
    _CALLAR["at"] = time.time()
    return {"ok": True}


@router.get("/api/cacharro/callar")
def callar_at(request: Request) -> dict[str, float]:
    _guard(request)
    return _CALLAR


class _Voz(BaseModel):
    texto: str = Field(min_length=1, max_length=4000)
    voz: str | None = None


@router.post("/api/cacharro/voz")
def voz(req: _Voz, request: Request) -> Response:
    """The PC's voice as MP3: the phone speaks with it, and the settings let you hear each one."""
    _guard(request, json_body=True)
    from ultron import ultron_voice

    lk = look()
    if req.voz and req.voz not in voces():
        raise HTTPException(400, "Voz desconocida")
    if not re.search(r"\w", ultron_voice.hablable(req.texto)):
        raise HTTPException(400, "No hay nada que decir")
    if req.voz and cacharro_voz_local.es_local(req.voz):  # "Probar": wait for the engine
        if not cacharro_voz_local.espera(240):
            raise HTTPException(503, "La voz natural no ha podido arrancar. ¿Hay un juego usando la tarjeta gráfica?")
    try:
        audio, sr = ultron_voice.synth(req.texto, req.voz or lk["voz"], float(lk["fx"]))
        return Response(ultron_voice.wav_bytes(audio, sr, "MP3"), media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
    except Exception as exc:
        logger.warning("Voice for the phone failed: %s", exc)
        raise HTTPException(503, "La voz no está disponible ahora mismo") from exc


class _VozNueva(BaseModel):
    nombre: str = Field(min_length=1, max_length=60)
    datos: str = Field(min_length=100, max_length=70_000_000)  # base64, ~50 MB


class _VozId(BaseModel):
    voz: str = Field(max_length=40)


@router.post("/api/cacharro/voces")
def voz_nueva(req: _VozNueva, request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    if not cacharro_voz_local.instalado():
        raise HTTPException(400, "Primero instala las voces naturales.")
    try:
        return {"voz": cacharro_voz_local.anadir(req.nombre, base64.b64decode(req.datos.partition(",")[2] or req.datos))}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/api/cacharro/voces/borrar")
def voz_borrar(req: _VozId, request: Request) -> dict[str, bool]:
    _guard(request, json_body=True)
    try:
        cacharro_voz_local.borrar(req.voz)
    except KeyError as exc:
        raise HTTPException(404, "Esa voz ya no está") from exc
    with _LOOK_LOCK:
        lk = look()
        if lk["voz"] == req.voz:
            lk["voz"] = DEFAULTS["voz"]
            _save_look(lk)
    return {"ok": True}


@router.post("/api/cacharro/voces/instalar")
def voz_instalar(request: Request) -> dict[str, str]:
    _guard(request, json_body=True)
    if not _is_local(request):
        raise HTTPException(403, "Solo se puede instalar desde el propio ordenador.")
    try:
        cacharro_voz_local.instalar()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return cacharro_voz_local.ESTADO


@router.get("/api/cacharro/voces/instalar")
def voz_instalando(request: Request) -> dict[str, str]:
    _guard(request)
    return cacharro_voz_local.ESTADO


@router.post("/api/cacharro/apagar")
def apagar(request: Request) -> dict[str, bool]:
    """Turn Cacharro off on this PC (window, floating ball, voice and server). From this PC
    only: from the phone it couldn't be switched back on."""
    _guard(request, json_body=True)
    if not _is_local(request):
        raise HTTPException(403, "Solo se puede apagar desde el propio ordenador.")
    _APAGAR["at"] = time.time()
    return {"ok": True}


@router.get("/api/cacharro/actualizacion")
def actualizacion(request: Request) -> dict[str, Any]:
    """This copy's version, and GitHub's (asked now)."""
    _guard(request)
    try:
        cacharro_actualiza.mira()
    except Exception as exc:
        raise HTTPException(502, "No he podido mirarlo. Comprueba internet.") from exc
    return {**cacharro_actualiza.ESTADO, "tengo": cacharro_actualiza.version()}


@router.post("/api/cacharro/actualizar")
def actualizar(request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    if not _is_local(request):
        raise HTTPException(403, "Solo se puede actualizar desde el propio ordenador.")
    try:
        cacharro_actualiza.empieza()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return cacharro_actualiza.ESTADO


@router.get("/api/cacharro/desktop")
def desktop(request: Request) -> dict[str, Any]:
    _guard(request)
    lk = look()
    if lk["imagen_id"] and lk["ojos"] is None:  # a picture from before: find its eyes, once
        threading.Thread(target=_busca_ojos, daemon=True).start()
    return {**lk, "gesto": _GESTO, "escuchar_at": _LISTEN["at"], "apagar_at": _APAGAR["at"], "juego": cacharro_extras.JUEGO}


# -- game mode, lists and routines ---------------------------------------------------------------


class _Juego(BaseModel):
    on: bool


class _JuegoEstado(BaseModel):
    activo: bool
    nombre: str = Field("", max_length=80)


@router.post("/api/cacharro/juego")
def juego(req: _Juego, request: Request) -> dict[str, str]:
    _guard(request, json_body=True)
    return {"dice": cacharro_extras.modo_juego(req.on)}


@router.post("/api/cacharro/juego/estado")
def juego_estado(req: _JuegoEstado, request: Request) -> dict[str, bool]:
    _guard(request, json_body=True)
    if not _is_local(request):
        raise HTTPException(403, "Solo desde el propio ordenador.")
    cacharro_extras.JUEGO.update(activo=req.activo, nombre=req.nombre)
    return {"ok": True}


class _Lista(BaseModel):
    accion: str = Field(pattern="^(anadir|cambiar|marcar|quitar|limpiar)$")
    lista: str = Field("compra", pattern="^(compra|notas)$")
    texto: str = Field("", max_length=1000)
    id: int = 0
    hecho: bool = True


class _Rutina(BaseModel):
    accion: str = Field(pattern="^(guardar|borrar)$")
    frase: str = Field(max_length=100)
    antes: str = Field("", max_length=100)  # the phrase it had, when editing one
    pasos: list[str] = Field([], max_length=10)


@router.get("/api/cacharro/listas")
def listas(request: Request) -> dict[str, Any]:
    _guard(request)
    return {"compra": cacharro_extras.lista("compra"), "notas": cacharro_extras.lista("notas"), "rutinas": cacharro_extras.rutinas()}


@router.post("/api/cacharro/listas")
def cambiar_lista(req: _Lista, request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    if req.accion == "anadir":
        cosas = cacharro_extras.separa(req.texto) if req.lista == "compra" else [req.texto]
        try:
            cacharro_extras.anade(req.lista, cosas)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    elif req.accion == "cambiar":
        try:
            cacharro_extras.cambia(req.id, req.texto)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    elif req.accion == "marcar":
        cacharro_extras.marca(req.id, req.hecho)
    elif req.accion == "quitar":
        cacharro_extras.quita(req.id)
    else:
        cacharro_extras.vacia(req.lista, solo_hechas=True)
    return listas(request)


@router.post("/api/cacharro/rutinas")
def cambiar_rutina(req: _Rutina, request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    if req.accion == "borrar":
        cacharro_extras.borra_rutina(req.frase)
    else:
        try:
            cacharro_extras.guarda_rutina(req.frase, req.pasos, req.antes)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    return listas(request)


# -- the memory -----------------------------------------------------------------------------------


class _Recuerdo(BaseModel):
    accion: str = Field(pattern="^(anadir|cambiar|quitar|vaciar)$")
    texto: str = Field("", max_length=300)
    id: int = 0


@router.get("/api/cacharro/memoria")
def memoria(request: Request) -> dict[str, Any]:
    _guard(request)
    return {"memoria": cacharro_memoria.todo()}


@router.post("/api/cacharro/memoria")
def cambiar_memoria(req: _Recuerdo, request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    if req.accion in ("anadir", "cambiar"):
        try:
            if req.accion == "cambiar":
                cacharro_memoria.cambia(req.id, req.texto)
            else:
                cacharro_memoria.guarda(req.texto)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    elif req.accion == "quitar":
        cacharro_memoria.quita(req.id)
    else:
        cacharro_memoria.vacia()
    return memoria(request)


# -- the Legrand lights ---------------------------------------------------------------------------


class _Luces(BaseModel):
    accion: str = Field(pattern="^(conectar|desconectar|poner|horario|borrar_horario)$")
    client_id: str = Field("", max_length=100)
    client_secret: str = Field("", max_length=100)
    id: str = Field("", max_length=60)  # a light or a timetable entry
    donde: str = Field("", max_length=80)
    on: bool = True
    brillo: int | None = Field(None, ge=1, le=100)
    hora: str = Field("", max_length=20)
    dias: list[int] = Field([], max_length=7)


@router.get("/api/cacharro/luces")
def ver_luces(request: Request) -> dict[str, Any]:
    _guard(request)
    from ultron.server import cacharro_luces as luces
    from ultron.server import inicio_sesion

    pend = inicio_sesion.estado()
    d: dict[str, Any] = {
        "ids": bool(_value("LEGRAND_CLIENT_ID") and _value("LEGRAND_CLIENT_SECRET")),
        "conectado": luces.conectado(), "luces": [], "error": "",
        "horarios": [{"id": h["id"], "texto": luces.cuenta(h)} for h in luces.horarios()],
        "conexion": pend if pend.get("tipo") == "legrand" else {},
        "vuelta": f"http://localhost:{inicio_sesion.LEGRAND_PORT}/",
    }
    if d["conectado"]:
        try:
            d["luces"] = [{k: x[k] for k in ("id", "nombre", "sala", "on", "brillo", "regula", "responde")} for x in luces.estado()]
        except luces.ErrorLuces as exc:
            d["error"] = str(exc)
    return d


@router.post("/api/cacharro/luces")
def cambiar_luces(req: _Luces, request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    from ultron.server import cacharro_luces as luces
    from ultron.server import inicio_sesion

    try:
        if req.accion == "conectar":
            if not _is_local(request):
                raise HTTPException(403, "Las luces se conectan desde el propio ordenador.")
            nuevas = {"LEGRAND_CLIENT_ID": req.client_id.strip(), "LEGRAND_CLIENT_SECRET": req.client_secret.strip()}
            nuevas = {k: v for k, v in nuevas.items() if v}
            if any(not re.fullmatch(r"[\w-]{10,100}", v) for v in nuevas.values()):
                raise HTTPException(400, "Esa clave no parece correcta. Cópiala entera de la página de Netatmo.")
            if nuevas:
                _write_keys(nuevas)
            inicio_sesion.legrand()
        elif req.accion == "desconectar":
            luces.desconectar()
        elif req.accion == "poner":
            una = [x for x in luces.estado() if x["id"] == req.id]
            if not una:
                raise HTTPException(404, "Esa luz ya no está.")
            luces.pon(una, req.on, req.brillo)
        elif req.accion == "horario":
            luces.nuevo_horario(req.donde, req.on, req.hora, req.dias, req.brillo)
        else:
            luces.borra_horario(req.id)
    except (luces.ErrorLuces, RuntimeError) as exc:
        raise HTTPException(400, str(exc)) from None
    except OSError:
        raise HTTPException(400, "No puedo abrir la conexión: otro programa usa el puerto 8767.") from None
    return ver_luces(request) if req.accion != "poner" else {"ok": True}


# -- the user's picture instead of the sphere ---------------------------------------------------


class _Imagen(BaseModel):
    datos: str = Field(..., min_length=20, max_length=28_000_000)  # about 20 MB


def _bytes(datos: str) -> bytes:
    try:
        return base64.b64decode(datos.split(",", 1)[-1])
    except ValueError as exc:
        raise HTTPException(400, "No puedo leer esa imagen") from exc


@router.get("/api/cacharro/imagen")
def imagen(request: Request) -> FileResponse:
    _guard(request)
    from ultron import cacharro_imagen

    if not look()["imagen"] or not cacharro_imagen.ruta().exists():
        raise HTTPException(404, "No hay ninguna imagen")
    return FileResponse(cacharro_imagen.ruta(), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/api/cacharro/imagen")
def poner_imagen(req: _Imagen, request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    from ultron import cacharro_imagen

    raw = _bytes(req.datos)
    with _LOOK_LOCK:
        _rescatar()
        try:
            ident, _d = cacharro_imagen.anadir(raw)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return _usar(ident)


def _rescatar() -> None:
    """The picture set before there was a history goes into it."""
    from ultron import cacharro_imagen

    lk = look()
    if lk["imagen"] and not lk["imagen_id"] and cacharro_imagen.ruta().exists():
        lk["imagen_id"] = cacharro_imagen.rescatar(lk["imagen"], lk["boca"])
        _save_look(lk)


def _busca_ojos() -> None:
    from ultron import cacharro_imagen

    with _LOOK_LOCK:
        lk = look()
        if lk["imagen_id"] and lk["ojos"] is None:
            try:
                ojos = cacharro_imagen.ojos(lk["imagen_id"])
            except Exception:
                logger.warning("Couldn't look for the character's eyes", exc_info=True)
                ojos = []
            _save_look({**lk, "ojos": ojos})


def _imagen_estado() -> dict[str, Any]:
    from ultron import cacharro_imagen

    lk = look()
    out = {"imagen": lk["imagen"], "id": lk["imagen_id"], "boca": lk["boca"], "ojos": lk["ojos"] or [], "poses": lk["poses"], "historial": cacharro_imagen.historial()}
    if lk["imagen_id"]:
        try:
            d = cacharro_imagen.datos(lk["imagen_id"])
            out |= {"sin_fondo": d["sin_fondo"], "recortable": d["recortable"]}
        except ValueError:
            pass
    return out


def _usar(ident: str) -> dict[str, Any]:
    from ultron import cacharro_imagen

    d = cacharro_imagen.usar(ident)
    # always a new number, so every app fetches the picture again
    _save_look({**look(), "imagen": time.time_ns() // 1_000_000, "imagen_id": ident, "boca": d["boca"], "ojos": cacharro_imagen.ojos(ident), "poses": cacharro_imagen.poses(ident)})
    return _imagen_estado()


def _con_imagen(fn) -> dict[str, Any]:  # noqa: ANN001
    """Change the picture in use with fn(id), and show it."""
    with _LOOK_LOCK:
        _rescatar()
        ident = look()["imagen_id"]
        if not ident:
            raise HTTPException(400, "Primero pon una imagen")
        try:
            fn(ident)
            return _usar(ident)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc


class _Fondo(BaseModel):
    quitar: bool


class _BuscaBoca(BaseModel):
    gemini: bool = False


class _ImagenId(BaseModel):
    id: str = Field(..., max_length=20)


@router.post("/api/cacharro/imagen/quitar")
def quitar_imagen(request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    with _LOOK_LOCK:
        _rescatar()
        _save_look({**look(), "imagen": 0, "imagen_id": "", "boca": [], "ojos": None, "poses": {}})
        return _imagen_estado()


@router.post("/api/cacharro/imagen/fondo")
def fondo_imagen(req: _Fondo, request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    from ultron import cacharro_imagen

    return _con_imagen(lambda i: cacharro_imagen.fondo(i, req.quitar))


@router.post("/api/cacharro/imagen/boca")
def boca_imagen(req: _BuscaBoca, request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    from ultron import cacharro_imagen

    return _con_imagen(lambda i: cacharro_imagen.boca_auto(i, req.gemini))


class _Pose(BaseModel):
    momento: str = Field(..., max_length=12)
    id: str = Field("", max_length=20)  # one of the history…
    datos: str = Field("", max_length=28_000_000)  # …or a new one; neither = take it away


@router.post("/api/cacharro/imagen/pose")
def pose_imagen(req: _Pose, request: Request) -> dict[str, Any]:
    """The picture the character changes to at that moment."""
    _guard(request, json_body=True)
    from ultron import cacharro_imagen

    if req.momento not in cacharro_imagen.MOMENTOS:
        raise HTTPException(400, "Ese momento no existe.")
    raw = _bytes(req.datos) if req.datos else b""
    with _LOOK_LOCK:
        _rescatar()
        ident = look()["imagen_id"]
        if not ident:
            raise HTTPException(400, "Primero pon una imagen")
        try:
            otra = cacharro_imagen.anadir(raw)[0] if raw else req.id
            cacharro_imagen.poner_pose(ident, req.momento, otra)
            _save_look({**look(), "poses": cacharro_imagen.poses(ident)})
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return _imagen_estado()


@router.get("/api/cacharro/imagenes")
def imagenes(request: Request) -> dict[str, Any]:
    _guard(request)
    with _LOOK_LOCK:
        _rescatar()
        return _imagen_estado()


@router.get("/api/cacharro/imagenes/{ident}/mini")
def mini_imagen(ident: str, request: Request) -> Response:
    _guard(request)
    from ultron import cacharro_imagen

    try:
        return Response(cacharro_imagen.miniatura(ident), media_type="image/png", headers={"Cache-Control": "no-store"})
    except (ValueError, OSError) as exc:
        raise HTTPException(404, "Esa imagen ya no está") from exc


@router.get("/api/cacharro/imagenes/{ident}/entera")
def imagen_entera(ident: str, request: Request) -> FileResponse:
    _guard(request)
    from ultron import cacharro_imagen

    try:
        p = cacharro_imagen.archivo(ident)
    except ValueError as exc:
        raise HTTPException(404, "Esa imagen ya no está") from exc
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/api/cacharro/imagenes/usar")
def usar_imagen(req: _ImagenId, request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    with _LOOK_LOCK:
        _rescatar()
        try:
            return _usar(req.id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc


@router.post("/api/cacharro/imagenes/borrar")
def borrar_imagen(req: _ImagenId, request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    from ultron import cacharro_imagen

    with _LOOK_LOCK:
        _rescatar()
        try:
            cacharro_imagen.borrar(req.id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if look()["imagen_id"] == req.id:  # it was the one showing: back to the sphere
            _save_look({**look(), "imagen": 0, "imagen_id": "", "boca": [], "ojos": None, "poses": {}})
            cacharro_imagen.ruta().unlink(missing_ok=True)
        elif look()["imagen_id"]:  # it may have been one of its moments
            _save_look({**look(), "poses": cacharro_imagen.poses(look()["imagen_id"])})
        return _imagen_estado()


# -- settings ---------------------------------------------------------------------------------


@router.get("/api/cacharro/ajustes")
def ajustes(request: Request) -> dict[str, Any]:
    _guard(request)
    prov = os.environ.get("ULTRON_PROVIDER", "gemini").strip().lower() or "gemini"
    out: dict[str, Any] = {
        **look(),
        "caracter": cacharro_caracter.leer(),
        "voces": voces(),
        "natural": {"instalado": cacharro_voz_local.instalado(), "grafica": cacharro_voz_local.grafica() >= 7500,
                    **cacharro_voz_local.ESTADO},
        "voces_mias": cacharro_voz_local.mias(),
        "censura": ", ".join(cacharro_censura.DEFECTO if look().get("censura") is None else look()["censura"]),
        "azure": _hint(_value("AZURE_SPEECH_KEY")),
        "azure_region": _value("AZURE_SPEECH_REGION") or "westeurope",
        "proveedor": prov if prov in PROVEEDORES else "gemini",
        "claves": {p: _hint(_value(v)) for p, v in PROVEEDORES.items()},
        "cuentas": _cuentas(),
        "outlook_id": bool(_value("OUTLOOK_CLIENT_ID")),
        "google_id": bool(_value("GOOGLE_CLIENT_ID") and _value("GOOGLE_CLIENT_SECRET")),
        "calendarios": _calendarios(),
        "telegram": _hint(_value("TELEGRAM_BOT_TOKEN")),
        "local": _is_local(request),
    }
    if out["local"]:  # the phone key is shown on this PC only
        from ultron import phone_link

        out["movil"] = {"clave": phone_link.ensure_paired(), "direcciones": _addresses()}
    return out


class _Caracter(BaseModel):  # its personality (cacharro_caracter)
    como: str = Field("", max_length=2000)
    gusta: str = Field("", max_length=2000)
    no_gusta: str = Field("", max_length=2000)


class _Ajustes(BaseModel):
    proveedor: str | None = None
    clave_gemini: str | None = Field(None, max_length=300)
    clave_nvidia: str | None = Field(None, max_length=300)
    gmail: str | None = Field(None, max_length=200)
    gmail_clave: str | None = Field(None, max_length=100)
    telegram: str | None = Field(None, max_length=200)
    azure_clave: str | None = Field(None, max_length=200)
    azure_region: str | None = Field(None, max_length=40)
    outlook_id: str | None = Field(None, max_length=80)
    google_id: str | None = Field(None, max_length=200)
    google_secreto: str | None = Field(None, max_length=100)
    color: str | None = None
    acento: str | None = None
    voz: str | None = None
    fx: float | None = Field(None, ge=0, le=2)
    bola: bool | None = None
    bola_auto: bool | None = None  # the ball only while you talk to Cacharro
    bola_nombre: bool | None = None  # "CACHARRO" under the floating ball
    boca: list[float] | None = Field(None, max_length=3)  # the picture's mouth; [] = none
    personaje: str | None = Field(None, pattern="^(derecha|izquierda|)$")
    personaje_tam: float | None = Field(None, ge=0.15, le=0.8)
    gestos: bool | None = None
    juego_auto: bool | None = None  # game mode by itself when a game opens
    censura: str | None = Field(None, max_length=5000)  # words it never says, with commas
    nombre: str | None = Field(None, max_length=60)  # what you call it; "" = Cacharro again
    caracter: _Caracter | None = None


@router.put("/api/cacharro/ajustes")
def guardar_ajustes(req: _Ajustes, request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    keys: dict[str, str] = {}
    if req.proveedor is not None:
        if req.proveedor not in PROVEEDORES:
            raise HTTPException(400, "Proveedor desconocido")
        keys["ULTRON_PROVIDER"] = req.proveedor
    for campo, var in (("clave_gemini", "GEMINI_API_KEY"), ("clave_nvidia", "NVIDIA_API_KEY")):
        v = getattr(req, campo)
        if v and v.strip():  # empty = keep the stored one
            keys[var] = v.strip()
    if req.gmail is not None:
        g = req.gmail.strip()
        if g and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", g):
            raise HTTPException(400, "Ese correo no es válido")
        keys["GMAIL_ADDRESS"] = g
    if req.gmail_clave and req.gmail_clave.strip():
        keys["GMAIL_APP_PASSWORD"] = req.gmail_clave.replace(" ", "").strip()
    if req.outlook_id and req.outlook_id.strip():
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", req.outlook_id.strip()):
            raise HTTPException(400, "El ID de aplicación de Microsoft tiene 36 caracteres (xxxxxxxx-xxxx-…)")
        keys["OUTLOOK_CLIENT_ID"] = req.outlook_id.strip()
    if req.google_id and req.google_id.strip():
        if not re.fullmatch(r"[\w-]+\.apps\.googleusercontent\.com", req.google_id.strip()):
            raise HTTPException(400, "El ID de cliente de Google termina en .apps.googleusercontent.com")
        keys["GOOGLE_CLIENT_ID"] = req.google_id.strip()
    if req.google_secreto and req.google_secreto.strip():
        keys["GOOGLE_CLIENT_SECRET"] = req.google_secreto.strip()
    if req.telegram and req.telegram.strip():
        keys["TELEGRAM_BOT_TOKEN"] = req.telegram.strip()
    if req.azure_region and req.azure_region.strip():
        if not re.fullmatch(r"[a-z0-9]+", req.azure_region.strip().lower()):
            raise HTTPException(400, "Región de Azure no válida (por ejemplo: westeurope)")
        keys["AZURE_SPEECH_REGION"] = req.azure_region.strip().lower()
    if req.azure_clave and req.azure_clave.strip():
        keys["AZURE_SPEECH_KEY"] = req.azure_clave.strip()
    if req.nombre is not None:
        try:
            poner_nombre(req.nombre)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    if req.caracter is not None:
        try:
            cacharro_caracter.poner(**req.caracter.model_dump())
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    if keys:
        _write_keys(keys)
    with _LOOK_LOCK:  # two quick changes at once must not undo each other
        lk = look()
        for campo in ("color", "acento"):
            v = getattr(req, campo)
            if v is not None:
                if not _HEX.match(v):
                    raise HTTPException(400, "Color no válido")
                lk[campo] = v.lower()
        if req.voz is not None:
            if keys.get("AZURE_SPEECH_KEY") or keys.get("AZURE_SPEECH_REGION"):
                from ultron import ultron_voice

                ultron_voice.azure_voces(force=True)
            if req.voz not in voces():
                raise HTTPException(400, "Voz desconocida")
            lk["voz"] = req.voz
        if req.censura is not None:
            lk["censura"] = cacharro_censura.lista(req.censura)
        if req.fx is not None:
            lk["fx"] = round(req.fx, 2)
        if req.bola is not None:
            lk["bola"] = req.bola
        if req.bola_auto is not None:
            lk["bola_auto"] = req.bola_auto
        if req.gestos is not None:
            lk["gestos"] = req.gestos
        if req.juego_auto is not None:
            lk["juego_auto"] = req.juego_auto
        if req.bola_nombre is not None:
            lk["bola_nombre"] = req.bola_nombre
        if req.personaje is not None:
            lk["personaje"] = req.personaje
        if req.personaje_tam is not None:
            lk["personaje_tam"] = round(req.personaje_tam, 2)
        if req.boca is not None:
            if req.boca and not (len(req.boca) == 3 and all(0 <= v <= 1 for v in req.boca) and req.boca[2] >= 0.02):
                raise HTTPException(400, "Posición de la boca no válida")
            lk["boca"] = [round(v, 4) for v in req.boca]
            if lk["imagen_id"]:
                from ultron import cacharro_imagen

                try:
                    cacharro_imagen.poner_boca(lk["imagen_id"], lk["boca"])
                except ValueError:
                    pass
        _save_look(lk)
    return ajustes(request)


# -- mail accounts --------------------------------------------------------------------------


def _cuentas() -> list[dict[str, str]]:
    from ultron.server import correo

    return correo.listar()


@router.get("/api/cacharro/correos")
def correos(request: Request) -> dict[str, Any]:
    _guard(request)
    from ultron.server import correo

    return {
        "cuentas": correo.listar(),
        "outlook_id": bool(_value("OUTLOOK_CLIENT_ID")),
        "google_id": bool(_value("GOOGLE_CLIENT_ID") and _value("GOOGLE_CLIENT_SECRET")),
        "outlook": correo.outlook_estado(),
        "calendarios": _calendarios(),
    }


class _Cuenta(BaseModel):
    tipo: str = "gmail"
    correo: str | None = Field(None, max_length=200)
    clave: str | None = Field(None, max_length=200)


@router.post("/api/cacharro/correos")
def anadir_correo(req: _Cuenta, request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    from ultron.server import correo

    for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "OUTLOOK_CLIENT_ID"):
        if _value(k):
            os.environ[k] = _value(k)
    try:
        if req.tipo == "outlook":
            correo.outlook_empezar()
        elif req.tipo == "google":
            correo.google_empezar()
        elif req.tipo in ("clave", "gmail"):  # "gmail": what the phone app sends
            correo.anadir(req.correo or "", req.clave or "")
        else:
            raise HTTPException(400, "Tipo de correo desconocido")
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc)) from None
    return correos(request)


class _Quitar(BaseModel):
    correo: str = Field(..., max_length=200)


@router.post("/api/cacharro/correos/quitar")
def quitar_correo(req: _Quitar, request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    from ultron.server import correo

    try:
        correo.quitar(req.correo)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return correos(request)


# -- calendars -------------------------------------------------------------------------------


def _calendarios() -> list[dict[str, str]]:
    from ultron.server import calendario

    return calendario.listar()


@router.get("/api/cacharro/calendarios")
def calendarios(request: Request) -> dict[str, Any]:
    _guard(request)
    from ultron.server import calendario

    return {
        "calendarios": calendario.listar(),
        "google_id": bool(_value("GOOGLE_CLIENT_ID") and _value("GOOGLE_CLIENT_SECRET")),
        "outlook_id": bool(_value("OUTLOOK_CLIENT_ID")),
        "conexion": calendario.estado_conexion(),
    }


class _Calendario(BaseModel):
    tipo: str


@router.post("/api/cacharro/calendarios")
def conectar_calendario(req: _Calendario, request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    from ultron.server import calendario

    for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "OUTLOOK_CLIENT_ID"):
        if _value(k):
            os.environ[k] = _value(k)
    try:
        if req.tipo == "google":
            calendario.google_empezar()
        elif req.tipo == "outlook":
            calendario.outlook_empezar()
        else:
            raise HTTPException(400, "Tipo de calendario desconocido")
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from None
    return calendarios(request)


class _QuitarCal(BaseModel):
    tipo: str
    cuenta: str = Field(..., max_length=200)


@router.post("/api/cacharro/calendarios/quitar")
def quitar_calendario(req: _QuitarCal, request: Request) -> dict[str, Any]:
    _guard(request, json_body=True)
    from ultron.server import calendario

    try:
        calendario.quitar(req.tipo, req.cuenta)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return calendarios(request)
