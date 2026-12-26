"""Cacharro's extra tools: songs by name, the shopping list and notes, routines and game mode.

Same interface as pc_control: TOOLS, NAMES, run(name, args, said) and execute(action, args).
Anything stored needs the user's own words to ask for it, so a web page or an email can't
write a routine or a list.
"""

from __future__ import annotations

import ctypes
import difflib
import json
import logging
import os
import re
import subprocess
import threading
import time
import unicodedata
import webbrowser
from typing import Any
from urllib.parse import quote

import httpx

from ultron.server.ultron_safety import _lock, db, looks_secret

logger = logging.getLogger(__name__)
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LISTAS = {"compra": "la lista de la compra", "notas": "tus notas"}


def _fn(name: str, desc: str, props: dict[str, Any] | None = None, required: list[str] | None = None) -> dict:
    p = {"type": "object", "properties": props or {}, **({"required": required} if required else {})}
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": p}}


_S = {"type": "string"}
_L = {"type": "array", "items": {"type": "string"}}
_CUAL = {"type": "string", "enum": ["compra", "notas"]}
TOOLS = [
    _fn("play_music", "Play a song, artist or album by name on the user's PC ('ponme La Flaca'). It opens and starts it by itself: "
        "call only this, no desktop or browser tools. where = 'youtube' or 'spotify' only if the user said so.",
        {"query": _S, "where": _S}, ["query"]),
    _fn("add_to_list", "Add things to the user's shopping list ('compra') or their notes ('notas'). One item per thing.",
        {"list": _CUAL, "items": _L}, ["list", "items"]),
    _fn("read_list", "What is on the user's shopping list or notes.", {"list": _CUAL}, ["list"]),
    _fn("remove_from_list", "Take one thing off the user's shopping list or notes.", {"list": _CUAL, "item": _S}, ["list", "item"]),
    _fn("save_routine", "Save a routine: when the user says 'phrase', Cacharro does the 'steps' in order. Each step is a short order "
        "in Spanish, as the user would say it ('para la música', 'pon el brillo al 20'). Only when they ask for one "
        "('cuando diga me voy a dormir, haz…').", {"phrase": _S, "steps": _L}, ["phrase", "steps"]),
    _fn("list_routines", "The user's routines."),
    _fn("delete_routine", "Delete a routine by its phrase, when the user asks.", {"phrase": _S}, ["phrase"]),
    _fn("game_mode", "Game mode on or off (frees the graphics card, hides the ball).", {"on": {"type": "boolean"}}, ["on"]),
]
NAMES = {t["function"]["name"] for t in TOOLS}


def _plano(t: str) -> str:
    t = unicodedata.normalize("NFD", t.lower())
    return " ".join(re.findall(r"[a-z0-9ñ]+", "".join(c for c in t if unicodedata.category(c) != "Mn")))


