"""Cacharro: the simple orders, done inside the PC without asking the AI.

The time (also in other cities), the date, sums, the battery, a timer, and the windows: move one
to the other screen, open something there, minimise, maximise, bring it forward…

entiende() only reads the words (the desktop app uses it too, to know that an order is already
complete and stop waiting); resuelve() answers. Whatever isn't clear returns None: it's for the AI.
Same interface as pc_control for its one tool, window_control, so the AI can use it as well.
"""

from __future__ import annotations

import ctypes
import logging
import re
import subprocess
import sys
import threading
import time
import unicodedata
from contextlib import contextmanager
from ctypes import wintypes
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger(__name__)
_S = {"type": "string"}
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "window_control",
            "description": "Move or arrange a window of the user's PC at once: put it on another screen (it opens the app or a "
            "well-known website there if it isn't open), half of the screen, minimise, maximise, restore, bring forward.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["move", "open", "left_half", "right_half", "minimize", "maximize", "restore", "focus", "show_desktop"]},
                    "app": {**_S, "description": "The app's name; empty = the window in use"},
                    "screen": {"type": "string", "enum": ["", "principal", "segunda", "otra", "izquierda", "derecha"]},
                },
                "required": ["action"],
            },
        },
    }
]
NAMES = {"window_control"}

# -- the words ---------------------------------------------------------------------------------


def _llano(t: str) -> str:
    """Lower case, no accents or punctuation: «¿Qué hora es?» -> «que hora es»."""
    t = unicodedata.normalize("NFD", t.lower().replace("++", " plus plus"))
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in t if unicodedata.category(c) != "Mn")))


# «¿puedes abrir…?», «quiero que abras…», «me abres…» -> «abre…»
_VERBOS = {
    f: imp
    for imp, formas in {
        "abre": "abrir abras abres", "pon": "poner pongas pones", "mueve": "mover muevas mueves", "pasa": "pasar pases pasas",
        "lleva": "llevar lleves llevas", "manda": "mandar mandes mandas", "sube": "subir subas subes", "baja": "bajar bajes bajas",
        "quita": "quitar quites quitas", "cierra": "cerrar cierres cierras", "minimiza": "minimizar minimices minimizas",
        "maximiza": "maximizar maximices maximizas", "di": "decir digas dices", "apaga": "apagar apagues apagas",
        "enciende": "encender enciendas enciendes", "apunta": "apuntar apuntes apuntas", "busca": "buscar busques buscas",
        "calcula": "calcular calcules calculas", "para": "parar pares paras", "pausa": "pausar pauses pausas",
        "silencia": "silenciar silencies silencias", "cambia": "cambiar cambies cambias", "muestra": "mostrar muestres muestras",
        "enseña": "enseñar enseñes enseñas", "trae": "traer traigas traes", "avisa": "avisar avises avisas",
        "inicia": "iniciar inicies inicias", "reproduce": "reproducir reproduzcas reproduces", "coloca": "colocar coloques colocas",
        "restaura": "restaurar restaures restauras", "bloquea": "bloquear bloquees bloqueas",
    }.items()
    for f in formas.split()
}  # fmt: skip
_VERBO = re.compile(r"(?P<me>(?:me|nos) )?(?P<v>" + "|".join(sorted(_VERBOS, key=len, reverse=True)) + r")(?P<c>me|nos|lo|la|los|las|melo|mela)?\b", re.I)
_ANTES = re.compile(
    r"^\W*(?:(?:oye|ey|eh|hey|vale|venga|anda|bueno|pues|a ver|mira|por favor|porfa(?:vor)?)\b[\s,.:]*"
    r"|(?:me |nos )?(?:puedes|podr[ií]as|quieres|te importa(?:r[ií]a)?)\s+(?=\w)"
    r"|(?:quiero|necesito|me gustar[ií]a|haz el favor de|quisiera)(?: que)?\s+(?=\w))",
    re.I,
)
_DESPUES = re.compile(r"[\s,.]*\b(?:por favor|porfa(?:vor|s)?|porfis|gracias|anda|venga|t[ií]o|vale|ahora(?: mismo)?|ya|r[aá]pido|cuando puedas|si puedes)\W*$", re.I)


def directo(texto: str) -> str:
    """The order without the courtesies, as an order: «¿me puedes abrir Discord, porfa?» -> «abre Discord»."""
    t = texto.strip(" ¿?¡!.,")
    # its name heard wrong, on its own: «¿Se acarro? ¿Qué hora es?»
    if m := re.match(r"(?!no\b|nunca\b)\w+(?: \w+)?[?.!]\s*[¿¡]?(?=\w)", t, re.I):
        t = t[m.end() :]
    for patron in (_ANTES, _DESPUES):
        while (corto := patron.sub("", t, count=1).strip(" ¿?¡!.,")) and corto != t:
            t = corto
    if m := _VERBO.match(t):
        cola = m["c"] or (m["me"] or "").strip()
        t = _VERBOS[m["v"].lower()] + cola.lower() + t[m.end() :]
    return t


