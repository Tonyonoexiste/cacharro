"""Cacharro: send a Discord message in one go, in the user's own Discord app.

The AI used to do it step by step (open, look, click, type, look again), asking Gemini at every
step: slow, and it got lost. Here plain code does it with Discord's own search (Ctrl+K), and
checks in the window's title who is on screen before typing anything.
"""

from __future__ import annotations

import difflib
import json
import logging
import re
import threading
import time
from typing import Any

from ultron.server.cacharro_apps import plano

logger = logging.getLogger(__name__)

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "discord_message",
            "description": "Send a message in the user's Discord app, to a person or a channel, in one step. Always use this for "
            "Discord messages, never open_app or desktop_*. Pass the text exactly as the user said it.",
            "parameters": {
                "type": "object",
                "properties": {
                    "to": {"type": "string", "description": "Person or channel, as the user said it"},
                    "message": {"type": "string"},
                    "server": {"type": "string", "description": "The server, only for a channel"},
                },
                "required": ["to", "message"],
            },
        },
    }
]
NAMES = {"discord_message"}

_UNO = threading.Lock()  # one message at a time: they share the keyboard
_SEGURO = 0.84  # from here on, the name on screen is the one the user said


# -- what the user said ------------------------------------------------------------

_V = r"(?:(?:m[aá]nda|env[ií]a|escr[ií]be|pon)(?:le|les)?|mandar(?:le)?|enviar(?:le)?|escribir(?:le)?|d[ií](?:le|les)|decir(?:le)?)"
_MSJ = r"(?: (?:un|otro|el) (?:mensaje|mensajito|texto|privado|md)| mensaje)?"
_D = r"(?:en|por|de|a trav[eé]s de) (?:el )?discord"
_SEP = r"(?:,? (?:que (?:le )?(?:diga|ponga)(?: que)?|diciendo(?:le)?(?: que)?|y (?:dile|ponle|pon)(?: que)?|con el (?:texto|mensaje)|que)[:,]? |[:,] )"
_Q = r"(?P<en>al?|en) (?P<q>[^,:]{2,70}?)"
_T = r"[\"“«']?(?P<t>.+?)[\"”»']?"


def _re(p: str) -> re.Pattern[str]:
    return re.compile(p, re.I | re.S)


_FRASES = [
    _re(rf"{_V}{_MSJ} {_Q},? {_D}{_SEP}{_T}"),  # manda un mensaje a Ana en Discord que diga hola
    _re(rf"{_V}{_MSJ} {_D},? {_Q}{_SEP}{_T}"),  # manda un mensaje por Discord a Ana que diga hola
    _re(rf"(?:ve a discord y|{_D}),? {_V}{_MSJ} {_Q}{_SEP}{_T}"),  # en Discord, dile a Ana que hola
    _re(rf"{_V}{_MSJ} {_Q}{_SEP}{_T},? por (?:el )?discord"),  # dile a Ana que hola por Discord
]
_NO_QUE = r"(?!.*\bque\b)"  # «dile que me pase el Discord» isn't this
_SIN_TEXTO = [_re(rf"{_NO_QUE}{_V}{_MSJ} {_Q},? {_D}"), _re(rf"{_NO_QUE}{_V}{_MSJ} {_D},? {_Q}")]
_SIN_NADA = _re(rf"{_V}{_MSJ} {_D}")


def _dicho(m: re.Match[str]) -> Any:
    q = m["q"].strip()
    server = ""
    if c := re.fullmatch(r"(?:el )?(?:canal|chat)(?: de)? (.+?)(?: (?:del|de el|en el|de) (?:servidor|server)(?: de)? (.+))?", q, re.I):
        q, server = "#" + c[1], c[2] or ""
    elif c := re.fullmatch(r"(?:el )?(.+?) (?:del|de el|en el) (?:servidor|server)(?: de)? (.+)", q, re.I):
        q, server = "#" + c[1], c[2]
    elif m["en"].lower() == "en":  # «en general»
        q = "#" + q
    return "discord_message", {"to": q, "message": m["t"].strip(), "server": server}


_PENDIENTE: dict[str, Any] = {"quien": "", "ts": 0.0}  # who it's for, while it waits for the text