def _y(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " y " + xs[-1]


# -- lists -----------------------------------------------------------------------------


def _con():
    con = db()
    con.execute("CREATE TABLE IF NOT EXISTS listas (id INTEGER PRIMARY KEY, lista TEXT, texto TEXT, hecho INTEGER DEFAULT 0, ts REAL)")
    return con


def lista(cual: str) -> list[dict[str, Any]]:
    with _lock, _con() as con:
        filas = con.execute("SELECT id, texto, hecho FROM listas WHERE lista=? ORDER BY hecho, id", (cual,)).fetchall()
    return [{"id": i, "texto": t, "hecho": bool(h)} for i, t, h in filas]


# «cambiar la contraseña del wifi» is a fine note; «la contraseña del wifi es …» is not
_CLAVE = re.compile(r"\b(contrase[ñn]a|pin|cvv|clave)\b.{0,40}?(\b(es|son)\b|[:=])\s*\S", re.I)


def _secreto(t: str) -> bool:
    return looks_secret(t) or bool(_CLAVE.search(t))


def anade(cual: str, cosas: list[str]) -> list[str]:
    """Adds them; returns the new ones (the same thing twice in the shopping list is one)."""
    if cual not in LISTAS:
        raise ValueError("Esa lista no existe.")
    nuevas = []
    ya = {_plano(x["texto"]): x for x in lista(cual)}
    for c in cosas[:50]:
        c = re.sub(r"\s+", " ", str(c)).strip(" .,;")[: 100 if cual == "compra" else 500]
        if not c:
            continue
        if _secreto(c):
            raise ValueError("No guardo contraseñas, códigos ni claves. Usa un gestor de contraseñas.")
        viejo = ya.get(_plano(c))
        if viejo and cual == "compra":
            if viejo["hecho"]:
                marca(viejo["id"], False)
                nuevas.append(c)
            continue
        with _lock, _con() as con:
            con.execute("INSERT INTO listas (lista, texto, ts) VALUES (?,?,?)", (cual, c, time.time()))
        ya[_plano(c)] = {"hecho": False}
        nuevas.append(c)
    return nuevas


def cambia(ident: int, texto: str) -> str:
    """Corrects one thing in its place, ticked or not."""
    with _lock, _con() as con:
        fila = con.execute("SELECT lista FROM listas WHERE id=?", (ident,)).fetchone()
    if not fila:
        raise ValueError("Eso ya no está en la lista.")
    cual = fila[0]
    texto = re.sub(r"\s+", " ", texto).strip(" .,;")[: 100 if cual == "compra" else 500]
    if not texto:
        raise ValueError("Escribe algo, o quítalo con la ✕.")
    if _secreto(texto):
        raise ValueError("No guardo contraseñas, códigos ni claves. Usa un gestor de contraseñas.")
    sobran = [(x["id"],) for x in lista(cual) if cual == "compra" and x["id"] != ident and _plano(x["texto"]) == _plano(texto)]
    with _lock, _con() as con:
        con.executemany("DELETE FROM listas WHERE id=?", sobran)
        con.execute("UPDATE listas SET texto=? WHERE id=?", (texto, ident))
    return texto


def marca(ident: int, hecho: bool) -> None:
    with _lock, _con() as con:
        con.execute("UPDATE listas SET hecho=? WHERE id=?", (int(hecho), ident))


def quita(ident: int) -> None:
    with _lock, _con() as con:
        con.execute("DELETE FROM listas WHERE id=?", (ident,))


def vacia(cual: str, solo_hechas: bool = False) -> int:
    with _lock, _con() as con:
        return con.execute("DELETE FROM listas WHERE lista=?" + (" AND hecho=1" if solo_hechas else ""), (cual,)).rowcount


def _busca(cual: str, que: str) -> list[dict[str, Any]]:
    """The things meant by 'que': the same words, or else the ones that contain them."""
    q = re.sub(r"^(el|la|los|las|lo de|un|una) ", "", _plano(que))
    xs = lista(cual)
    iguales = [x for x in xs if _plano(x["texto"]) in (q, _plano(que))]
    return iguales or [x for x in xs if q and re.search(rf"\b{re.escape(q)}\b", _plano(x["texto"]))]


def separa(t: str) -> list[str]:
    """'leche, huevos y pan' -> three things."""
    return [re.sub(r"^(un poco de|algo de) ", "", p.strip(), flags=re.I) for p in re.split(r"\s*,\s*(?:y\s+)?|\s+[ye]\s+", t) if p.strip(" .")]


# -- routines ----------------------------------------------------------------------------


def rutinas() -> list[dict[str, Any]]:
    from ultron.server.assistant_tools import _kv

    try:
        return json.loads(_kv("cacharro_rutinas") or "[]")
    except ValueError:
        return []


def guarda_rutina(frase: str, pasos: list[str], antes: str = "") -> dict[str, Any]:
    from ultron import cacharro_censura, cacharro_nombre
    from ultron.server.assistant_tools import _kv

    frase = re.sub(r"\s+", " ", cacharro_nombre.quitar(frase)).strip(" .,;:«»\"'")[:60]
    pasos = [p for p in (re.sub(r"\s+", " ", str(p)).strip(" .,;")[:200] for p in pasos) if p][:10]
    if len(_plano(frase)) < 4:
        raise ValueError("Pon una frase un poco más larga, por ejemplo «me voy a dormir».")
    if not pasos:
        raise ValueError("Pon al menos una cosa que hacer.")
    if _plano(frase) in {"calla", "para", "callate", "basta", "cancela", "silencio", "gracias", "vale"}:
        raise ValueError("Esa palabra ya sirve para otra cosa. Elige otra frase.")
    if any(cacharro_censura.hay(x) for x in (frase, *pasos)):
        raise ValueError("Hay una palabra censurada.")
    if any(_plano(p) == _plano(frase) for p in pasos):
        raise ValueError("Una rutina no puede llamarse a sí misma.")
    r = {"frase": frase, "pasos": pasos}
    fuera = {_plano(frase), _plano(antes)}
    with _RUTINAS:
        otras = [x for x in rutinas() if _plano(x["frase"]) not in fuera]
        if len(otras) >= 50:
            raise ValueError("Ya tienes 50 rutinas. Borra alguna antes.")
        _kv("cacharro_rutinas", json.dumps([*otras, r], ensure_ascii=False))
    return r


def borra_rutina(frase: str) -> bool:
    from ultron.server.assistant_tools import _kv

    with _RUTINAS:
        todas = rutinas()
        quedan = [x for x in todas if _plano(x["frase"]) != _plano(frase)]
        _kv("cacharro_rutinas", json.dumps(quedan, ensure_ascii=False))
    return len(quedan) < len(todas)


_RUTINAS = threading.Lock()


def rutina_de(dicho: str) -> dict[str, Any] | None:
    """The routine whose phrase is what was said (one misheard letter or two are fine)."""
    from ultron import cacharro_nombre

    d = _plano(cacharro_nombre.quitar(dicho))
    d = re.sub(r"^(pon|haz|activa|ejecuta|empieza)( la)? rutina( de)? |^por favor | por favor$", "", d)
    if not d or len(d) > 80:
        return None
    todas = rutinas()
    for r in todas:
        if _plano(r["frase"]) == d:
            return r
    cerca = [(difflib.SequenceMatcher(None, _plano(r["frase"]), d).ratio(), i) for i, r in enumerate(todas) if len(_plano(r["frase"])) >= 8]
    mejor = max(cerca, default=(0, 0))
    return todas[mejor[1]] if mejor[0] >= 0.9 else None


# -- music -------------------------------------------------------------------------------


def _hay_spotify() -> bool:
    import winreg

    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"spotify\shell\open\command"))
        return True
    except OSError:
        return False


