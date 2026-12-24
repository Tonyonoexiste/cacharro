"""Natural voices made on this PC's graphics card, and the user's own voice files.

Keys: "local:hombre"… (invented voices, shipped in voces/) and "mia:<id>" (an audio the user
added, kept in ~/.openjarvis/voces, never uploaded anywhere). cacharro_voz_motor does the work in
its own Python (~/.openjarvis/voz-local); it needs an NVIDIA card with about 8 GB.
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
import secrets
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)
PUERTO = int(os.environ.get("CACHARRO_VOZ_PUERTO", "8767"))
URL = f"http://127.0.0.1:{PUERTO}"
CAB = {"X-Cacharro": "1"}
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FABRICA = {
    "local:hombre": "Hombre cercano", "local:calido": "Hombre cálido", "local:mayordomo": "Mayordomo",
    "local:joven": "Joven", "local:mujer": "Mujer cercana", "local:serena": "Mujer serena",
}
MUJERES = {"local:mujer", "local:serena"}
ESTADO: dict[str, str] = {"paso": "", "error": ""}
_LOCK = threading.Lock()
_ULTIMO = [0.0]
_MOTOR: list[subprocess.Popen] = []


def _casa() -> Path:
    from ultron.core.paths import get_config_dir

    return get_config_dir()


def _py() -> Path:
    return _casa() / "voz-local" / "Scripts" / "python.exe"


def instalado() -> bool:
    return (_casa() / "voz-local" / "listo").exists() and _py().exists()


def _indice() -> dict[str, str]:
    try:
        return json.loads((_casa() / "voces" / "voces.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _guarda(d: dict[str, str]) -> None:
    p = _casa() / "voces" / "voces.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def mias() -> dict[str, str]:
    return {f"mia:{k}": v for k, v in _indice().items()}


def voces() -> dict[str, str]:
    if not instalado():
        return {}
    return {**{k: f"⭐ {v} (tuya)" for k, v in mias().items()}, **{k: f"✨ {v} (natural)" for k, v in FABRICA.items()}}


def es_local(voz: str | None) -> bool:
    return (voz or "").startswith(("local:", "mia:"))


def _ref(voz: str) -> Path:
    if voz in FABRICA:
        return Path(__file__).parent / "voces" / f"{voz[6:]}.flac"
    if voz in mias():
        return _casa() / "voces" / f"{voz[4:]}.wav"
    raise KeyError("Esa voz ya no está")


def listo() -> bool:
    """Is the engine up with the model loaded? Asking also keeps it awake."""
    import httpx

    try:
        return bool(httpx.get(URL + "/vivo", headers=CAB, timeout=2).json()["listo"])
    except Exception:
        return False


def arranca() -> bool:
    """Start the engine if it isn't running (~1 minute to load; 2 the first time). True when ready."""
    if listo():
        return True
    if not instalado():
        return False
    with _LOCK:
        import socket

        with socket.socket() as s:
            s.settimeout(0.5)
            if s.connect_ex(("127.0.0.1", PUERTO)) == 0:  # up, still loading
                return False
        if time.time() - _ULTIMO[0] < 60:  # it has just been started, or it failed: don't insist
            return False
        _ULTIMO[0] = time.time()
        log.info("Starting the natural voices")
        with open(_casa() / "voz-local.log", "wb") as out:
            _MOTOR[:] = [subprocess.Popen(
                [str(_py()), str(Path(__file__).with_name("cacharro_voz_motor.py")), str(PUERTO), str(os.getpid())],
                stdout=out, stderr=out, creationflags=NOWIN, cwd=str(_casa()),
                env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": ""},
            )]
    return False


def para() -> None:
    """Close the engine this app started: it holds ~6 GB of the graphics card (game mode)."""
    while _MOTOR:
        _MOTOR.pop().terminate()
    _ULTIMO[0] = 0.0


def espera(segundos: float = 90) -> bool:
    fin = time.time() + segundos
    while time.time() < fin:
        if arranca():
            return True
        time.sleep(1)
    return False


def trozos(texto: str, voz: str):
    """(sample rate, generator of float32 pieces, seconds to get ahead before playing). Raises if the engine isn't ready."""
    import httpx

    ref = _ref(voz)
    if not arranca():
        raise RuntimeError("the natural voices aren't ready yet")
    c = httpx.Client(timeout=httpx.Timeout(30, connect=3))
    try:
        r = c.send(c.build_request("POST", URL + "/decir", headers=CAB, json={"texto": texto, "ref": str(ref)}), stream=True)
        r.raise_for_status()
        sr, ritmo = int(r.headers["X-Rate"]), float(r.headers["X-Ritmo"])
        if ritmo > 3:
            log.info("The graphics card is very busy (%.1f)", ritmo)
        # about 17 letters a second: what's missing when it is made slower than it is said
        ventaja = 0.4 + max(0.0, 1.1 - 1 / ritmo) * len(texto) / 17
    except BaseException:
        c.close()
        raise

    def saca():
        resto = b""
        try:
            for b in r.iter_bytes():
                resto += b
                n = len(resto) // 2 * 2
                if n:
                    yield np.frombuffer(resto[:n], "<i2").astype(np.float32) / 32768
                    resto = resto[n:]
        finally:
            r.close()
            c.close()

    return sr, saca(), ventaja