_NUM = {
    n: i
    for i, n in enumerate(
        "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis diecisiete dieciocho diecinueve veinte".split()
    )
} | {"un": 1, "una": 1, "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "cien": 100, "mil": 1000}  # fmt: skip
_N = r"(?:\d+|" + "|".join(sorted(_NUM, key=len, reverse=True)) + ")"
_CIUDADES = {
    "espana": "Europe/Madrid", "madrid": "Europe/Madrid", "barcelona": "Europe/Madrid", "canarias": "Atlantic/Canary",
    "londres": "Europe/London", "inglaterra": "Europe/London", "reino unido": "Europe/London", "portugal": "Europe/Lisbon", "lisboa": "Europe/Lisbon",
    "francia": "Europe/Paris", "paris": "Europe/Paris", "italia": "Europe/Rome", "roma": "Europe/Rome", "alemania": "Europe/Berlin", "berlin": "Europe/Berlin",
    "rusia": "Europe/Moscow", "moscu": "Europe/Moscow", "turquia": "Europe/Istanbul", "marruecos": "Africa/Casablanca", "dubai": "Asia/Dubai",
    "india": "Asia/Kolkata", "china": "Asia/Shanghai", "pekin": "Asia/Shanghai", "japon": "Asia/Tokyo", "tokio": "Asia/Tokyo", "corea": "Asia/Seoul",
    "corea del sur": "Asia/Seoul", "seul": "Asia/Seoul", "sidney": "Australia/Sydney", "sydney": "Australia/Sydney", "nueva york": "America/New_York",
    "miami": "America/New_York", "los angeles": "America/Los_Angeles", "california": "America/Los_Angeles", "chicago": "America/Chicago",
    "mexico": "America/Mexico_City", "colombia": "America/Bogota", "peru": "America/Lima", "venezuela": "America/Caracas", "chile": "America/Santiago",
    "argentina": "America/Argentina/Buenos_Aires", "buenos aires": "America/Argentina/Buenos_Aires", "ecuador": "America/Guayaquil",
}  # fmt: skip
_AHORA = r"(?: (?:ahora|ahora mismo|ya|aqui|hoy))?"
_DIME = r"(?:(?:sabes|dime|di|dame|mira|cuentame) )?"
_HORA = re.compile(rf"{_DIME}(?:(?:que|la) hora(?: es| tenemos| tienes| son| marca el reloj)?|que horas son){_AHORA}(?: en (?P<c>[a-z ]{{3,20}}?))?{_AHORA}")
_FECHA = re.compile(
    rf"{_DIME}(?:a )?(?:(?:en )?que (?:dia|fecha)(?: de la semana| del mes)?(?: es| era| fue| sera| estamos| tenemos| cae)?|que estamos|la fecha)(?: de)?(?: (?P<d>hoy|manana|pasado manana|ayer))?"
)
_BATERIA = re.compile(rf"{_DIME}(?:cuant[oa](?: \w+)? bateria(?: me)? (?:queda|tengo|tiene|hay)|como (?:va|esta|voy) (?:la|de) bateria|(?:el )?(?:nivel|porcentaje) de (?:la )?bateria)(?: (?:al|en el|el|del|este) (?:pc|ordenador|portatil))?")
_AVISO = re.compile(
    rf"(?:(?:pon|ponme|activa|inicia|crea|hazme|programa) )?(?:un |una |el |la )?(?:temporizador|cuenta atras|alarma|aviso|timer) (?:de|en|dentro de|para dentro de|a) (?P<n>{_N}) (?P<u>segundos?|minutos?|horas?)(?P<m> y medi[oa])?"
    rf"|(?:avisame|despiertame) (?:en|dentro de) (?P<n2>{_N}) (?P<u2>segundos?|minutos?|horas?)(?P<m2> y medi[oa])?"
)

# the screen: «en la segunda pantalla», «a la otra pantalla», «al monitor de la izquierda»
_PANTALLA = re.compile(
    r"\b(?:(?:en|a|al|hacia|para|sobre) )?(?:(?:la|el|mi|l) )?(?:"
    r"(?P<a>segund[ao]|otr[ao]|primera?|principal|secundari[ao]|izquierd[ao]|derech[ao]) (?:pantalla|monitor)"
    r"|(?:pantalla|monitor) (?:(?:numero|de la|de mi|del|de) )?(?P<b>dos|2|uno|1|principal|secundari[ao]|segund[ao]|izquierd[ao]|derech[ao]|otr[ao]|al lado))\b"
)
_CUAL = {
    "segund": "segunda", "secund": "segunda", "dos": "segunda", "2": "segunda", "otr": "otra", "al lado": "otra",
    "prim": "principal", "princ": "principal", "uno": "principal", "1": "principal", "izq": "izquierda", "der": "derecha",
}  # fmt: skip
_ESTA = r"(?:esto|eso|esta|la|esta ventana|la ventana|esa ventana|la ventana actual|lo que (?:tengo|hay) (?:abierto|delante)|esta aplicacion|este programa|este juego|el juego|este video|el video)"
_PONER = r"(?:pon(?:te|me)?|mueve(?:me)?|pasa(?:me)?|lleva(?:te|me)?|manda(?:me)?|coloca(?:me)?|arrastra|envia|trae(?:me)?|cambia|saca(?:me)?|tira|muestra(?:me)?|ensena(?:me)?)"
_ABRIR = r"(?:abre(?:me)?|lanza|inicia|arranca|ejecuta)"
_LO = r"(?:pon|mueve|pasa|lleva|manda|coloca|arrastra|envia|trae|cambia|saca|tira)(?:me|te)?l[oa]"
_NAVEGADOR = {"chrome": "chrome", "google chrome": "chrome", "edge": "msedge", "microsoft edge": "msedge", "firefox": "firefox", "brave": "brave"}


def _que(t: str) -> str | None:
    """The app's name; "" for the window in use; None when it's something else ("X y Y")."""
    t = re.sub(r"^(?:(?:la |el )?(?:ventana|pestana|programa|aplicacion|app|juego) (?:de(?:l| la)? )?)(?=\w)", "", t.strip())
    if not t or re.fullmatch(_ESTA, t):
        return ""
    return None if re.search(r"\b(?:y|que|cuando|luego|despues)\b", t) or len(t.split()) > 6 else t


def _ventana(t: str) -> dict[str, str] | None:
    def orden(action: str, dicho: str, **mas: str) -> dict[str, str] | None:
        app = _que(dicho)
        return None if app is None else {"action": action, "app": app, **mas}

    if m := re.fullmatch(rf"(?:en (?P<n>[a-z ]+?),? {_ABRIR} (?P<w>.+)|{_ABRIR} (?P<w2>.+) (?:en|con) (?P<n2>[a-z ]+))", t):
        nav = _NAVEGADOR.get(m["n"] or m["n2"])
        if nav and "pantalla" not in t:
            return orden("open", m["w"] or m["w2"], browser=nav)
    pantallas = list(_PANTALLA.finditer(t))
    if len(pantallas) == 1:
        m = pantallas[0]
        cual = next(v for k, v in _CUAL.items() if (m["a"] or m["b"]).startswith(k))
        resto = " ".join((t[: m.start()] + " " + t[m.end() :]).split())
        if re.fullmatch(_LO, resto) or re.fullmatch(_PONER, resto):
            return {"action": "move", "app": "", "screen": cual}
        if q := re.fullmatch(rf"{_ABRIR} (.+)", resto):
            return orden("open", q[1], screen=cual) if _que(q[1]) else None
        if q := re.fullmatch(rf"{_PONER} (.+)", resto):
            return orden("move", q[1], screen=cual)
        return None
    if pantallas:
        return None
    if re.fullmatch(r"minimiza(?:me|lo)? todo|minimiza(?:me)? todas(?: las ventanas)?|(?:muestra|ensena|ve|vete|vamos|pon|abre)(?:me)?(?: a| al)? ?(?:el )?escritorio", t):
        return {"action": "show_desktop", "app": ""}
    for action, verbo in (("minimize", "minimiza|esconde|oculta"), ("maximize", "maximiza|agranda"), ("restore", "restaura")):
        if q := re.fullmatch(rf"(?:{verbo})(?:me)?(?:l[oa])?(?: (.+))?", t):
            return orden(action, q[1] or "")
    if q := re.fullmatch(rf"{_PONER[:-1]}|{_LO})(?: (.+?))? (?:en|a) (?:pantalla completa|grande)", t):
        return orden("maximize", q[1] or "")
    if q := re.fullmatch(rf"(?:{_PONER}|{_LO})(?: (.+?))? (?:a|en) la (?:mitad )?(izquierda|derecha)(?: de la pantalla)?", t):
        return orden("left_half" if q[2] == "izquierda" else "right_half", q[1] or "")
    if q := re.fullmatch(rf"{_PONER} (.+?) (?:delante|al frente|en primer plano|encima)", t):
        return orden("focus", q[1])
    if q := re.fullmatch(r"(?:cambia|cambiate|ve|vete|vuelve|pasa|pasate) a (.+)", t):
        return orden("focus", q[1]) if _que(q[1]) else None
    return None


_OPERA = (("dividido entre", "/"), ("dividido por", "/"), ("multiplicado por", "*"), ("entre", "/"), ("mas", "+"), ("menos", "-"), ("por", "*"), ("x", "*"))


def _cuenta(texto: str) -> str | None:
    """«cuánto es 25 por 4 más 10», «calcula el 20% de 150» -> "25*4+10"."""
    t = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    m = re.match(r"\W*(?:(?:dime|di|sabes) )?(?:cuanto (?:es|son|da|hace)|calcula(?:me)?)\s+", t)
    if not m:
        return None
    t = t[m.end() :].strip(" ?.!")
    if not re.search(r"\d", t) and not re.search(rf"\b{_N}\b", t):
        return None
    t = re.sub(r"\b[a-z]+\b", lambda p: str(_NUM.get(p[0], p[0])), t)
    t = re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", "", t).replace(",", ".").replace("×", "*").replace("÷", "/")
    if p := re.fullmatch(r"(?:el )?(\d+(?:\.\d+)?) ?(?:%|por ?ciento|por 100) de (\d+(?:\.\d+)?)", t):
        return f"{p[1]}*{p[2]}/100"
    for palabra, signo in _OPERA:
        t = re.sub(rf"(?<![a-z]){palabra}(?![a-z])", signo, t)
    t = t.replace(" ", "")
    return t if len(t) < 60 and re.fullmatch(r"\d+(?:\.\d+)?(?:[-+*/]\d+(?:\.\d+)?){1,8}", t) else None


def entiende(texto: str) -> tuple[str, Any] | None:
    """What it asks for, only from the words; None if it isn't one of these orders."""
    t = _llano(directo(texto))
    if not t or len(t) > 120:
        return None
    if m := _HORA.fullmatch(t):
        return "hora", (m["c"] or "").strip()
    if (m := _FECHA.fullmatch(t)) and t not in ("que dia", "en que dia"):
        return "fecha", m["d"] or "hoy"
    if _BATERIA.fullmatch(t):
        return "bateria", None
    if m := _AVISO.fullmatch(t):
        n, u, y = m["n"] or m["n2"], m["u"] or m["u2"], m["m"] or m["m2"]
        return "aviso", ((int(n) if n.isdigit() else _NUM[n]), u.rstrip("s"), bool(y))
    if c := _cuenta(directo(texto)):
        return "cuenta", c
    if v := _ventana(t):
        return "ventana", v
    return None


_FIJAS = re.compile(
    r"(?:sube|baja)(?: un poco)?(?: el)? volumen|(?:mas|menos) volumen|(?:pon|sube|baja)(?: el)? (?:volumen|brillo) al? \d{1,3}(?: por ciento)?"
    r"|silencio|silencia|mutea|(?:pausa|para|quita)(?: la musica| la cancion| el video)?|siguiente(?: cancion)?|(?:pasa|salta) (?:de |la )?cancion"
    r"|(?:pon|quita|activa|desactiva)(?: el)? modo juego|bloquea (?:el|mi) (?:pc|ordenador)"
)


def completa(texto: str) -> int:
    """Is this order already whole, so there's nothing more to wait for? 2 = it can't be anything
    else, 1 = it ends in a name («abre Discord»), 0 = keep listening."""
    t = _llano(directo(texto))
    if _FIJAS.fullmatch(t):
        return 2
    if q := entiende(texto):
        # «cuánto es 5 más 3» may go on, and so may «minimiza…»
        return 0 if q[0] == "cuenta" or t in ("minimiza", "maximiza", "restaura", "esconde", "oculta") else 1 if q[0] == "ventana" and q[1]["app"] else 2
    if (m := re.fullmatch(rf"{_ABRIR} (.+)", t)) and len(m[1].split()) <= 3:
        return 0 if re.search(r"(?:^|\s)(?:el|la|los|las|un|una|mi|mis|de|del|en|a|y|con|que|por|para|al|app|aplicacion|programa|juego)$", m[1]) else 1
    return 0


# -- the answers -------------------------------------------------------------------------------

_DIAS = "lunes martes miércoles jueves viernes sábado domingo".split()
_MESES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()


def _di_hora(t: datetime, donde: str = "") -> str:
    dicho = f"{'es la' if t.hour == 1 else 'son las'} {t:%H:%M}."
    return f"En {donde} {dicho}" if donde else dicho.capitalize()


def _hora(ciudad: str) -> str | None:
    if not ciudad or ciudad in ("casa", "mi casa", "este momento"):
        return _di_hora(datetime.now())
    if ciudad not in _CIUDADES:
        return None
    from zoneinfo import ZoneInfo

    try:
        return _di_hora(datetime.now(ZoneInfo(_CIUDADES[ciudad])), _BONITO.get(ciudad, ciudad.title()))
    except Exception:  # no time zone data on this PC
        return None


_BONITO = {"espana": "España", "paris": "París", "berlin": "Berlín", "moscu": "Moscú", "turquia": "Turquía", "pekin": "Pekín", "japon": "Japón",
           "corea del sur": "Corea del Sur", "seul": "Seúl", "los angeles": "Los Ángeles", "mexico": "México", "peru": "Perú", "reino unido": "Reino Unido"}  # fmt: skip


def _fecha(cual: str) -> str:
    t = datetime.now() + timedelta(days={"manana": 1, "pasado manana": 2, "ayer": -1}.get(cual, 0))
    cuando = {"manana": "Mañana es", "pasado manana": "Pasado mañana es", "ayer": "Ayer fue"}.get(cual, "Hoy es")
    return f"{cuando} {_DIAS[t.weekday()]}, {t.day} de {_MESES[t.month - 1]} de {t.year}."


def _bateria() -> str:
    import psutil

    b = psutil.sensors_battery()
    if b is None:
        return "Este ordenador no tiene batería: va siempre enchufado."
    return f"Queda un {round(b.percent)} % de batería{' y está enchufado' if b.power_plugged else ''}."


def _resultado(c: str) -> str:
    try:
        x = eval(c, {"__builtins__": {}})  # noqa: S307 -- only digits and + - * / (see _cuenta)
    except ZeroDivisionError:
        return "No se puede dividir entre cero."
    n = f"{round(x, 4):,.4f}".rstrip("0").rstrip(".")
    return f"Son {n.replace(',', ' ').replace('.', ',').replace(' ', '.')}."


def _aviso(n: int, unidad: str, media: bool) -> str | None:
    from ultron.server import assistant_tools

    minutos = {"segundo": 1 / 60, "minuto": 1, "hora": 60}[unidad] * (n + 0.5 * media)
    if not 0 < minutos <= 1440:
        return None
    cuanto = f"{'una' if n == 1 and unidad == 'hora' else 'un' if n == 1 else n} {unidad}{'s' * (n != 1)}{' y medi' + ('a' if unidad == 'hora' else 'o') if media else ''}"
    assistant_tools.pon_aviso(datetime.now() + timedelta(minutes=minutos), f"ya {'ha' if n == 1 else 'han'} pasado {cuanto}")
    return f"Vale, te aviso en {cuanto}."


def resuelve(texto: str, ventanas: bool = True) -> str | tuple[str, dict[str, Any]] | None:
    """The answer, a tool to run, or None (it's for the AI)."""
    q = entiende(texto)
    if q is None:
        return None
    tipo, x = q
    if tipo == "hora":
        return _hora(x)
    if tipo == "fecha":
        return _fecha(x)
    if tipo == "bateria":
        return _bateria()
    if tipo == "cuenta":
        return _resultado(x)
    if tipo == "aviso":
        return _aviso(*x)
    return ("window_control", x) if ventanas and sys.platform == "win32" and _se_puede(x) else None


def _se_puede(x: dict[str, str]) -> bool:
    """Only what is surely a program or a known page: «pon la luz a la derecha» isn't."""
    app = x["app"]
    if not app:
        return x["action"] != "open"
    if x.get("browser"):
        return bool(_web(app))
    from ultron.server import pc_control

    return pc_control.conoce(app) or bool(_de(app)) or (x["action"] in ("open", "move") and bool(_web(app)))


def _web(que: str) -> str | None:
    from ultron.server import cacharro_apps

    return cacharro_apps.web(que)


# -- the windows -------------------------------------------------------------------------------


class _Info(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("mon", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


if sys.platform == "win32":
    _u = ctypes.WinDLL("user32", use_last_error=True)
    _dwm = ctypes.WinDLL("dwmapi")
    _H = wintypes.HWND
    for _f, _r, _a in (
        (_u.GetForegroundWindow, _H, []), (_u.MonitorFromWindow, wintypes.HMONITOR, [_H, wintypes.DWORD]), (_u.GetMonitorInfoW, wintypes.BOOL, [wintypes.HMONITOR, ctypes.c_void_p]),
        (_u.IsIconic, wintypes.BOOL, [_H]), (_u.IsZoomed, wintypes.BOOL, [_H]), (_u.IsWindow, wintypes.BOOL, [_H]), (_u.IsWindowVisible, wintypes.BOOL, [_H]),
        (_u.ShowWindowAsync, wintypes.BOOL, [_H, ctypes.c_int]), (_u.GetWindowRect, wintypes.BOOL, [_H, ctypes.c_void_p]), (_u.GetWindowLongW, ctypes.c_long, [_H, ctypes.c_int]),
        (_u.SetWindowPos, wintypes.BOOL, [_H, _H, *[ctypes.c_int] * 4, wintypes.UINT]), (_u.GetWindowTextW, ctypes.c_int, [_H, wintypes.LPWSTR, ctypes.c_int]),
        (_u.GetWindowThreadProcessId, wintypes.DWORD, [_H, ctypes.c_void_p]), (_u.FindWindowW, _H, [wintypes.LPCWSTR, wintypes.LPCWSTR]),
        (_u.PostMessageW, wintypes.BOOL, [_H, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]), (_u.SetThreadDpiAwarenessContext, ctypes.c_void_p, [ctypes.c_void_p]),
        (_dwm.DwmGetWindowAttribute, ctypes.c_long, [_H, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]),
    ):  # fmt: skip
        _f.restype, _f.argtypes = _r, _a


@contextmanager
def _pixeles():
    """Real pixels on every screen, whatever the zoom of each."""
    antes = _u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    try:
        yield
    finally:
        if antes:
            _u.SetThreadDpiAwarenessContext(ctypes.c_void_p(antes))


def _rect(r: wintypes.RECT) -> tuple[int, int, int, int]:
    return r.left, r.top, r.right, r.bottom


def _pantallas() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    cb = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.c_void_p, wintypes.LPARAM)

    def cada(h: int, _dc: int, _r: int, _p: int) -> bool:
        i = _Info(cb=ctypes.sizeof(_Info))
        _u.GetMonitorInfoW(h, ctypes.byref(i))
        out.append({"h": h, "mon": _rect(i.mon), "work": _rect(i.work), "principal": bool(i.flags & 1)})
        return True

    fn = cb(cada)
    _u.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.c_void_p, cb, wintypes.LPARAM]
    _u.EnumDisplayMonitors(None, None, fn, 0)
    return out


def elige(pantallas: list[dict[str, Any]], cual: str, ahora: Any = None) -> dict[str, Any] | None:
    """The screen they mean; None if there is no such one."""
    if len(pantallas) < 2:
        return None
    if cual in ("izquierda", "derecha"):
        return (min if cual == "izquierda" else max)(pantallas, key=lambda p: p["mon"][0])
    if cual == "principal":
        return next(p for p in pantallas if p["principal"])
    if cual == "otra":
        return next(p for p in pantallas if p["h"] != ahora)
    return next(p for p in pantallas if not p["principal"])


def encaja(r: tuple, de: tuple, a: tuple) -> tuple[int, int, int, int]:
    """The same place and size on the other screen, never bigger than it. (x, y, width, height)"""
    ancho, alto = min(r[2] - r[0], a[2] - a[0]), min(r[3] - r[1], a[3] - a[1])

    def sitio(k: int, tam: int) -> int:
        libre_de, libre_a = (de[k + 2] - de[k]) - (r[k + 2] - r[k]), (a[k + 2] - a[k]) - tam
        parte = min(1.0, max(0.0, (r[k] - de[k]) / libre_de)) if libre_de > 0 else 0.5
        return a[k] + round(libre_a * parte)

    return sitio(0, ancho), sitio(1, alto), ancho, alto


def _abiertas() -> list[tuple[int, str, int]]:
    """(window, title, process) of the normal windows, the one on top first; minimised ones too."""
    out: list[tuple[int, str, int]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cada(h: int, _l: int) -> bool:
        if not _u.IsWindowVisible(h) or _u.GetWindowLongW(h, -20) & 0x80:  # tool windows: no
            return True
        titulo = ctypes.create_unicode_buffer(256)
        oculta = wintypes.DWORD()
        _dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(oculta), 4)  # Store apps asleep say they are visible
        if _u.GetWindowTextW(h, titulo, 256) and not oculta.value and titulo.value != "Program Manager":
            pid = wintypes.DWORD()
            _u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            out.append((h, titulo.value, pid.value))
        return True

    _u.EnumWindows(cada, 0)
    return out


def _exe(pid: int, vistos: dict[int, tuple[str, str]]) -> tuple[str, str]:
    import psutil

    if pid not in vistos:
        nombre = ruta = ""
        try:
            p = psutil.Process(pid)
            nombre = p.name().lower().removesuffix(".exe")
            ruta = p.exe().lower()
        except (psutil.Error, OSError):  # a protected game still shows its name
            pass
        vistos[pid] = nombre, ruta
    return vistos[pid]


def _de(app: str) -> list[int]:
    """The open windows of that program, the one on top first."""
    from ultron.server import cacharro_apps, desktop_control, pc_control

    exes, junto, paquete = pc_control.busca_exes(app)
    a = cacharro_apps.busca(app, aproximado=False)
    titulos = {cacharro_apps.limpia(app), *([cacharro_apps.plano(a.nombre)] if a else [])}
    vistos: dict[int, tuple[str, str]] = {}
    out = []
    for h, titulo, pid in _abiertas():
        exe, ruta = _exe(pid, vistos)
        suya = exe in exes or (len(junto) >= 4 and junto in exe) or (paquete and paquete[0] in ruta and paquete[1] in ruta)
        if (suya or cacharro_apps.plano(titulo) in titulos) and not desktop_control._ours(h):
            out.append(h)
    return out


def _nombre(app: str) -> str:
    from ultron.server import cacharro_apps

    a = cacharro_apps.busca(app, aproximado=False) if app else None
    return a.nombre if a else app.capitalize() if app else "la ventana"


def _espera(cumple: Any, segundos: float = 0.8) -> bool:
    fin = time.monotonic() + segundos
    while not (ok := bool(cumple())) and time.monotonic() < fin:
        time.sleep(0.03)
    return ok


def _coloca(h: int, x: int, y: int, ancho: int, alto: int) -> bool:
    # no focus taken from a game in front; asynchronous, so a hung program can't hang us
    return bool(_u.SetWindowPos(h, None, x, y, ancho, alto, 0x4000 | 0x0010))


def _normal(h: int) -> bool:
    """Its normal size, without taking the focus. True if it was maximised (also if minimised on top of that)."""
    grande = False
    for _ in range(2):
        if _u.IsZoomed(h):
            grande = True
        elif not _u.IsIconic(h):
            break
        antes = bool(_u.IsIconic(h))
        _u.ShowWindowAsync(h, 4)
        _espera(lambda antes=antes: not _u.IsIconic(h) if antes else not _u.IsZoomed(h))
    return grande


def _lleva(h: int, cual: str) -> str:
    """Take a window to a screen. "" when it is there; otherwise, what went wrong."""
    from ultron.server.desktop_control import focus

    with _pixeles():
        ps = _pantallas()
        ahora = _u.MonitorFromWindow(h, 2)
        a = elige(ps, cual, ahora)
        if a is None:
            return "Solo veo una pantalla conectada."
        de = next(p for p in ps if p["h"] == ahora)
        delante = _u.GetForegroundWindow()
        if a["h"] == ahora and not _u.IsIconic(h):
            return ""
        grande = _normal(h)
        ahora = _u.MonitorFromWindow(h, 2)  # it may come back on another one
        de = next((p for p in ps if p["h"] == ahora), de)
        r = wintypes.RECT()
        _u.GetWindowRect(h, ctypes.byref(r))
        completa = not grande and _rect(r) == de["mon"]
        m = a["mon"]
        destino = (m[0], m[1], m[2] - m[0], m[3] - m[1]) if completa else encaja(_rect(r), de["work"], a["work"])
        ctypes.set_last_error(0)
        if not _coloca(h, *destino):
            return "Windows no me deja moverla: se abrió como administrador." if ctypes.get_last_error() == 5 else "No he podido moverla."
        ok = _espera(lambda: _u.MonitorFromWindow(h, 2) == a["h"])
        if ok and not completa:  # screens with another zoom: the program resizes itself on arrival
            time.sleep(0.05)
            _coloca(h, *destino)
        if grande:
            _u.ShowWindowAsync(h, 3)
            _espera(lambda: _u.IsZoomed(h))
            if delante and delante != h:
                focus(delante)  # maximising takes the focus: give it back
        return "" if ok else "No se ha dejado mover."


def _mitad(h: int, izquierda: bool) -> str:
    with _pixeles():
        ahora = _u.MonitorFromWindow(h, 2)
        _normal(h)
        x0, y0, x1, y1 = next(p for p in _pantallas() if p["h"] == ahora)["work"]
        r, v = wintypes.RECT(), wintypes.RECT()
        _u.GetWindowRect(h, ctypes.byref(r))
        if _dwm.DwmGetWindowAttribute(h, 9, ctypes.byref(v), ctypes.sizeof(v)):
            v = r
        i, d, b = v.left - r.left, r.right - v.right, r.bottom - v.bottom  # Windows' invisible borders
        if not all(0 <= x <= 20 for x in (i, d, b)):  # still moving: Windows answers with the old place
            i = d = b = 7
        medio = (x0 + x1) // 2
        a, z = (x0, medio) if izquierda else (medio, x1)
        sitio = a - i, y0, z - a + i + d, y1 - y0 + b
        if not _coloca(h, *sitio):
            return "Windows no me deja moverla."
        time.sleep(0.05)
        _coloca(h, *sitio)  # again: on a screen with another zoom the program resizes itself
        time.sleep(0.05)
        _u.GetWindowRect(h, ctypes.byref(r))
        if abs(r.left - sitio[0]) > 30 or abs(r.right - r.left - sitio[2]) > 30:
            # its invisible border touches the next screen and Windows stretches some old programs: without it
            _coloca(h, a, y0, z - a, y1 - y0)
        return ""


def _ruta_navegador(exe: str = "") -> str | None:
    """Where the browser is: the one asked for, or the user's usual one."""
    import winreg

    try:
        if exe:
            for raiz in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    return winreg.QueryValue(raiz, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{exe}.exe").strip('"') or None
                except OSError:
                    continue
            return None
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice") as k:
            prog = winreg.QueryValueEx(k, "ProgId")[0]
        orden = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, rf"{prog}\shell\open\command")
        m = re.match(r'"([^"]+\.exe)"', orden)
        return m[1] if m else None
    except OSError:
        return None


def _vigila(nuevas: Any, cual: str, segundos: float = 25) -> threading.Event:
    """Take each new window to its screen as it shows up (a splash first, then the real one)."""
    lista = threading.Event()

    def hilo() -> None:
        hechas: set[int] = set()
        fin = time.monotonic() + segundos
        while time.monotonic() < fin:
            try:
                for h in nuevas():
                    if h not in hechas:
                        hechas.add(h)
                        if not _lleva(h, cual):
                            lista.set()
            except Exception:
                logger.warning("Could not place the new window", exc_info=True)
            time.sleep(0.25)

    threading.Thread(target=hilo, daemon=True, name="cacharro-ventana").start()
    return lista


def _abre_en(app: str, cual: str, navegador: str, said: str) -> str:
    """Open a program or a known page, on that screen if there is one."""
    from pathlib import Path

    from ultron.server import pc_control

    nombre = _nombre(app)
    if cual and len(_pantallas()) < 2:
        return "Solo veo una pantalla conectada."
    if not navegador and pc_control.conoce(app):
        dicho = pc_control.run("open_app", {"name": app}, said)
        if not cual or not dicho.startswith("Abierto"):
            return dicho

        def nuevas() -> list[int]:
            return _de(app)[:1]
    else:
        url, ruta = _web(app), _ruta_navegador(navegador)
        if not url or not ruta:
            return f"No encuentro {'ese navegador' if url else nombre}."
        exe, vistos = Path(ruta).stem.lower(), {}
        antes = {h for h, _t, _p in _abiertas()}
        subprocess.Popen([ruta, *(["--new-window"] if cual else []), url])  # noqa: S603 -- a fixed list of pages
        if not cual:
            return f"Abierto: {nombre}."

        def nuevas() -> list[int]:
            return [h for h, _t, p in _abiertas() if h not in antes and _exe(p, vistos)[0] == exe]
    if _vigila(nuevas, cual).wait(2.5):
        return "Hecho."
    return f"Abriendo {nombre}. En cuanto salga, lo pongo en {_DONDE[cual]}."


_DONDE = {"segunda": "la segunda pantalla", "otra": "la otra pantalla", "principal": "la pantalla principal", "izquierda": "la pantalla de la izquierda", "derecha": "la pantalla de la derecha"}


def run(name: str, args: dict[str, Any], said: str) -> Any:
    if name != "window_control":
        return f"Unknown tool {name}"
    from ultron.server import desktop_control

    accion, app, cual = str(args.get("action", "")), str(args.get("app") or "").strip(), str(args.get("screen") or "")
    if accion == "show_desktop":
        _u.PostMessageW(_u.FindWindowW("Shell_TrayWnd", None), 0x111, 419, 0)  # what Win + M does
        return "Hecho."
    if cual and cual not in _DONDE:
        return "Unknown screen."
    if accion == "move" and not cual:
        return "Which screen?"
    if accion == "open":
        return _abre_en(app, cual, str(args.get("browser") or ""), said) if app else "Open what?"
    hs = _de(app) if app else [h for h in (desktop_control._front(),) if h]
    if not hs:
        if app and accion in ("move", "focus"):
            return _abre_en(app, cual, "", said)
        return f"{_nombre(app)} no está abierto." if app else "No veo ninguna ventana abierta."
    h = hs[0]
    if accion == "move":
        return _lleva(h, cual) or "Hecho."
    if accion in ("left_half", "right_half"):
        return _mitad(h, accion == "left_half") or "Hecho."
    if accion == "focus":
        return "Hecho." if desktop_control.focus(h) else f"No he podido traer {_nombre(app)}."
    if accion not in ("minimize", "maximize", "restore"):
        return "Unknown action."
    como, visto = {"minimize": (6, _u.IsIconic), "maximize": (3, _u.IsZoomed), "restore": (9, lambda x: not _u.IsIconic(x))}[accion]
    _u.ShowWindowAsync(h, como)
    return "Hecho." if _espera(lambda: visto(h)) else f"{_nombre(app).capitalize()} no me ha hecho caso."


def execute(action: str, args: dict[str, Any]) -> str:
    return f"Unknown action {action}"