def _pregunta(m: re.Match[str]) -> str:
    _PENDIENTE.update(quien=m["q"].strip(), ts=time.time())
    return f"¿Qué mensaje le mando a {m['q'].strip()} por Discord?"


INSTANT = [
    *((p, _dicho) for p in _FRASES),
    *((p, _pregunta) for p in _SIN_TEXTO),
    (_SIN_NADA, lambda m: "¿A quién se lo mando por Discord, y qué le digo?"),
]


# -- names -------------------------------------------------------------------------


def suena(nombre: str) -> str:
    """How it sounds in Spanish, all together: «Bictor Master» = «victormaster»."""
    t = plano(nombre).replace(" ", "")
    for a, b in (("ph", "f"), ("ch", "x"), ("h", ""), ("v", "b"), ("ll", "y"), ("qu", "k"), ("ck", "k"), ("w", "gu"), ("z", "s")):
        t = t.replace(a, b)
    t = re.sub(r"c(?=[ei])", "s", t).replace("c", "k")
    return re.sub(r"(.)\1+", r"\1", t)


def parecido(dicho: str, real: str) -> float:
    """0..1. The start of a longer name counts too: «Gabriel» for «Gabriel Pérez»."""
    a, b = suena(dicho), suena(real)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in {suena(p) for p in re.split(r"[^\w]+", real) if p} or (len(a) >= 4 and b.startswith(a)):
        return 0.9
    return difflib.SequenceMatcher(None, a, b).ratio()


def _archivo() -> Any:
    from ultron.core.paths import get_config_dir

    return get_config_dir() / "discord-nombres.json"  # only on this PC