def anadir(nombre: str, datos: bytes) -> str:
    """Keep the user's audio as a voice; ValueError says, in Spanish, what's wrong with it."""
    from faster_whisper.audio import decode_audio
    import soundfile as sf

    from ultron.cacharro_censura import hay

    nombre = " ".join(re.sub(r"[^\w\s\-]", "", nombre).split())[:30]
    if not nombre:
        raise ValueError("Ponle un nombre a la voz.")
    if hay(nombre):
        raise ValueError("Esa palabra está censurada. Elige otro nombre.")
    sr = 24000
    try:
        x = decode_audio(io.BytesIO(datos), sampling_rate=sr)
    except Exception as exc:
        raise ValueError("No puedo leer ese archivo. Prueba con un MP3, WAV, M4A u OGG.") from exc
    x = np.asarray(x, np.float32)
    x = _mejor_trozo(x, sr)
    if x is None:
        raise ValueError("Hacen falta al menos 4 segundos de voz clara. Lo ideal son de 10 a 20.")
    with _LOCK:
        d = _indice()
        if len(d) >= 30:
            raise ValueError("Ya tienes 30 voces. Borra alguna antes.")
        k = secrets.token_hex(4)
        (_casa() / "voces").mkdir(parents=True, exist_ok=True)
        sf.write(_casa() / "voces" / f"{k}.wav", x, sr, subtype="PCM_16")
        _guarda({k: nombre, **d})
    return f"mia:{k}"


def _mejor_trozo(x: np.ndarray, sr: int, maximo: float = 15.0) -> np.ndarray | None:
    """Up to 15 s with voice, without the silence around it and cut at a pause."""
    paso = sr // 50
    n = len(x) // paso
    if not n:
        return None
    nivel = np.sqrt((x[: n * paso].reshape(n, paso) ** 2).mean(1))
    voz = nivel > max(0.004, 0.12 * float(np.percentile(nivel, 95)))
    if voz.sum() < 3 * 50:  # 3 s of actual voice
        return None
    a, b = np.flatnonzero(voz)[[0, -1]]
    fin = min(b, a + int(maximo * 50))
    if fin < b:  # cut at the last pause after the first 6 s, not in the middle of a word
        pausas = [i for i in range(a + 300, fin) if not voz[i - 5 : i + 5].any()]
        fin = pausas[-1] if pausas else fin
    y = x[max(0, a - 5) * paso : (fin + 8) * paso]
    if len(y) < 4 * sr:
        return None
    return y / (float(np.abs(y).max()) or 1.0) * 0.8


def borrar(voz: str) -> None:
    with _LOCK:
        d = _indice()
        if d.pop(voz[4:], None) is None:
            raise KeyError(voz)
        _guarda(d)
        (_casa() / "voces" / f"{voz[4:]}.wav").unlink(missing_ok=True)


def grafica() -> int:
    """Memory of the NVIDIA card in MB; 0 = there isn't one."""
    try:
        o = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=8, creationflags=NOWIN).stdout
        return max(int(v) for v in o.split())
    except Exception:
        return 0


def instalar() -> None:
    """In the background: its own Python with PyTorch, and the model (~10 GB). ESTADO says how it goes."""
    import shutil
    import sys

    if ESTADO["paso"]:
        return
    if grafica() < 7500:
        raise ValueError("Hace falta una tarjeta gráfica NVIDIA con 8 GB o más, y este ordenador no la tiene.")
    if shutil.disk_usage(_casa()).free < 16e9:
        raise ValueError("Hacen falta 16 GB libres en el disco.")
    ESTADO.update(paso="Preparando…", error="")

    def corre():
        d = _casa() / "voz-local"
        pip = [str(_py()), "-m", "pip", "install", "-q", "--disable-pip-version-check"]
        try:
            with open(_casa() / "voz-local-instalar.log", "ab") as out:
                for paso, cmd in (
                    ("Preparando (1 de 4)…", [sys.executable.replace("pythonw", "python"), "-m", "venv", str(d)]),
                    ("Descargando el motor (2 de 4)…", [*pip, "torch==2.14.1", "torchaudio==2.11.0", "--index-url", "https://download.pytorch.org/whl/cu126"]),
                    ("Instalando (3 de 4)…", [*pip, "voxcpm==2.0.3", "transformers==5.27.1", "triton-windows==3.9.0.post30", "soundfile"]),
                    ("Descargando las voces, unos 5 GB (4 de 4)…", [str(_py()), "-c", "from huggingface_hub import snapshot_download as s; s('openbmb/VoxCPM2')"]),
                ):
                    ESTADO["paso"] = paso
                    subprocess.run(cmd, check=True, stdout=out, stderr=out, creationflags=NOWIN)
            (d / "listo").write_text("1")
        except Exception as exc:
            log.warning("Installing the natural voices failed: %s", exc)
            ESTADO["error"] = "No se ha podido instalar. Mira tu conexión y vuelve a intentarlo."
        finally:
            ESTADO["paso"] = ""

    threading.Thread(target=corre, daemon=True, name="cacharro-voz-instalar").start()


if __name__ == "__main__":
    sr = 24000
    t = np.arange(sr * 30) / sr
    habla = (np.sin(2 * np.pi * 180 * t) * 0.3 * ((t % 3) < 2.5)).astype(np.float32)
    y = _mejor_trozo(np.concatenate([np.zeros(sr * 2, np.float32), habla]), sr)
    assert y is not None and 6 < len(y) / sr <= 15.5 and abs(np.abs(y).max() - 0.8) < 0.01, len(y) / sr
    assert _mejor_trozo(np.zeros(sr * 9, np.float32), sr) is None
    assert _mejor_trozo(habla[: sr * 2], sr) is None
    assert all(_ref(k).exists() for k in FABRICA)
    print("voz local ok")
