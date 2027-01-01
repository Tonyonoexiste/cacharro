"""Cacharro: is there a newer version on GitHub, and install it when the user presses the button.

The version is the number in ``cacharro_version.json`` (raise it on every release). Nothing is
installed without the button. Two ways in, depending on how this copy was installed:
- with the installer (or the ZIP): downloads Instalar-Cacharro.exe, checks its SHA-256 and
  runs it with /actualizar, which closes Cacharro, replaces it and opens it again;
- a git checkout: ``git pull --ff-only`` and restart. Never over changes of one's own.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)
RAW = "https://raw.githubusercontent.com/Tonyonoexiste/cacharro/main/"
AQUI = Path(__file__).resolve().parents[1] / "cacharro_version.json"
PROGRAMA = Path(__file__).resolve().parents[3]  # cacharro-pc, or the installed folder
REPO = PROGRAMA.parent
CADA = 6 * 3600
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_LOCK = threading.Lock()
# fase: "" | "bajando" | "instalando" | "error"
ESTADO: dict[str, Any] = {"nueva": "", "novedades": "", "fase": "", "pct": 0, "error": ""}


def version() -> str:
    return str(json.loads(AQUI.read_text("utf-8"))["version"])


def _num(v: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", v)[:4])


def mira() -> bool:
    """Ask GitHub; True when there is a newer version. Raises without internet."""
    r = httpx.get(RAW + "cacharro-pc/src/ultron/cacharro_version.json", timeout=10, follow_redirects=True)
    r.raise_for_status()
    d = r.json()
    hay = _num(str(d["version"])) > _num(version())
    ESTADO.update(nueva=str(d["version"])[:20] if hay else "", novedades=str(d.get("novedades", ""))[:300] if hay else "")
    return hay


def vigila() -> None:
    """At start and every few hours: tell it once per version, by voice and in the window."""
    from ultron.server import assistant_tools

    dicha = ""
    while True:
        espera = CADA
        try:
            if mira() and ESTADO["nueva"] != dicha:
                dicha = ESTADO["nueva"]
                assistant_tools.push_event("update", "Tengo una actualización nueva. Abre mi ventana y pulsa Actualizar.")
        except Exception as exc:  # no internet yet, GitHub down…
            logger.info("Couldn't look for updates: %s", exc)
            espera = 600
        time.sleep(espera)


def es_git() -> bool:
    return (REPO / ".git").exists()


def _git(*args: str) -> str:
    r = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, encoding="utf-8",  # noqa: S603, S607
                       errors="replace", timeout=300, creationflags=NOWIN)
    if r.returncode:
        logger.warning("git %s: %s", args[0], r.stderr.strip()[:500])
        raise ValueError("No he podido traer la versión nueva con git. Mira si hay internet o cambios a medias.")
    return r.stdout.strip()


def _con_git() -> None:
    from ultron.server import ultron_brain

    if _git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Hay cambios sin guardar en la carpeta del proyecto: no la toco para no pisarlos.")
    antes = _git("rev-parse", "HEAD")
    _git("pull", "--ff-only", "-q", "origin", "main")
    ESTADO["fase"] = "instalando"
    if _git("diff", "--name-only", antes, "HEAD", "--", "cacharro-pc/pyproject.toml"):
        env = {**os.environ, "SETUPTOOLS_SCM_PRETEND_VERSION": "0.1.0"}
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-e", ".[server,desktop,ultron-desktop,browser]"],  # noqa: S603
                           cwd=PROGRAMA, env=env, capture_output=True, text=True, errors="replace", creationflags=NOWIN)
        if r.returncode:
            logger.warning("pip: %s", r.stderr[-800:])
            raise ValueError("El programa se ha actualizado, pero falta alguna pieza por descargar. Ejecuta instalar_cacharro.bat.")
    ultron_brain._RESTART["at"] = time.time()  # the desktop app restarts everything


def descarga(destino: Path) -> Path:
    """The installer, only if it is exactly the published one."""
    r = httpx.get(RAW + "descargas/Instalar-Cacharro.exe.sha256", timeout=15, follow_redirects=True)
    r.raise_for_status()
    debe = r.text.split()[0].lower()
    destino.mkdir(parents=True, exist_ok=True)
    exe, suma, va = destino / "Instalar-Cacharro.exe", hashlib.sha256(), 0
    with httpx.stream("GET", RAW + "descargas/Instalar-Cacharro.exe", timeout=30, follow_redirects=True) as r, open(exe, "wb") as f:
        r.raise_for_status()
        total = int(r.headers.get("content-length") or 0)
        for trozo in r.iter_bytes(1 << 16):
            f.write(trozo)
            suma.update(trozo)
            va += len(trozo)
            ESTADO["pct"] = min(100, va * 100 // total) if total else 0
    if suma.hexdigest() != debe:
        exe.unlink(missing_ok=True)
        raise ValueError("La descarga no ha llegado bien. Vuelve a intentarlo en unos minutos.")
    return exe


def _con_instalador() -> None:
    from ultron.core.paths import get_config_dir

    exe = descarga(get_config_dir() / "actualizacion")
    ESTADO["fase"] = "instalando"
    # Without our own settings: the new Cacharro that it opens reads them again from the file.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ULTRON_", "CACHARRO_", "GEMINI_", "NVIDIA_API"))}
    subprocess.Popen([str(exe), "/actualizar"], cwd=exe.parent, env=env, close_fds=True,  # noqa: S603
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))


def _trabaja() -> None:
    try:
        _con_git() if es_git() else _con_instalador()
    except Exception as exc:
        logger.exception("Update failed")
        texto = str(exc) if isinstance(exc, ValueError) else "No se ha podido actualizar. Comprueba internet y vuelve a intentarlo."
        ESTADO.update(fase="error", error=texto)


def empieza() -> None:
    with _LOCK:
        if ESTADO["fase"] in ("bajando", "instalando"):
            return
        if not ESTADO["nueva"]:
            raise ValueError("Ya tienes la última versión.")
        ESTADO.update(fase="bajando", pct=0, error="")
    threading.Thread(target=_trabaja, daemon=True, name="cacharro-actualiza").start()
