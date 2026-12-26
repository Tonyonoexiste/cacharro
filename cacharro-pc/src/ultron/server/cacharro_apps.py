"""Cacharro: every app installed on this PC, by the name the user says.

The Start menu's shortcuts leave out the Microsoft Store apps (WhatsApp, Instagram, Fotos…), so
this reads Windows' own list (shell:AppsFolder), the one the Start menu shows, plus the desktop.
"""

from __future__ import annotations

import difflib
import logging
import os
import re
import sys
import threading
import time
import unicodedata
from pathlib import Path
from typing import NamedTuple

logger = logging.getLogger(__name__)


class App(NamedTuple):
    nombre: str
    destino: str  # what os.startfile opens
    id: str  # Windows' AppID ("" for a desktop shortcut)


_CADUCA = 120  # s; a newly installed app is found after this at the latest
_lock = threading.Lock()
_cache: tuple[float, list[App]] = (-1e9, [])

# not the app itself: its uninstaller, manuals, web page…
_NO = re.compile(
    r"\b(uninstall|desinstalar|readme|manuals?|manual|documentation|docs|website|reference|faqs?|release notes|license|"
    r"samples?|support center|novedades|nuevo en la|ayuda winrar|error reporter|troubleshooter)\b", re.I)  # fmt: skip
# how it sounds, or what it is called here -> its name
_OTROS_NOMBRES = {
    "wasap": "whatsapp", "guasap": "whatsapp", "watsap": "whatsapp", "guatsap": "whatsapp", "whatsap": "whatsapp",
    "wassap": "whatsapp", "whats app": "whatsapp", "whatsapp desktop": "whatsapp", "insta": "instagram", "espotifai": "spotify",
    "google": "google chrome", "vs code": "visual studio code", "vscode": "visual studio code", "teams": "microsoft teams",
    "tienda": "microsoft store", "tienda de windows": "microsoft store", "galeria": "fotos", "recortes": "herramienta recortes",
    "nvidia": "nvidia app", "epic": "epic games launcher", "epic games": "epic games launcher", "cs2": "counter strike 2",
    "cs 2": "counter strike 2", "counter": "counter strike 2", "minecraft": "minecraft launcher", "zoom": "zoom workplace",
    "power point": "powerpoint", "cursforge": "curseforge", "el explorador": "explorador de archivos", "camara web": "camara",
}  # fmt: skip

# what people ask to "open" that is a web page when its app isn't installed
WEBS = {
    "netflix": "www.netflix.com", "youtube": "www.youtube.com", "tiktok": "www.tiktok.com", "tik tok": "www.tiktok.com",
    "twitch": "www.twitch.tv", "twitter": "x.com", "facebook": "www.facebook.com", "instagram": "www.instagram.com",
    "whatsapp": "web.whatsapp.com", "whatsapp web": "web.whatsapp.com", "telegram": "web.telegram.org", "gmail": "mail.google.com",
    "drive": "drive.google.com", "google drive": "drive.google.com", "google maps": "www.google.com/maps", "classroom": "classroom.google.com",
    "google classroom": "classroom.google.com", "chatgpt": "chatgpt.com", "gemini": "gemini.google.com", "amazon": "www.amazon.es",
    "prime video": "www.primevideo.com", "disney plus": "www.disneyplus.com", "disney": "www.disneyplus.com", "hbo max": "www.hbomax.com",
    "wikipedia": "es.wikipedia.org", "canva": "www.canva.com", "github": "github.com", "pinterest": "www.pinterest.com", "reddit": "www.reddit.com",
    "spotify": "open.spotify.com", "discord": "discord.com/app",
}  # fmt: skip


def web(dicho: str) -> str | None:
    q = limpia(dicho.replace("+", " plus"))
    q = _OTROS_NOMBRES.get(q, q)
    return f"https://{WEBS[q]}" if q in WEBS else None


def plano(t: str) -> str:
    t = unicodedata.normalize("NFD", t.lower().replace("++", " plus plus").replace("®", "").replace("™", ""))
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in t if unicodedata.category(c) != "Mn")))


def limpia(dicho: str) -> str:
    """«la aplicación de WhatsApp de Windows» -> «whatsapp»."""
    t = plano(dicho)
    t = re.sub(r"^(?:(?:el|la|los|las|mi|mis|the|my|a) )?(?:(?:app|aplicacion|programa|juego) (?:de(?:l| la)? |que se llama )?)?", "", t)
    t = re.sub(r" (?:(?:de|en|para) (?:windows|escritorio|el (?:pc|ordenador|escritorio)|mi (?:pc|ordenador))|browser|app|application|program)$", "", t)
    return t.strip()