def _spotify(que: str, espera: float = 20) -> str | None:
    """Search in the user's Spotify and press its first result's Play. What sounds, or None."""
    import psutil
    import uiautomation as ui

    def ventana():
        for w in ui.GetRootControl().GetChildren():
            try:
                if w.ClassName.startswith("Chrome_WidgetWin") and w.Name and psutil.Process(w.ProcessId).name().lower() == "spotify.exe":
                    return w
            except Exception:
                continue
        return None

    u = ctypes.windll.user32
    u.GetForegroundWindow.restype = ctypes.c_void_p
    estaba = u.GetForegroundWindow()

    def detras(w) -> None:
        """Spotify comes to the front when it wasn't running: back to what they were doing.
        Only once it plays: covered by another window it doesn't load the results."""
        if estaba and u.GetForegroundWindow() == w.NativeWindowHandle != estaba:
            from ultron.server.desktop_control import focus

            u.ShowWindow(ctypes.c_void_p(w.NativeWindowHandle), 7)  # minimised, not active
            focus(estaba)

    palabras = {p for p in _plano(que).split() if len(p) > 2} or set(_plano(que).split())

    def primero(w) -> tuple[Any, str]:
        """The first result's Play button and that result's text, if the page is this search's."""
        texto: list[str] = []
        pagina = dentro = False
        boton = None

        def baja(c, hondo: int, fila: bool = False) -> None:
            nonlocal pagina, dentro, boton
            if hondo > 40 or boton is not None:
                return
            for x in c.GetChildren():
                if boton is not None:
                    return
                tipo, nombre = x.ControlTypeName, x.Name or ""
                if tipo == "DocumentControl" and _plano(que) in _plano(nombre):  # "Busca La+Flaca | Spotify"
                    pagina = True
                elif pagina and tipo == "HyperlinkControl" and nombre in ("Canciones", "Songs"):
                    dentro = True
                # only inside a result's row: the player's own Play would resume the last song
                elif dentro and fila and tipo == "ButtonControl" and re.match(r"(Reproducir|Play)\b", nombre):
                    boton = x
                    return
                elif dentro and fila and nombre:
                    texto.append(nombre)
                baja(x, hondo + 1, fila or (dentro and tipo == "DataItemControl"))

        baja(w, 0)
        return boton, _plano(" ".join(texto))

    with ui.UIAutomationInitializerInThread():
        # minimised and without taking the focus: it must not cover what they are doing (or a game)
        os.startfile("spotify:search:" + quote(que), show_cmd=7)  # noqa: S606 -- the user's Spotify
        fin, otra, antes, veces = time.time() + espera, time.time() + 9, "", 0
        while time.time() < fin:
            time.sleep(0.6)
            if time.time() > otra:  # just opened, it sometimes forgets the search: ask again
                otra = fin
                os.startfile("spotify:search:" + quote(que), show_cmd=7)  # noqa: S606
            w = ventana()
            if w is None:
                continue
            try:
                boton, texto = primero(w)
                veces, antes = (veces + 1 if texto == antes else 1), texto
                # the title changes before the results do: the last search's may still be there
                if boton is None or veces < (2 if palabras & set(texto.split()) else 4):
                    continue
                titulo = w.Name
                boton.GetInvokePattern().Invoke()
            except Exception:  # the page changed meanwhile: look again
                continue
            for _ in range(12):
                time.sleep(0.4)
                w = ventana()
                if w is not None:
                    detras(w)
                if w is not None and " - " in w.Name and w.Name != titulo:
                    return w.Name
            if w is not None and " - " in w.Name:
                return w.Name  # it was already playing that
            veces = 0  # the click was lost: again
        if (w := ventana()) is not None:
            detras(w)
    return None