def _conocidos() -> dict[str, str]:
    """How the user says a name -> who it was, once they said yes."""
    try:
        return dict(json.loads(_archivo().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


def _aprende(dicho: str, lugar: str) -> None:
    try:
        _archivo().write_text(json.dumps({**_conocidos(), suena(dicho): lugar.lstrip("@")}, ensure_ascii=False), encoding="utf-8")
    except OSError:
        logger.warning("Could not save the Discord name", exc_info=True)


def _maneras(nombre: str) -> list[str]:
    """Ways to look for a name that was only heard: «Bictor Master», «bictormaster», «victormaster», «Bictor», «victor»."""
    junto, primero = plano(nombre).replace(" ", ""), nombre.split()[0]
    cambia = str.maketrans("vb", "bv")
    xs = [nombre, junto, junto.translate(cambia), primero, plano(primero).translate(cambia)]
    return [x for x in dict.fromkeys(xs) if len(x) >= 3 or x == nombre]


def _donde(titulo: str) -> tuple[str, str]:
    """The window's title -> (who or which channel, server): "(3) #general | Mi servidor - Discord"."""
    t = re.sub(r"^\(\d+\)\s*|^[•●]\s*", "", titulo).removesuffix("Discord").rstrip(" -")
    t = t.removeprefix("Discord |").strip()
    sitio, _, server = t.partition(" | ")
    return sitio.strip(), server.strip()


def _en_lista(nombres: list[str], quien: str) -> str | None:
    """The person's name as Discord writes it, among those on screen («Ana (mensaje directo)»)."""
    limpios = {
        re.sub(r"^(?:no le[ií]do|unread|\d+ menci[oó]n\w*),? *|,? *\((?:mensaje directo|direct message)[^)]*\).*$", "", n, flags=re.I).strip()
        for n in nombres
        if re.search(r"mensaje directo|direct message", n, re.I)
    }
    notas = sorted(((parecido(quien, n), n) for n in limpios if n), reverse=True)
    if not notas or notas[0][0] < _SEGURO or (len(notas) > 1 and notas[1][0] == notas[0][0]):
        return None  # nobody, or two that fit the same
    return notas[0][1]


# -- the app -----------------------------------------------------------------------


class _Fallo(Exception):
    """Said to the user as it is."""


def _hwnd() -> int | None:
    from ultron.server import desktop_control as d

    return d.app_window("discord")


def _titulo(h: int) -> str:
    import ctypes

    from ultron.server import desktop_control as d

    buf = ctypes.create_unicode_buffer(300)
    d._user32.GetWindowTextW(h, buf, 300)
    return buf.value


def _delante() -> int:
    from ultron.server import desktop_control as d

    return d._user32.GetForegroundWindow()


def _espera(cosa: Any, segundos: float, cada: float = 0.05) -> Any:
    fin = time.monotonic() + segundos
    while not (v := cosa()) and time.monotonic() < fin:
        time.sleep(cada)
    return v


def _listo(h: int | None) -> int | None:
    """Discord's real window: while it starts or updates there is a small one with no conversation."""
    return h if h and re.search(r"(^| )Discord$", _titulo(h)) and _titulo(h) != "Discord Updater" else None


def _abre() -> int:
    """Discord in front, opened if needed."""
    from ultron.server import cacharro_apps
    from ultron.server import desktop_control as d

    h = _hwnd()
    if not h:
        app = cacharro_apps.busca("discord", aproximado=False)
        if app is None:
            raise _Fallo("No encuentro Discord instalado en este ordenador.")
        cacharro_apps.abre(app)
        h = _espera(lambda: _listo(_hwnd()), 25, 0.25)
        if not h:
            raise _Fallo("Discord está tardando en abrirse. Pídemelo otra vez cuando esté abierto.")
        # just started: its title changes from "Discord" once it has loaded
        _espera(lambda: _titulo(h) != "Discord", 12, 0.2)
        time.sleep(0.8)
    if not d.focus(h) and not d.focus(h):
        raise _Fallo("Windows no me deja poner Discord delante. Ábrelo tú y pídemelo otra vez.")
    return h


def _teclea(h: int, texto: str = "", tecla: str = "") -> None:
    """Only ever into Discord: if another window came to the front, stop."""
    from ultron.server import desktop_control as d

    if _delante() != h:
        raise _Fallo("Se ha puesto otra ventana delante y he parado para no escribir donde no toca. No se ha enviado.")
    if texto:
        d.type_text(texto)
    if tecla:
        d.press(tecla)


def _nombres(h: int) -> list[str]:
    import uiautomation as auto

    from ultron.server import desktop_control as d

    try:
        with auto.UIAutomationInitializerInThread():
            return [e.name for e in d._snapshot(auto.ControlFromHandle(h), fresh=True)]
    except Exception:
        return []


def _ve_a(h: int, quien: str, server: str) -> tuple[str, str]:
    """Open that conversation with Discord's search; returns the (place, server) on screen."""
    canal = quien.startswith("#")
    nombre = quien.lstrip("#@").strip()
    aqui = _donde(_titulo(h))
    if _es(quien, server, aqui):
        return aqui
    if canal:
        buscar = [f"#{nombre} {server}".strip(), f"#{nombre}"] if server else [f"#{nombre}"]
    else:
        sabido = _conocidos().get(suena(nombre)) or _en_lista(_nombres(h), nombre)
        buscar = [f"@{x}" for x in ([sabido] if sabido else _maneras(nombre))]
    antes = _titulo(h)
    _teclea(h, tecla="ctrl+k")
    time.sleep(0.35)
    for i, x in enumerate(buscar):
        if i:
            _teclea(h, tecla="ctrl+a")  # over the one that found nobody
        _teclea(h, x)
        time.sleep(0.6)  # its results
        _teclea(h, tecla="enter")
        if _espera(lambda: _titulo(h) != antes, 1.2):
            time.sleep(0.3)
            return _donde(_titulo(h))
    _teclea(h, tecla="esc")  # close the search
    if parecido(nombre, aqui[0]) >= 0.5:  # it was already the one on screen
        return aqui
    raise _Fallo(f"No encuentro el canal {nombre} en Discord." if canal else f"No encuentro a {nombre} en Discord. Dime el nombre como sale allí.")


def _es(quien: str, server: str, sitio: tuple[str, str]) -> bool:
    """Is this conversation, without a doubt, the one the user said?"""
    lugar, serv = sitio
    if quien.startswith("#"):
        return lugar.startswith("#") and parecido(quien, lugar) >= _SEGURO and (not server or parecido(server, serv) >= 0.75)
    return lugar.startswith("@") and (_conocidos().get(suena(quien)) == lugar[1:] or parecido(quien, lugar) >= _SEGURO)


def _a_medias(h: int) -> bool:
    """Is there something the user left half-written in the message box?"""
    import uiautomation as auto
    from uiautomation import uiautomation as U

    try:
        with auto.UIAutomationInitializerInThread():
            iu = U._AutomationClient.instance().IUIAutomation
            cond = iu.CreatePropertyCondition(30003, 50004)  # the text boxes
            cajas = iu.ElementFromHandle(h).FindAll(4, cond)
            for c in (cajas.GetElement(i) for i in range(cajas.Length)):
                nombre = c.CurrentName or ""
                if not re.match(r"(enviar )?mensaje a |message ", nombre, re.I):
                    continue
                valor = plano(str(c.GetCurrentPropertyValue(30045) or ""))
                return bool(valor) and valor != plano(nombre)
    except Exception:
        logger.debug("Could not read the message box", exc_info=True)
    return False


def _escribe(h: int, texto: str, sitio: tuple[str, str]) -> str:
    if _donde(_titulo(h)) != sitio:
        raise _Fallo("La conversación de Discord ha cambiado y no he enviado nada.")
    if _a_medias(h):
        raise _Fallo(f"Tienes un mensaje a medias para {_llama(sitio)} y no quiero mezclarlos. Envíalo o bórralo y pídemelo otra vez.")
    # one line: Enter would send it half-written
    _teclea(h, " ".join(texto.split()))
    time.sleep(0.12)
    if _donde(_titulo(h)) != sitio:
        raise _Fallo("La conversación de Discord ha cambiado y no he enviado nada.")
    _teclea(h, tecla="enter")
    return f"Enviado a {_llama(sitio)}: {texto}"


def _llama(sitio: tuple[str, str]) -> str:
    lugar, serv = sitio
    return f"el canal {lugar[1:]}" + (f" de {serv}" if serv else "") if lugar.startswith("#") else lugar.lstrip("@")


def _manda(quien: str, texto: str, server: str, seguro: bool) -> Any:
    from ultron.server import desktop_control as d

    with _UNO:
        antes, h = _delante(), None
        try:
            h = _abre()
            sitio = _ve_a(h, quien, server)
            if not sitio[0].startswith(("@", "#")):
                return f"No encuentro a {quien.lstrip('#@')} en Discord. No se ha enviado nada."
            if seguro and _es(quien, server, sitio):
                return _escribe(h, texto, sitio)
            return {
                "confirm": f"En Discord me sale {_llama(sitio)}. ¿Le mando «{texto}»? Di sí o cancela.",
                "action": "enviar",
                "args": {"sitio": list(sitio), "texto": texto, "dicho": quien},
            }
        except _Fallo as e:
            return str(e)
        finally:
            if h and antes and antes != h and _delante() == h:
                d.focus(antes)  # back to the game or whatever they were doing


def run(name: str, args: dict[str, Any], said: str) -> Any:
    quien, texto = str(args.get("to") or "").strip(), str(args.get("message") or "").strip()[:1900]
    server = str(args.get("server") or "").strip()
    if not quien:
        return "Ask the user who it is for."
    if not texto:
        return "Ask the user what the message should say."
    if re.search(r"@(everyone|here)\b", texto, re.I):
        return "No mando avisos a todo el servidor."
    if "¿" in texto and not texto.endswith("?"):  # the order's last "?" was trimmed
        texto += "?"
    # Straight away only the user's own words; what the AI made up (or read somewhere) is asked first.
    dicho = f" {plano(said)} "
    pendiente = _PENDIENTE["quien"] if time.time() - _PENDIENTE["ts"] < 120 else ""
    propio = f" {plano(texto)} " in dicho and (f" {plano(quien)} " in dicho or plano(quien) == plano(pendiente) != "")
    # Discord would take "/algo" as a command
    r = _manda(quien, texto.lstrip("/"), server, propio)
    return {"final": r} if isinstance(r, str) else r


def execute(action: str, args: dict[str, Any]) -> str:
    """After the yes: only if that same conversation is still open."""
    from ultron.server import desktop_control as d

    sitio = tuple(args["sitio"])
    with _UNO:
        antes, h = _delante(), None
        try:
            h = _abre()
            r = _escribe(h, args["texto"], sitio)
            if sitio[0].startswith("@") and args.get("dicho"):
                _aprende(args["dicho"], sitio[0])
            return r
        except _Fallo as e:
            return str(e)
        finally:
            if h and antes and antes != h and _delante() == h:
                d.focus(antes)