def _lee_windows() -> list[App]:
    import comtypes.client

    items = comtypes.client.CreateObject("Shell.Application", dynamic=True).NameSpace("shell:AppsFolder").Items()
    xs = [(it.Name, it.Path) for it in (items.Item(i) for i in range(items.Count))]
    return [App(n, "shell:AppsFolder\\" + i, i) for n, i in xs if n and i]


def _de_windows() -> list[App]:
    """In its own thread: the caller's may have COM set up in another way."""
    out: list[App] = []

    def hilo() -> None:
        import comtypes

        comtypes.CoInitialize()
        try:
            out.extend(_lee_windows())  # its COM objects are gone when it returns, before closing COM
        except Exception:
            logger.warning("Could not read Windows' app list", exc_info=True)
        finally:
            comtypes.CoUninitialize()

    t = threading.Thread(target=hilo, daemon=True, name="cacharro-apps")
    t.start()
    t.join(20)
    return list(out)


def _del_escritorio() -> list[App]:
    import winreg

    dirs = [Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop"]
    try:  # OneDrive may have moved it
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            dirs.append(Path(os.path.expandvars(winreg.QueryValueEx(k, "Desktop")[0])))
    except OSError:
        pass
    return [App(p.stem, str(p), "") for d in dirs if d.is_dir() for p in d.iterdir() if p.suffix.lower() in (".lnk", ".url")]


def _actualiza() -> list[App]:
    global _cache
    apps: list[App] = []
    if sys.platform == "win32":
        for fuente in (_de_windows, _del_escritorio):
            try:
                apps += fuente()
            except Exception:
                logger.warning("Could not list the apps (%s)", fuente.__name__, exc_info=True)
    web = re.compile(r"^https?:|\.(url|html?|pdf|rtf|txt|chm)$", re.I)
    apps = [a for a in apps if not _NO.search(a.nombre) and not web.search(a.id)]
    _cache = (time.monotonic(), apps)
    return apps


def todas() -> list[App]:
    """Reading them takes over a second: only the first time waits; later it's renewed behind."""
    global _cache
    with _lock:
        cuando, apps = _cache
        if not apps:
            return _actualiza()
        if time.monotonic() - cuando > _CADUCA:
            _cache = (time.monotonic(), apps)
            threading.Thread(target=_actualiza, daemon=True, name="cacharro-apps").start()
        return apps


def _orden(a: App) -> tuple:
    """Among several that fit: a real app before a web page saved by Chrome, the shortest name, the newest version."""
    version = [-int(n) for n in re.findall(r"\d+", a.nombre)]
    return (a.id.startswith("Chrome._crx_"), len(re.sub(r"[\d. ]+", "", a.nombre)), version)


def busca(dicho: str, aproximado: bool = True) -> App | None:
    """The app the user means. aproximado=False: only when the name leaves no doubt."""
    q = limpia(dicho)
    if len(q) < 2:
        return None
    apps = todas()
    for t in dict.fromkeys((plano(dicho), q, _OTROS_NOMBRES.get(q, q))):
        igual = [a for a in apps if plano(a.nombre) == t]
        if igual:
            return min(igual, key=_orden)
    q = _OTROS_NOMBRES.get(q, q)
    ps = q.split()
    # every word said is in the name, whole: «cura» is UltiMaker Cura, «ea» isn't Steam
    con = [a for a in apps if set(ps) <= set(plano(a.nombre).split())]
    if con and (len(q) >= 4 or len(con) == 1):
        empiezan = [a for a in con if plano(a.nombre).startswith(q)]
        return min(empiezan or con, key=_orden)
    # «note pad», «fil mora»: the same letters
    junto = q.replace(" ", "")
    pegado = [a for a in apps if plano(a.nombre).replace(" ", "") == junto]
    if pegado:
        return min(pegado, key=_orden)
    if aproximado and len(q) >= 5:  # heard a bit wrong
        nombres = {plano(a.nombre): a for a in sorted(apps, key=_orden, reverse=True)}
        cerca = difflib.get_close_matches(q, nombres, n=1, cutoff=0.8)
        if cerca:
            return nombres[cerca[0]]
    return None


def abre(a: App) -> None:
    os.startfile(a.destino)  # noqa: S606 -- only what Windows lists as installed


def familia(a: App) -> tuple[str, str] | None:
    """A Store app's package, as it shows in its programs' path: ("5319275A.WhatsAppDesktop_", "__cv1g1gvanyjgm")."""
    m = re.fullmatch(r"([\w.\-]+)_([a-z0-9]{13})!.+", a.id)
    return (f"\\{m[1]}_".lower(), f"__{m[2]}\\".lower()) if m else None


if __name__ == "__main__":
    t = time.time()
    print(len(todas()), "apps", f"{time.time() - t:.2f} s")