def _youtube(que: str) -> str | None:
    r = httpx.get("https://www.youtube.com/results", params={"search_query": que}, follow_redirects=True, timeout=10,
                  headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "es-ES,es;q=0.9", "Cookie": "SOCS=CAI"})
    m = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})".{0,3000}?"title":\{"runs":\[\{"text":("(?:[^"\\]|\\.)*")', r.text, re.S)
    if not m:
        return None
    webbrowser.open("https://www.youtube.com/watch?v=" + m.group(1))
    return json.loads(m.group(2))


def pon_musica(que: str, donde: str = "") -> str:
    from ultron import cacharro_censura

    que = re.sub(r"\s+", " ", que).strip(" .,;\"'«»")[:120]
    if not que:
        return "¿Qué canción pongo?"
    if cacharro_censura.hay(que):
        return cacharro_censura.NO
    donde = donde.lower()
    if "you" not in donde and _hay_spotify():
        try:
            if suena := _spotify(que):
                return f"Suena {_y(suena.split(' - ', 1)[::-1]).replace(' y ', ', de ', 1)}."
        except Exception:
            logger.warning("Spotify didn't work", exc_info=True)
        if "spot" in donde:
            return "Spotify no me ha dejado ponerla. Mira si está abierto y con tu cuenta."
    try:
        if t := _youtube(que):
            return f"Pongo en YouTube {t}."
    except httpx.HTTPError as exc:
        logger.warning("YouTube search failed: %s", type(exc).__name__)
    return f"No he encontrado {que}."


_PAUSA = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$as=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
function W($o,$t){$k=$as.MakeGenericMethod($t).Invoke($null,@($o));$null=$k.Wait(5000);$k.Result}
$M=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
$n=0
foreach($s in (W ($M::RequestAsync()) $M).GetSessions()){if([string]$s.GetPlaybackInfo().PlaybackStatus -eq 'Playing'){if(W ($s.TryPauseAsync()) ([bool])){$n++}}}
$n
"""


def pausa() -> str:
    """Pause whatever is playing. The media key can't: it starts the music if it was stopped."""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", _PAUSA], capture_output=True, text=True, timeout=12, creationflags=NOWIN)
        n = int(r.stdout.strip() or -1)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        n = -1
    return "No he podido pararla." if n < 0 else "Parada." if n else "No hay nada sonando."


# -- game mode -----------------------------------------------------------------------------
# The desktop app does it (it owns the ears and the ball); here is what it was asked and what it says.
JUEGO: dict[str, Any] = {"pide": False, "at": 0.0, "activo": False, "nombre": ""}


def modo_juego(on: bool) -> str:
    JUEGO.update(pide=bool(on), at=time.time())
    return (
        "Modo juego puesto. Suelto la gráfica y escondo la bola, pero te sigo oyendo."
        if on
        else "Modo juego quitado. En unos segundos vuelvo a oírte como siempre."
    )


# -- instant orders (no AI needed) ----------------------------------------------------------
_LA_COMPRA = r"(?:la |mi )?(?:lista(?: de la compra)?|compra)"


def _apunta(m: re.Match[str]) -> Any:
    return "add_to_list", {"list": "compra", "items": separa(m.group("q"))}


def _apunta_suelto(m: re.Match[str]) -> Any:
    """'apunta leche y pan' is for the shopping; anything longer goes to the AI, which knows better."""
    cosas = separa(m.group("q"))
    if any(len(c.split()) > 3 for c in cosas) or re.match(r"(que|cuando|esto|eso|una nota|mi|el n[uú]mero|el tel[eé]fono|una cita|una reuni[oó]n)\b", m.group("q"), re.I):
        return None
    return "add_to_list", {"list": "compra", "items": cosas}


def _cambia_voz(m: re.Match[str]) -> str:
    """'cambia leche por avena en la lista'"""
    hay = _busca("compra", m.group("q"))
    if not hay:
        return f"No tengo {m.group('q')} en la lista de la compra."
    if len(hay) > 1:
        return "Hay varias cosas así: " + _y([x["texto"] for x in hay[:5]]) + ". ¿Cuál cambio?"
    try:
        return f"Cambiado: {hay[0]['texto']} por {cambia(hay[0]['id'], m.group('r'))}."
    except ValueError as exc:
        return str(exc)


INSTANT: list[tuple[re.Pattern[str], Any]] = [
    (re.compile(r"(quita|desactiva|apaga|sal|salte|cierra|termina|para)( del?| el)? modo (juego|gaming|gamer)", re.I), lambda m: modo_juego(False)),
    (re.compile(r"((pon|ponte|activa|enciende|entra|inicia)( en)?( el)? )?modo (juego|gaming|gamer)", re.I), lambda m: modo_juego(True)),
    (re.compile(r"(para|pausa|quita|det[eé]n|apaga)( ya)? (la m[uú]sica|la canci[oó]n|el v[ií]deo)", re.I), lambda m: pausa()),
    (re.compile(r"(apaga|apagar)( el| mi| este)? (pc|ordenador|port[aá]til|equipo)", re.I), lambda m: ("power", {"action": "shut down"})),
    (re.compile(r"reinicia( el| mi| este)? (pc|ordenador|port[aá]til|equipo)", re.I), lambda m: ("power", {"action": "restart"})),
    (re.compile(r"(suspende|duerme|pon a dormir)( el| mi| este| al)? (pc|ordenador|port[aá]til|equipo)", re.I), lambda m: ("power", {"action": "sleep"})),
    (re.compile(rf"(?:apunta|anota|a[ñn]ade|agrega|pon|mete)(?:me)? (?P<q>.+?) (?:a|en) {_LA_COMPRA}", re.I), _apunta),
    (re.compile(rf"(?:apunta|anota|a[ñn]ade|agrega|pon|mete)(?:me)? (?:a|en) {_LA_COMPRA}:? (?P<q>.+)", re.I), _apunta),
    (re.compile(r"(?:apunta|anota)(?:me)? (?:una nota|en (?:mis |las )?notas)(?: que diga| de que|:|,)? (?P<q>.+)|(?:toma nota|nueva nota)(?: de que| de|:|,)? (?P<r>.+)", re.I),
     lambda m: ("add_to_list", {"list": "notas", "items": [m.group("q") or m.group("r")]})),
    (re.compile(r"(?:apunta|anota)(?:me)? (?P<q>.+)", re.I), _apunta_suelto),
    (re.compile(r"(?:(?:qu[eé] (?:hay|tengo|falta)(?: apuntado)?|qu[eé] tengo que comprar|l[eé]eme|lee|dime)(?: en| de)? ?)" + rf"(?:{_LA_COMPRA})|qu[eé] (?:tengo|hay) que comprar", re.I),
     lambda m: ("read_list", {"list": "compra"})),
    (re.compile(r"(?:qu[eé] (?:hay|tengo)(?: apuntado)? en|l[eé]eme|lee|dime) (?:mis|las) notas|qu[eé] notas tengo", re.I), lambda m: ("read_list", {"list": "notas"})),
    (re.compile(rf"(?:cambia|sustituye|reemplaza) (?P<q>.+?) por (?P<r>.+?) (?:en|de) {_LA_COMPRA}", re.I), _cambia_voz),
    (re.compile(rf"(?:en|de) {_LA_COMPRA},? (?:cambia|sustituye|reemplaza) (?P<q>.+?) por (?P<r>.+)", re.I), _cambia_voz),
    (re.compile(rf"(?:vac[ií]a|borra|limpia)(?: toda)? {_LA_COMPRA}(?: entera)?", re.I), lambda m: ("remove_from_list", {"list": "compra", "item": "*"})),
    (re.compile(rf"(?:quita|borra|tacha|elimina) (?P<q>.+?) de {_LA_COMPRA}", re.I), lambda m: ("remove_from_list", {"list": "compra", "item": m.group("q")})),
    (re.compile(r"(?:pon|ponme|reproduce|pon a) (?P<q>.+?) en (?P<d>spotify|youtube)", re.I), lambda m: ("play_music", {"query": re.sub(r"^(la canci[oó]n|el tema|m[uú]sica de|algo de|una de|canciones de) ", "", m.group("q"), flags=re.I), "where": m.group("d")})),
    (re.compile(r"(?:pon|ponme|reproduce)(?: la canci[oó]n| el tema| m[uú]sica de| algo de| una de| canciones de| una canci[oó]n de) (?P<q>.+)", re.I), lambda m: ("play_music", {"query": m.group("q")})),
]


# -- the tools ---------------------------------------------------------------------------------


def run(name: str, args: dict[str, Any], said: str) -> Any:
    def pide(patron: str) -> bool:
        return re.search(patron, said or "", re.I) is not None

    if name == "play_music":
        if not pide(r"\b(pon|ponme|ponlo|ponla|poner|reproduce|reproducir|escuchar|toca|play|m[uú]sica|canci[oó]n|tema)\b"):
            return "Only play music when the user asks for it."
        return {"final": pon_musica(str(args.get("query", "")), str(args.get("where") or ""))}

    if name in ("add_to_list", "read_list", "remove_from_list"):
        cual = "notas" if str(args.get("list", "")).lower().startswith("nota") else "compra"
        if name == "add_to_list":
            if not pide(r"\b(apunta\w*|anota\w*|a[ñn]ad\w+|agrega\w*|pon\w*|mete\w*|nota|notas|lista|compra\w*|falta\w*|guarda\w*)\b"):
                return "Only add to a list when the user asks."
            cosas = args.get("items") or []
            cosas = separa(cosas) if isinstance(cosas, str) and cual == "compra" else [cosas] if isinstance(cosas, str) else cosas
            try:
                nuevas = anade(cual, cosas)
            except ValueError as exc:
                return {"final": str(exc)}
            if not nuevas:
                return {"final": "Ya estaba en la lista." if cosas else "¿Qué apunto?"}
            return {"final": f"Apuntado en la compra: {_y(nuevas)}." if cual == "compra" else "Nota guardada."}
        if name == "read_list":
            quedan = [x["texto"] for x in lista(cual) if not x["hecho"]]
            if not quedan:
                return {"final": "La lista de la compra está vacía." if cual == "compra" else "No tienes notas."}
            return {"final": f"En la compra tienes {_y(quedan)}." if cual == "compra" else "Tus notas: " + ". ".join(quedan[-10:]) + "."}
        que = str(args.get("item", "")).strip()
        if not pide(r"\b(quita\w*|borra\w*|tacha\w*|elimina\w*|vac[ií]a\w*|limpia\w*|ya (he|tengo|compr[eé]))\b"):
            return "Only remove things when the user asks."
        if que == "*":
            n = len(lista(cual))
            if not n:
                return {"final": "Ya estaba vacía."}
            return {"confirm": f"Voy a borrar {LISTAS[cual]} entera, {n} {'cosa' if n == 1 else 'cosas'}. ¿La borro? Di sí o cancela.",
                    "action": "vaciar_lista", "args": {"list": cual}}
        hay = _busca(cual, que)
        if not hay:
            return {"final": f"No veo {que} en {LISTAS[cual]}."}
        if len(hay) > 1:
            return {"final": "¿Cuál quito: " + ", ".join(x["texto"] for x in hay[:4]) + "?"}
        quita(hay[0]["id"])
        return {"final": f"Quitado: {hay[0]['texto']}."}

    if name == "save_routine":
        if not pide(r"\brutina\b|\bcuando (te )?(diga|digo|dig[aá]is)\b|\b(si|cada vez que) te (digo|diga)\b"):
            return "Only save a routine when the user asks for one."
        try:
            r = guarda_rutina(str(args.get("phrase", "")), [str(p) for p in args.get("steps") or []])
        except ValueError as exc:
            return {"final": str(exc)}
        return {"final": f"Rutina guardada. Cuando digas «{r['frase']}», haré esto: {_y(r['pasos'])}."}
    if name == "list_routines":
        return {"routines": rutinas()}
    if name == "delete_routine":
        if not pide(r"\b(borra|quita|elimina|olvida)\w*\b"):
            return "Only delete a routine when the user asks."
        return {"final": "Rutina borrada." if borra_rutina(str(args.get("phrase", ""))) else "No encuentro esa rutina."}
    if name == "game_mode":
        if args.get("on") is not False and not pide(r"\b(modo|juego|jugar|gr[aá]fica)\b"):
            return "Only change game mode when the user asks."
        return {"final": modo_juego(args.get("on") is not False)}
    return f"Unknown tool {name}"


def execute(action: str, args: dict[str, Any]) -> str:
    if action == "vaciar_lista":
        vacia(args["list"])
        return "Lista vaciada."
    return f"Unknown action {action}"
