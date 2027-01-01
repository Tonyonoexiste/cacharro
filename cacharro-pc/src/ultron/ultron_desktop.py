"""Ultron desktop app: a tray icon that keeps Ultron running in the background
and always listening for "Ultron".

Run:  %USERPROFILE%\\.openjarvis\\venv\\Scripts\\pythonw.exe -m ultron.ultron_desktop
(the tray menu can also make it start with Windows).

Privacy by design:
- Microphone audio never leaves this PC. The wake word (openWakeWord) and
  speech-to-text (faster-whisper) both run locally. Only the sentence you say
  after "Ultron" is sent, as text, to the Ultron server on 127.0.0.1.
- After a reply Ultron listens for a follow-up for a few seconds only, so
  nearby conversation isn't transcribed and sent to the cloud.
- "Private voice" in the tray speaks with the offline Windows voice, so reply
  text isn't sent to Microsoft's online neural voice either.
- The mic pauses while the HUD page is listening (no double answers), and
  "Listening" in the tray turns it off completely.
"""

from __future__ import annotations

import collections
import ctypes
import gc
import json
import logging
import math
import os
import queue
import re
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

if __name__ == "__main__" and not {"--child", "--check"} & set(sys.argv):
    # Cacharro: the process that only watches over the app needs nothing of what follows.
    from ultron.cacharro_guardian import vigila

    vigila()
    sys.exit()

# Cacharro: numpy sets aside ~25 MB per processor thread (640 MB here) for sums it never does.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import httpx
import numpy as np

from ultron import cacharro_caracter, cacharro_censura, cacharro_gestos, cacharro_imagen, cacharro_juego, cacharro_ligero, cacharro_nombre, cacharro_rapido, cacharro_voz_local, voice_id
from ultron.core.paths import get_config_dir

# Cacharro: the venv may live outside the code folder (e.g. %USERPROFILE%\.openjarvis\venv,
# away from OneDrive), so the helpers come from the Python running this file.
BIN = Path(sys.executable).parent
ROOT = Path(__file__).resolve().parents[2]
HOME_DIR = get_config_dir()
KEYS = HOME_DIR / "cloud-keys.env"
SETTINGS = HOME_DIR / "desktop.json"
API = "http://127.0.0.1:8000"
HUD_PORT = 5173  # ensure_services moves API/HUD to free ports if other apps hold these
HUD = "http://localhost:5173/ultron"  # vite binds IPv6 localhost; 127.0.0.1 gives a network error
SR = 16000
CHUNK = 1280  # 80 ms, openWakeWord's frame size
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

log = logging.getLogger("ultron.desktop")

_DEFAULTS = {
    "listening": True,
    "private_voice": False,
    "mic": "",
    "voice": "",  # "" = Ultron voice
    "wake_threshold": 0.5,
    "follow_up_s": 6,
    "pause_s": 0.75,  # Cacharro: silence that ends a request (was 1.1 s, then 0.9)
}
_HALLUCINATION = re.compile(
    r"^\W*(thank you|thanks for watching|you|bye|\.+|okay|gracias|gracias por ver( el v[ií]deo)?|adi[oó]s|subt[ií]tulos.*|amara\.org.*|m[uú]sica)\W*$",
    re.I,
)
_STOP_START = re.compile(
    r"^\W*(stop|para|p[aá]rate|basta|calla|c[aá]llate|silencio|cancela|vale ya|ya est[aá])\b", re.I
)
_STOP = re.compile(
    r"^\W*(stop|wait|enough|quiet|shut up|cancel|para|p[aá]rate|espera|basta|calla|c[aá]llate|silencio|cancela|d[eé]jalo)\b\W*$",
    re.I,
)
_STT_HINTS = "Oye {}. Gmail, correo, Telegram, calendario, recordatorio, YouTube, Chrome, Spotify, WhatsApp, volumen."
LANG = os.environ.get("CACHARRO_LANG", "es")


def _ding() -> None:
    """Cacharro: a short soft two-note beep when it hears its name (so you know it listens)."""
    if os.environ.get("CACHARRO_PITIDO", "1") != "1":
        return
    try:
        import wave
        import winsound

        f = HOME_DIR / "escucho.wav"
        if not f.exists():
            sr = 22050
            t = np.arange(int(sr * 0.07)) / sr
            env = np.minimum(1, np.minimum(t, t[::-1]) / 0.01)
            tone = np.concatenate([np.sin(2 * np.pi * 880 * t) * env, np.sin(2 * np.pi * 1320 * t) * env])
            with wave.open(str(f), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(sr)
                w.writeframes((tone * 0.25 * 32767).astype("<i2").tobytes())
        winsound.PlaySound(str(f), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except Exception:
        log.debug("ding failed", exc_info=True)
_VIRTUAL = re.compile(
    r"virtual|oculus|vad|stereo mix|sound mapper|hands-free|cable|voicemeeter", re.I
)


# -- settings / environment --------------------------------------------------------


def load_settings() -> dict:
    try:
        s = {**_DEFAULTS, **json.loads(SETTINGS.read_text(encoding="utf-8"))}
        if s["voice"] == "en-GB-RyanNeural":  # the old Ultron voice -> Ultron's
            s["voice"] = ""
        if s.get("follow_up_s") == 8:  # Cacharro: the old default
            s["follow_up_s"] = 6
        if s.get("pause_s") in (1.1, 0.9):  # Cacharro: the old defaults -> the snappier one
            s["pause_s"] = 0.75
        return s
    except (OSError, ValueError):
        return dict(_DEFAULTS)


def save_settings(s: dict) -> None:
    SETTINGS.write_text(json.dumps(s, indent=1), encoding="utf-8")


def load_env() -> None:
    """Same environment as 'Start Ultron.cmd' (keys stay in memory, never logged)."""
    for k, v in {
        "OMNIROUTE_SERVER_HOST": "127.0.0.1",
        "ULTRON_NUM_CTX": "8192",
        "ULTRON_NUM_GPU": "999",
        "UV_NO_SYNC": "1",
    }.items():
        os.environ.setdefault(k, v)
    os.environ["PATH"] += os.pathsep + r"C:\Program Files\eSpeak NG"
    try:
        for line in KEYS.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if v.strip():
                    os.environ[k.strip()] = v.strip()
    except OSError:
        log.warning("No key file at %s", KEYS)


def _port_open(port: int) -> bool:
    # "localhost" resolves to both ::1 and 127.0.0.1, so this sees a server
    # bound to either family. Vite (the HUD) binds IPv6 localhost only, so a
    # 127.0.0.1-only check would wrongly report it down and open a dead URL.
    try:
        socket.create_connection(("localhost", port), 0.5).close()
        return True
    except OSError:
        return False


_CHILDREN: list[subprocess.Popen] = []


def _is_ultron(port: int) -> bool:
    try:
        return (
            "available"
            in httpx.get(f"http://127.0.0.1:{port}/v1/speech/health", timeout=2).json()
        )
    except (httpx.HTTPError, ValueError, TypeError):
        return False


def _is_hud(port: int) -> bool:
    try:
        return (
            "<title>Ultron</title>"
            in httpx.get(f"http://localhost:{port}/", timeout=2).text
        )
    except httpx.HTTPError:
        return False


def _pick_port(first: int, ours, env: str) -> int:
    """`first`, unless another app already holds it: then the next free port. `env` pins it."""
    if os.environ.get(env, "").isdigit():
        return int(os.environ[env])
    for port in range(first, first + 10):
        if not _port_open(port) or ours(port):
            return port
    return first


def _api_port() -> int:
    return _pick_port(8000, _is_ultron, "ULTRON_API_PORT")


def _uses_local_omniroute() -> bool:
    """False when OMNIROUTE_URL points elsewhere or ULTRON_PROVIDER skips OmniRoute."""
    # Cacharro: Gemini por defecto; solo ULTRON_PROVIDER=omniroute usa OmniRoute.
    if os.environ.get("ULTRON_PROVIDER", "gemini").strip().lower() != "omniroute":
        return False
    url = urlparse(os.environ.get("OMNIROUTE_URL", "http://127.0.0.1:20128"))
    return url.hostname in ("127.0.0.1", "localhost", "::1") and url.port == 20128


def ensure_services() -> None:
    """Start OmniRoute and the Ultron server (hidden) unless already running."""
    global API, HUD, HUD_PORT
    registro = HOME_DIR / "desktop-services.log"
    try:  # Cacharro: it only ever grew; past 5 MB start again, keeping the last one
        if registro.stat().st_size > 5 << 20:
            registro.replace(registro.with_suffix(".old.log"))
    except OSError:
        pass
    out = open(registro, "ab")  # noqa: SIM115 -- lives as long as the children
    if _uses_local_omniroute() and not _port_open(20128):
        omni = Path(os.environ.get("APPDATA", "")) / "npm" / "omniroute.cmd"
        log.info("Starting OmniRoute")
        _CHILDREN.append(
            subprocess.Popen(
                [str(omni), "--no-open"],  # nosemgrep
                cwd=Path.home(),
                stdout=out,
                stderr=out,
                creationflags=NOWIN,
            )
        )
    port = _api_port()
    API = f"http://127.0.0.1:{port}"
    HUD_PORT = _pick_port(5173, _is_hud, "ULTRON_HUD_PORT")
    HUD = f"http://localhost:{HUD_PORT}/ultron"
    if (port, HUD_PORT) != (8000, 5173):
        log.info(
            "Default ports are used by another app; Ultron uses API %d, HUD %d",
            port,
            HUD_PORT,
        )
    # The server runs straight from Ultron's own Python: `ultron gui` would start it
    # through `uv`, which isn't installed everywhere ("uv is required"), so the HUD
    # alone goes through `ultron gui --no-server`.
    if not _port_open(port):
        log.info("Starting Ultron server")
        _CHILDREN.append(
            subprocess.Popen(
                [str(BIN / "python.exe"), "-m", "ultron.cli"]
                + ["serve", "--port", str(port)]
                # Cacharro: escucha en la red para la app del móvil (con clave).
                + (["--host", "0.0.0.0"] if os.environ.get("CACHARRO_REMOTO", "1") == "1" else []),
                cwd=ROOT,
                stdout=out,
                stderr=out,
                creationflags=NOWIN,
            )
        )
    if os.environ.get("CACHARRO_HUD", "0") == "1":
        _start_hud()
    for _ in range(180):
        # Cacharro: con Gemini no hay OmniRoute que esperar.
        if (_port_open(20128) or not _uses_local_omniroute()) and _port_open(port):
            return
        time.sleep(1)
    log.warning("Services did not come up in time")


def _start_hud() -> None:
    """OpenUltron's old panel (Node.js, ~190 MB). Cacharro has its own window, so this only
    starts when something opens the panel (or with CACHARRO_HUD=1)."""
    if _is_hud(HUD_PORT):
        return
    log.info("Starting Ultron HUD")
    out = open(HOME_DIR / "desktop-services.log", "ab")  # noqa: SIM115 -- lives as long as the child
    _CHILDREN.append(
        subprocess.Popen(
            [
                str(BIN / "ultron.exe"),
                "gui",
                "--no-browser",
                "--no-server",
                "--api-port",
                str(urlparse(API).port),
                "--frontend-port",
                str(HUD_PORT),
            ],
            cwd=ROOT,
            stdout=out,
            stderr=out,
            creationflags=NOWIN,
        )
    )


def stop_server() -> None:
    """Stop Ultron's own server on its port (to load new code), whoever started it."""
    import psutil

    port = int(API.rsplit(":", 1)[1])
    for c in psutil.net_connections("tcp"):
        if c.laddr and c.laddr.port == port and c.status == "LISTEN" and c.pid:
            try:
                proc = psutil.Process(c.pid)
                if "ultron.cli" in " ".join(proc.cmdline()):  # never another app's
                    for parent in proc.parents():  # the venv launcher above it
                        if "ultron.cli" in " ".join(parent.cmdline()):
                            parent.terminate()
                    for child in proc.children(recursive=True):  # e.g. a self-dev agent
                        child.terminate()
                    proc.terminate()
            except psutil.Error:
                pass


def stop_services() -> None:
    import psutil

    for p in _CHILDREN:
        try:
            for c in psutil.Process(p.pid).children(recursive=True):
                c.terminate()
            p.terminate()
        except psutil.Error:
            pass


def set_autostart(on: bool) -> None:
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if on:
            exe = BIN / "pythonw.exe"
            winreg.SetValueEx(
                k, "Ultron", 0, winreg.REG_SZ, f'"{exe}" -m ultron.ultron_desktop'
            )
        else:
            try:
                winreg.DeleteValue(k, "Ultron")
            except FileNotFoundError:
                pass


def autostart_on() -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "Ultron")
            return True
    except OSError:
        return False


# -- presence ------------------------------------------------------------------------------


def report_state(state: str, pregunta: bool = False) -> None:
    """Tell the API our voice state, so the humanoid look in the Ultron window follows it."""

    def post():
        try:
            httpx.post(f"{API}/v1/ultron/presence", json={"state": state, "pregunta": pregunta}, timeout=2)
        except Exception:
            pass

    threading.Thread(target=post, daemon=True).start()


# -- voice out ------------------------------------------------------------------------

# PortAudio is reset after a mic error; playback must not run while that happens.
AUDIO_LOCK = threading.Lock()


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9']+", text.lower()) if len(w) > 2]


def is_echo(heard: str, said: list[str]) -> bool:
    """Most of what was heard is words Ultron just spoke."""
    words, spoken = _words(heard), set(_words(" ".join(said)))
    return len(words) >= 2 and sum(w in spoken for w in words) >= 0.7 * len(words)


def is_barge_in(heard: str, said: list[str]) -> bool:
    """The user talking over Ultron: 3+ real words, under 30% of them its own. Whisper
    invents words from short noise ("I'm sorry, I'm sorry"), so two isn't enough."""
    words, spoken = _words(heard), set(_words(" ".join(said)))
    return len(words) >= 3 and sum(w in spoken for w in words) < 0.3 * len(words)


class Mouth:
    """Speaks sentences in order on its own thread; stop() cuts it off at once."""

    def __init__(self, settings: dict):
        self.s = settings
        self.q: queue.Queue[tuple[int, str]] = queue.Queue()
        # Sentences are synthesized one ahead of playback, so there's no gap between them.
        self.ready: queue.Queue[tuple[int, str, object]] = queue.Queue()
        self.gen = 0
        self.busy = False
        self.en_juego = False  # Cacharro: game mode: no voices made on the graphics card
        self.last_spoke = 0.0
        self.pregunta = False  # Cacharro: what it is saying now ends in a question
        self.level: float | None = None  # Cacharro: how loud it is speaking now, 0..1 (moves the picture's mouth)
        self.said: collections.deque = collections.deque(maxlen=8)  # (time, sentence)
        self._sapi = None
        from ultron import ultron_voice

        ultron_voice.warm()  # so the first reply isn't held up by scipy's import
        threading.Thread(target=self._synth, daemon=True, name="ultron-voice").start()
        threading.Thread(target=self._loop, daemon=True, name="ultron-mouth").start()

    def say(self, text: str) -> None:
        from ultron.ultron_voice import hablable

        text = hablable(cacharro_censura.tapa(text))  # Cacharro: no emojis or asterisks read aloud
        if re.search(r"[a-z0-9]", text, re.I):
            self.q.put((self.gen, text))

    def stop(self) -> None:
        # Cacharro: only bump the generation; the mouth thread notices within ~40 ms and
        # closes its own stream. Calling sd.stop() from the listening thread while the
        # mouth thread played crashed the whole app (0xc0000005 / 0xc0000374).
        self.gen += 1
        if self._sapi is not None:
            try:
                self._sapi.Speak("", 3)  # SVSFlagsAsync | SVSFPurgeBeforeSpeak
            except Exception:
                pass

    def echo(self, heard: str) -> bool:
        """True when the mic only caught Ultron's own recent words (the desktop mic has no echo cancelling)."""
        return is_echo(heard, [t for at, t in self.said if time.time() - at < 20])

    @property
    def speaking(self) -> bool:
        return self.busy or not self.q.empty() or not self.ready.empty()

    def _edge(self, text: str) -> np.ndarray | None:
        from ultron import ultron_voice

        return ultron_voice.synth(text, self.s.get("voice") or None)

    def _local(self, text: str, gen: int) -> None:
        import comtypes.client

        if self._sapi is None:
            self._sapi = comtypes.client.CreateObject("SAPI.SpVoice")
        self._sapi.Speak(text, 1)  # async
        while gen == self.gen and not self._sapi.WaitUntilDone(100):
            pass

    def _synth(self) -> None:
        while True:
            gen, text = self.q.get()
            if gen != self.gen:
                continue
            audio = None
            if self._natural(gen, text):
                continue
            if not self.s["private_voice"]:
                try:
                    audio = self._edge(text)
                except Exception as exc:
                    log.warning(
                        "Online voice failed (%s); using the offline voice",
                        type(exc).__name__,
                    )
            self.ready.put((gen, text, audio))

    def _natural(self, gen: int, text: str) -> bool:
        """Cacharro: play the voice while it is still being made (on this PC) or arriving."""
        from ultron import cacharro_voz_local as local

        voz = self.s.get("voice")
        if float(os.environ.get("ULTRON_FX", "0") or 0) > 0 or self.s["private_voice"]:
            return False
        llega: queue.Queue = queue.Queue()
        try:
            if local.es_local(voz):
                if self.en_juego:
                    return False
                sr, trozos, ventaja = local.trozos(text, voz)
            else:  # the online voice, also as it arrives
                from ultron import ultron_voice

                if (viene := ultron_voice.llegando(text, voz or None)) is None:
                    return False
                (sr, trozos), ventaja = viene, 0.3
            llega.put(next(trozos))
        except Exception as exc:
            log.info("Voice not ready as it arrives (%s)", exc)
            return False  # synth() picks a normal one
        self.ready.put((gen, text, (llega, sr, ventaja)))
        try:
            for x in trozos:
                if gen != self.gen:
                    break
                llega.put(x)
        except Exception as exc:
            log.warning("Natural voice cut short: %s", type(exc).__name__)
        finally:
            trozos.close()
            llega.put(None)
        return True

    def _play_llegando(self, llega: queue.Queue, sr: int, ventaja: float, gen: int) -> None:
        import sounddevice as sd

        previo, n, fin = [], 0, False
        while n < ventaja * sr and not fin and gen == self.gen:  # a cushion, so it doesn't stutter
            x = llega.get(timeout=30)
            fin = x is None
            if not fin:
                previo.append(x)
                n += len(x)
        block = sr // 25
        with AUDIO_LOCK, sd.OutputStream(samplerate=sr, channels=1, dtype="float32") as out:
            while gen == self.gen:
                x = previo.pop(0) if previo else (None if fin else llega.get(timeout=30))
                if x is None:
                    break
                for i in range(0, len(x), block):
                    if gen != self.gen:
                        break
                    part = x[i : i + block]
                    self.level = min(1.0, float(np.sqrt(np.mean(part**2))) * 6)
                    out.write(np.ascontiguousarray(part[:, None]))

    def _play(self, audio, gen: int) -> None:
        if isinstance(audio[0], queue.Queue):
            return self._play_llegando(*audio, gen)
        import sounddevice as sd

        data, sr = audio
        data = np.asarray(data, np.float32)
        if data.ndim == 1:
            data = data[:, None]
        block = sr // 25  # 40 ms: how fast "stop" takes effect
        with AUDIO_LOCK, sd.OutputStream(samplerate=sr, channels=data.shape[1], dtype="float32") as out:
            for i in range(0, len(data), block):
                if gen != self.gen:
                    break
                part = data[i : i + block]
                self.level = min(1.0, float(np.sqrt(np.mean(part**2))) * 6)
                out.write(np.ascontiguousarray(part))

    def _loop(self) -> None:
        import comtypes
        import sounddevice as sd

        comtypes.CoInitialize()
        while True:
            gen, text, audio = self.ready.get()
            if gen != self.gen:
                continue
            self.busy = True
            self.pregunta = text.rstrip(" \"»)").endswith("?")
            self.said.append((time.time(), text))
            try:
                if gen == self.gen:
                    if audio is not None:
                        self._play(audio, gen)
                    else:
                        self._local(text, gen)
            except Exception:
                log.warning("Speaking failed", exc_info=True)
            finally:
                self.busy = self.pregunta = False
                self.level = None
                self.last_spoke = time.time()


# -- brain --------------------------------------------------------------------------------


def _persona(text: str) -> str:
    from ultron.engine.openai_compat_engines import OmniRouteEngine

    text = OmniRouteEngine._persona(text)
    text = cacharro_nombre.poner(text)
    creator = os.environ.get("ULTRON_CREATOR", "").strip()
    if creator:  # swapped in on this PC only, right before speaking
        text = re.sub(
            r"\bcreated by (my|your) creator\b",
            f"created by {creator}",
            text,
            flags=re.I,
        )
    return text


class Brain:
    SYSTEM = (
        "Eres Cacharro, el asistente personal del usuario, como Jarvis pero en casa. "
        "Hablas en español de España, con calma, seguridad, precisión y un punto de humor. "
        "Hablas en voz alta: responde en una a tres frases cortas, como quien charla con un amigo, "
        "sin listas, emojis, asteriscos ni markdown."
    )

    def __init__(self, mouth: Mouth):
        self.mouth = mouth
        self.history: list[dict] = []
        self.gesto = lambda: None  # called when an answer starts

    def ask(self, text: str, on_text=None) -> str:
        self.history.append({"role": "user", "content": text})
        messages = [
            {"role": "system", "content": cacharro_nombre.poner(self.SYSTEM) + cacharro_caracter.para_la_ia()},
            {"role": "user", "content": "¿Quién eres?"},
            {
                "role": "assistant",
                "content": f"Soy {cacharro_nombre.nombre()}, tu asistente personal. ¿En qué te ayudo?",
            },
            *self.history[-12:],
        ]
        gen = self.mouth.gen
        full = pending = ""
        said = False
        try:
            with httpx.stream(
                "POST",
                f"{API}/v1/ultron/reply/stream",
                timeout=180,
                json={"conversation_id": "desktop", "messages": messages},
            ) as r:
                r.raise_for_status()
                for delta in r.iter_text():
                    if gen != self.mouth.gen:  # interrupted
                        break
                    if not full:  # the AI may have found a feeling in it
                        self.gesto()
                    full += delta
                    pending += delta
                    # Cacharro: the first sentence at once (a fast start); after that whole
                    # groups of sentences, so the voice flows instead of stopping at each dot.
                    while m := re.match(
                        r"^([\s\S]*?[.!?…।])(?<!\b\d\.)(\s+)" if not said else r"^([\s\S]{140,}?[.!?…।])(?<!\b\d\.)(\s+)",
                        pending,
                    ):
                        self.mouth.say(_persona(m.group(1)))
                        pending = pending[m.end() :]
                        said = True
        except Exception as exc:
            log.warning("Brain request failed: %s", exc)
            full = full or "Perdona, ahora mismo no consigo conectar con mi cerebro."
            pending = pending or full
        if gen == self.mouth.gen:
            self.mouth.say(_persona(pending))
        # History goes back to the cloud, so it keeps "my creator" (no name).
        self.history.append({"role": "assistant", "content": full.strip()})
        return full


# -- ears ------------------------------------------------------------------------------------


def pick_mic(wanted: str) -> int | None:
    import sounddevice as sd

    mme = next(i for i, h in enumerate(sd.query_hostapis()) if h["name"] == "MME")
    mics = [
        (i, d["name"])
        for i, d in enumerate(sd.query_devices())
        if d["max_input_channels"] > 0 and d["hostapi"] == mme
    ]
    if wanted:
        hit = next((i for i, n in mics if wanted.lower() in n.lower()), None)
        if hit is not None:
            return hit
    default = sd.default.device[0]
    if (
        default is not None
        and default >= 0
        and not _VIRTUAL.search(sd.query_devices(default)["name"])
    ):
        return default
    return next((i for i, n in mics if not _VIRTUAL.search(n)), None)


def list_mics() -> list[str]:
    import sounddevice as sd

    mme = next(i for i, h in enumerate(sd.query_hostapis()) if h["name"] == "MME")
    return [
        d["name"]
        for d in sd.query_devices()
        if d["max_input_channels"] > 0
        and d["hostapi"] == mme
        and not _VIRTUAL.search(d["name"])
    ]


# "Learn my voice" opens the voice setup in the window (recording there, never by ear:
# by ear it learned Ultron's own prompts). The server answers it and "forget my voice".
_LEARN = re.compile(
    r"\b((learn|train on|record|set up|remember) my voice|(aprende|graba|memoriza|recuerda|configura) mi voz)\b",
    re.I,
)


def espera_respuesta(dicho: str, jugando: bool = False) -> bool:
    """Does what it said need an answer? Only then it listens without its name for a moment.
    Not a courtesy ("¿necesitas algo más?"); while playing, only a yes or no to do something,
    because whoever is talking is probably talking to their friends."""
    dicho = dicho.strip()
    if re.search(r"di s[ií] o cancela\W*$", dicho, re.I):
        return True
    ultima = re.split(r"(?<=[.!?…])\s+", dicho)[-1]
    return dicho.endswith("?") and not jugando and not re.search(
        r"algo m[aá]s|otra cosa|(te|le) (puedo )?(ayud|echo una mano)|puedo (ayudar|hacer)|en qu[eé]|y t[uú]\b|necesitas|qu[eé] tal", ultima, re.I
    )


class Ears:
    def __init__(self, app: UltronApp):
        self.app = app
        self.restart = threading.Event()
        from concurrent.futures import Future, ThreadPoolExecutor

        self._oido = ThreadPoolExecutor(1, "cacharro-oido")
        self._trabajo: Future = Future()  # the last early transcription
        self._trabajo.set_result("")

    def _models(self, juego: bool = False):
        from faster_whisper import WhisperModel

        if juego:  # Cacharro: nothing on the graphics card while playing, and only while somebody talks
            self.gpu = False
            wake = WhisperModel("base", device="cpu", compute_type="int8", cpu_threads=4)
            # base got half of the orders wrong with a real microphone; small takes ~1 s and doesn't
            stt = WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=8)
            log.info("Game mode: speech recognition on the CPU")
            return wake, stt

        # No ready-made offline "Cacharro" detector exists, so Whisper checks the first moment
        # of every burst of speech, then hears the rest.
        # Cacharro: modelos multilingües (los ".en" solo entienden inglés).
        self.gpu = False
        # Cacharro: with an NVIDIA card, large-v3-turbo on the GPU (~0.6 s, far fewer
        # mishearings than base); without one (or if CUDA fails), base on the CPU.
        if os.environ.get("CACHARRO_GPU", "1") == "1":
            try:
                import glob
                import site

                for sp in site.getsitepackages():
                    for d in glob.glob(os.path.join(sp, "nvidia", "*", "bin")):
                        os.add_dll_directory(d)
                        os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
                import ctranslate2

                if ctranslate2.get_cuda_device_count() > 0:
                    stt = WhisperModel(
                        os.environ.get("ULTRON_DESKTOP_STT_GPU", "large-v3-turbo"),
                        device="cuda",
                        # half the graphics memory of float16 (0.9 GB, not 1.8), same speed and text
                        compute_type="int8_float16",
                    )
                    stt.transcribe(np.zeros(16000, np.float32), language=LANG)  # loads the CUDA libraries now
                    self.gpu = True
                    log.info("Speech recognition on the GPU")
                    return None, stt  # the big model also checks for the name: no tiny one
            except Exception:
                log.warning("GPU speech recognition unavailable; using the CPU", exc_info=True)
        stt = WhisperModel(
            os.environ.get("ULTRON_DESKTOP_STT", "base"),
            device="cpu",
            compute_type="int8",
        )
        return stt, stt

    @staticmethod
    def burst_text(wake, audio: np.ndarray) -> str:
        segs, _ = wake.transcribe(
            audio,
            language=LANG,
            beam_size=1,
            # never its name as a hint (hotwords): with it, any noise came out as "Cacharro"
            without_timestamps=True,
        )
        heard = " ".join(seg.text for seg in segs)
        log.info("Burst: %r", heard.strip()[:80])
        return heard

    def run(self) -> None:
        import sounddevice as sd

        ligero = self.app.juego.activo
        wake, stt = self._models(ligero)
        log.info("Ears ready")
        voice_id.ensure_model()  # first start: fetch it now, for the voice setup
        while True:
            self.restart.clear()
            if self.app.juego.activo != ligero:
                ligero = self.app.juego.activo
                if self.gpu or not ligero:  # without an NVIDIA card there is nothing to free
                    wake = stt = None  # frees the graphics card before loading the other one
                    gc.collect()
                    try:
                        wake, stt = self._models(ligero)
                    except Exception:  # the game may have taken it all: keep hearing with the CPU
                        log.exception("Couldn't switch the ears; using the small model")
                        wake, stt = self._models(True)
                    cacharro_ligero.suelta()
            dev = pick_mic(self.app.s["mic"])
            try:
                with sd.InputStream(
                    samplerate=SR,
                    channels=1,
                    dtype="int16",
                    blocksize=CHUNK,
                    device=dev,
                ) as stream:
                    log.info(
                        "Listening on %s",
                        sd.query_devices(dev)["name"]
                        if dev is not None
                        else "default mic",
                    )
                    self._loop(stream, wake, stt)
            except Exception:
                log.warning("Microphone error; retrying in 5 s", exc_info=True)
                self.app.set_state("error")
                time.sleep(5)
                # A dead stream (device reset, sleep, a mic unplugged) leaves PortAudio in a bad
                # state; reopening on top of it can corrupt memory and kill the app. Start it fresh.
                try:
                    with AUDIO_LOCK:
                        sd._terminate()
                        sd._initialize()
                except Exception:
                    log.warning("Audio reset failed", exc_info=True)

    def _loop(self, stream, wake, stt) -> None:
        s = self.app.s
        mouth = self.app.mouth
        noise = 300.0
        # The 0.4 s before the trigger: the soft start of "Ul-tron" is under the
        # loudness bar, and Whisper hears nothing without it.
        pre: collections.deque = collections.deque(maxlen=5)
        cortada, calladas = False, 99  # Cacharro: the last burst was cut mid-sentence; quiet chunks since
        while not self.restart.is_set():
            chunk = stream.read(CHUNK)[0][:, 0]
            if not s["listening"] or self.app.hud_listening:
                self.app.set_state("paused")
                continue
            level = float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))
            follow = (
                not mouth.speaking
                and time.time() - mouth.last_spoke < s["follow_up_s"]
                and self.app.conversing
            )
            # While Ultron talks (and for the room's echo just after) its own voice reaches the
            # mic, so only a much louder voice counts.
            echoing = mouth.speaking or time.time() - mouth.last_spoke < 0.6
            loud = level > max(noise * (6 if echoing else 3), 500 if echoing else 320)
            if follow and loud:
                self.app.set_state("hearing")
                self._hear(stream, stt, [*pre, chunk], noise, wake_word=False)
                pre.clear()
            elif loud:
                # Cacharro: a burst that carries on from one cut at its longest is the middle of a
                # sentence ("…que yo le he dicho cacharro"): never a call. After any pause, it can be.
                fresh = not cortada or calladas >= 5
                calladas = 0
                frames, quiet, peak = [chunk], 0, level
                # Up to 1.6 s, or until 0.48 s of silence. Staying in needs a lower bar than
                # getting in: a quiet laptop mic dips below the trigger level mid-word.
                while len(frames) < 20 and quiet < 6:
                    c = stream.read(CHUNK)[0][:, 0]
                    frames.append(c)
                    lv = float(np.sqrt(np.mean(c.astype(np.float32) ** 2)))
                    peak = max(peak, lv)
                    quiet = quiet + 1 if lv < max(noise * 1.8, 180) else 0
                cortada = quiet < 3
                audio = np.concatenate([*pre, *frames]).astype(np.float32) / 32768.0
                audio = np.concatenate(
                    [audio, np.zeros(SR // 4, np.float32)]
                )  # Whisper mishears clipped endings
                log.info(
                    "Wake burst %.2fs, peak %.0f, noise %.0f",
                    len(audio) / SR,
                    peak,
                    noise,
                )
                frames = [*pre, *frames]
                pre.clear()
                # with the GPU, the big model also checks for "Cacharro" (tiny misheard it often)
                gpu = getattr(self, "gpu", False)
                heard = self.burst_text(stt if gpu else wake, audio)
                # Cacharro: a call is "(Oye) Cacharro…" at the START of what you say after a
                # pause; the name in the middle of a sentence doesn't wake it.
                fin = cacharro_nombre.llamada(heard) if fresh else None
                if fin is None and cacharro_nombre.presente(heard):
                    log.info("Name heard, but not as a call: ignored")
                if fin is not None and voice_id.is_owner(audio):
                    mouth.stop()
                    self.app.set_state("hearing")
                    _ding()
                    # Cacharro: just "Cacharro…" (a pause before the request): wait for it
                    # instead of stopping at the first silence and asking "¿Sí? Dime".
                    said_more = bool(re.search(r"\w{2,}", heard[fin:]))
                    # «Cacharro, ¿qué hora es?» in one go: the order is whole and already understood.
                    # The small model (no graphics card) isn't trusted with names of programs.
                    if quiet >= 6 and cacharro_rapido.completa(heard[fin:]) >= (1 if gpu else 2) and self._callado(stream, frames, noise):
                        self._entendido(audio, heard)
                        continue
                    self._hear(stream, stt, frames, noise, wake_word=True, voiced=said_more)
                elif (
                    mouth.speaking
                    and _STOP_START.match(heard)
                    and voice_id.is_owner(audio)
                ):
                    # Cacharro: "para", "calla", "basta"… over its voice: just stop. Any other
                    # talk in the room no longer cuts it off (say "Cacharro, …" for that).
                    log.info("Barge-in: stop")
                    mouth.stop()
                    self.app.conversing = False
            else:
                pre.append(chunk)
                calladas += 1
                noise = noise * 0.98 + level * 0.02 if not mouth.speaking else noise
                self.app.set_state(
                    "speaking" if mouth.speaking else "follow" if follow else "idle"
                )

    @staticmethod
    def _callado(stream, frames, noise) -> bool:
        """Nothing more was said while it was understanding? What came in is kept in frames."""
        while stream.read_available >= CHUNK:
            c = stream.read(CHUNK)[0][:, 0]
            frames.append(c)
            if float(np.sqrt(np.mean(c.astype(np.float32) ** 2))) > max(noise * 2.5, 260):
                return False
        return True

    def _hear(self, stream, stt, frames, noise, wake_word: bool, voiced: bool | None = None) -> None:
        s = self.app.s
        start = last_voice = time.time()
        voiced = bool(frames) if voiced is None else voiced
        # Cacharro: with the graphics card, it starts understanding the order at the first short
        # silence; if you go on talking, that is thrown away. The wait and the work overlap.
        adelanto = None
        while time.time() - start < 20:
            chunk = stream.read(CHUNK)[0][:, 0]
            frames.append(chunk)
            if float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2))) > max(
                noise * 2.5, 260
            ):
                last_voice, voiced, adelanto = time.time(), True, None
            if voiced and time.time() - last_voice > s["pause_s"]:
                break
            if adelanto is not None and adelanto.done() and cacharro_rapido.completa(cacharro_nombre.quitar(adelanto.result())):
                break  # a simple order, whole: no need to wait for more
            if (
                adelanto is None and voiced and getattr(self, "gpu", False)
                and time.time() - last_voice > 0.35 and self._trabajo.done()
            ):  # fmt: skip
                hasta_aqui = np.concatenate(frames).astype(np.float32) / 32768.0
                adelanto = self._trabajo = self._oido.submit(self._transcribe, stt, hasta_aqui)
            if not voiced and time.time() - start > 6:
                # Cacharro: called and then silence: it beeped already, so it just stops listening
                self.app.set_state("idle")
                self.app.conversing = False
                return
        self.app.set_state("thinking")
        audio = np.concatenate(frames).astype(np.float32) / 32768.0
        self._entendido(audio, adelanto.result() if adelanto else self._transcribe(stt, audio))

    def _entendido(self, audio, text: str) -> None:
        self.app.set_state("thinking")
        text = cacharro_nombre.quitar(text).strip()
        log.info("Heard: %s", text[:200])
        if not text or _HALLUCINATION.match(text):
            self.app.conversing = False  # nothing understood: never talk by itself
            return
        if not voice_id.is_owner(audio):
            log.info("Ignored: not the owner's voice")
            return
        if _LEARN.search(text):
            open_hud()
        if self.app.mouth.echo(text):
            log.info("Ignored: Ultron's own voice")
            return
        if _STOP.match(text):
            self.app.mouth.stop()
            self.app.conversing = False
            return
        self.app.conversing = False
        threading.Thread(target=self._answer, args=(text,), daemon=True).start()

    def _transcribe(self, stt, audio) -> str:
        # beam 5 + the words Ultron hears most: as fast as greedy here, fewer mishearings
        # ("bug boundary"). For more accuracy set ULTRON_DESKTOP_STT=small (about 4x slower on CPU).
        segs, _ = stt.transcribe(
            audio,
            language=LANG,
            beam_size=5,
            vad_filter=True,
            without_timestamps=True,
            # the hint words help the small CPU model; the GPU model hears fine without
            # them (and they made it twice as slow)
            initial_prompt=None if getattr(self, "gpu", False) else _STT_HINTS.format(cacharro_nombre.nombre()),
            hotwords=os.environ.get("ULTRON_STT_HOTWORDS", "").strip() or None,
        )
        return " ".join(seg.text for seg in segs).strip()

    def _answer(self, text: str) -> None:
        # Cacharro: after a reply it only listens without "Cacharro" if the reply asked you
        # something ("¿A quién se lo mando?"); otherwise talk in the room isn't for it.
        self.app.answering = True
        if self.app.s.get("gestos", True):  # at once; the AI is asked too, but it takes a second
            self.app.pon_gesto(cacharro_gestos.de(text))
        try:
            full = self.app.brain.ask(text) or ""
            while self.app.mouth.speaking:  # until it has said all of it
                time.sleep(0.1)
        finally:
            self.app.answering = False
        self.app.conversing = espera_respuesta(full, self.app.juego.activo)


# -- HUD window + floating widget ------------------------------------------------------------------

EDGE = next(
    (
        p
        for p in (
            Path(os.environ.get("ProgramFiles(x86)", ""))
            / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("ProgramFiles", ""))
            / "Microsoft/Edge/Application/msedge.exe",
        )
        if p.is_file()
    ),
    None,
)


def open_app() -> None:
    """Cacharro: open the Cacharro window (sphere + tabs) served by the API, or raise it."""
    if hwnd := _hud_window("Cacharro"):
        user32 = ctypes.windll.user32
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(hwnd)
        return

    def go():
        # The settings' port (ensure_services may not have set API yet when this starts).
        port = int(os.environ.get("ULTRON_API_PORT") or urlparse(API).port or 8000)
        for _ in range(180):  # the server may still be starting
            if _port_open(port):
                break
            time.sleep(1)
        url = f"http://127.0.0.1:{port}/cacharro"
        if EDGE:  # fixed exe path, arg list, no shell
            subprocess.Popen(
                [str(EDGE), f"--app={url}", "--window-size=1000,800"],  # nosemgrep
                creationflags=NOWIN,
            )
        else:
            webbrowser.open(url)

    threading.Thread(target=go, daemon=True, name="cacharro-open-app").start()


def _hud_window(name: str = "Ultron") -> int:
    """The open HUD app window (Edge, titled just "Ultron"), or 0."""
    from ctypes import wintypes

    user32, found = ctypes.windll.user32, []

    def check(hwnd, _):
        title, cls = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(64)
        user32.GetWindowTextW(hwnd, title, 64)
        user32.GetClassNameW(hwnd, cls, 64)
        if title.value == name and cls.value == "Chrome_WidgetWin_1":
            found.append(hwnd)
        return True

    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(check)
    user32.EnumWindows(proc, 0)
    return found[0] if found else 0


def open_hud() -> None:
    """Open the HUD in its own app window (no tabs, no address bar) once the web server
    is up, or bring the one already open to the front."""
    if hwnd := _hud_window():
        user32 = ctypes.windll.user32
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        # Windows only lets a background app raise a window right after a key press.
        user32.keybd_event(0x12, 0, 0, 0)  # Alt down
        user32.keybd_event(0x12, 0, 2, 0)  # Alt up
        user32.SetForegroundWindow(hwnd)
        return

    def go():
        _start_hud()
        # Wait for Ultron's own HUD. Another app (e.g. a different vite site) may hold
        # the default port, so check the page itself, not just that the port is open.
        url = HUD
        for _ in range(120):
            env = os.environ.get("ULTRON_HUD_PORT", "")
            ports = [int(env)] if env.isdigit() else range(5173, 5183)
            port = next((p for p in ports if _is_hud(p)), None)
            if port:
                url = (
                    f"http://localhost:{port}/ultron?app=1"  # app=1: the page can float
                )
                break
            time.sleep(1)
        if EDGE:  # fixed exe paths, arg lists, no shell (semgrep false positive)
            subprocess.Popen(
                [str(EDGE), f"--app={url}", "--window-size=1280,820"],  # nosemgrep
                creationflags=NOWIN,
            )
        else:
            webbrowser.open(url)

    threading.Thread(target=go, daemon=True, name="ultron-open-hud").start()


_HUD_RECT: list[int] = []  # where the HUD window was before it floated


def float_hud(on: bool) -> None:
    """Vision mode while Ultron works on the PC: shrink the HUD window to a small camera
    that stays on top of every app (drag it by its title bar), then put it back."""
    from ctypes import wintypes

    user32, hwnd = ctypes.windll.user32, _hud_window()
    if not hwnd or on == bool(_HUD_RECT):
        return
    flags = 0x0010 | 0x0040  # SWP_NOACTIVATE | SWP_SHOWWINDOW: never steal focus
    pos = (
        ctypes.WINFUNCTYPE(  # typed, so HWND_TOPMOST (-1) reaches Windows as a pointer
            wintypes.BOOL,
            wintypes.HWND,
            wintypes.HWND,
            *[ctypes.c_int] * 4,
            wintypes.UINT,
        )(("SetWindowPos", user32))
    )
    if on:
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        _HUD_RECT[:] = [r.left, r.top, r.right - r.left, r.bottom - r.top]
        user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE: un-maximize first
        work = wintypes.RECT()
        user32.SystemParametersInfoW(0x30, 0, ctypes.byref(work), 0)  # SPI_GETWORKAREA
        k = user32.GetDpiForSystem() / 96
        w, h = round(400 * k), round(290 * k)
        x, y = work.right - w - round(16 * k), work.bottom - h - round(16 * k)
        pos(hwnd, -1, x, y, w, h, flags)  # HWND_TOPMOST
    else:
        pos(hwnd, -2, *_HUD_RECT, flags)  # HWND_NOTOPMOST
        _HUD_RECT.clear()


# Cacharro: colores de la bola. nombre -> (color normal, color pensando); None = rojo original de Ultron.
PALETAS: dict[str, tuple[str, str] | None] = {
    "Cian (Cacharro)": ("#00e5ff", "#ff9a1e"),
    "Azul": ("#2f7bff", "#00e5ff"),
    "Verde": ("#1eff8c", "#ffd21e"),
    "Morado": ("#b44bff", "#ff4fd8"),
    "Naranja": ("#ff8a1e", "#ffd21e"),
    "Dorado": ("#ffc21e", "#ff6a1e"),
    "Rojo (Ultron)": None,
}
PALETA_DEFECTO = "Cian (Cacharro)"


def paleta(nombre: str | None) -> tuple[str, str] | None:
    if nombre and nombre.startswith("#"):
        c, _, a = nombre.partition(",")
        return c, a or "#ff9a1e"
    return PALETAS.get(nombre or PALETA_DEFECTO, PALETAS[PALETA_DEFECTO])


def _rgb(hexcol: str) -> tuple[int, int, int]:
    h = hexcol.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def tint(img, hexcol: str):
    """Repaint an RGBA frame in one hue, keeping its light and shade (and alpha)."""
    import colorsys

    from PIL import Image

    r, g, b = _rgb(hexcol)
    hue = round(colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)[0] * 255)
    _h, sat, val = img.convert("RGB").convert("HSV").split()
    hsv = Image.merge("HSV", (Image.new("L", img.size, hue), sat, val))
    return Image.merge("RGBA", (*hsv.convert("RGB").split(), img.getchannel("A")))


def orb_frames(state: str, size: int, color: str | None = None):
    """Cacharro: the floating orb is the HUD sphere (cacharro_sphere), in the chosen colours."""
    pal = paleta(color) or ("#ff2a1f", "#ff9a1e")
    from ultron import cacharro_sphere

    return cacharro_sphere.frames(state, size, *pal, bola=True)


class Widget:
    """Small always-on-top orb: dim when idle, bright while you talk to Ultron. Click = open Ultron, drag = move."""

    KEY = "#010203"  # this colour is see-through on Windows (pilot mode's pill)
    ALPHA = {
        "idle": 0.9,
        "follow": 1.0,
        "hearing": 1.0,
        "thinking": 1.0,
        "speaking": 1.0,
        "paused": 0.55,
        "error": 0.9,
        "starting": 0.6,
    }
    ACTIVE = ("hearing", "thinking", "speaking", "follow")
    SIZE = 96

    def __init__(self, app: UltronApp):
        import tkinter as tk

        self.app = app
        self.SIZE = round(
            96 * ctypes.windll.user32.GetDpiForSystem() / 96
        )  # same look at any display scale
        self.root = tk.Tk()
        self.root.withdraw()
        self.win = tk.Toplevel(self.root)
        self.win.overrideredirect(True)
        # Cacharro: painted with real transparency (cacharro_personaje.pintar), so edges are smooth
        self.win.attributes("-topmost", True)
        self.win.withdraw()
        self.LABEL_H = round(self.SIZE * 0.3)
        self.op = 0.0  # how visible it is now: it fades in and out
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x, y = app.s.get("widget_pos") or (sw - self.SIZE - 24, sh - self.SIZE - 90)
        # keep it on screen, counting every monitor (the virtual desktop)
        m = ctypes.windll.user32.GetSystemMetrics
        vx, vy, vw, vh = m(76), m(77), m(78), m(79)
        x, y = (
            min(max(vx, x), vx + vw - self.SIZE),
            min(max(vy, y), vy + vh - self.SIZE),
        )
        self.pos = [int(x), int(y)]
        self.win.geometry(f"{self.SIZE}x{self.SIZE + self.LABEL_H}+{x}+{y}")
        self.win.update_idletasks()
        self.tick, self.press, self.shown = 0, None, False
        # Rendering all looks takes a few seconds, so do it off the UI thread.
        self.pil: dict[str, list] = {}
        self.color = None
        self._recolor()
        self._pill_init(tk, sw)
        self.menu = tk.Menu(self.win, tearoff=0)
        self.menu.add_command(label="Abrir Cacharro", command=lambda: self.app.click())
        self.menu.add_command(label="Escúchame", command=lambda: self.app.listen_now())
        self.menu.add_command(label="Cállate", command=lambda: self.app.callar())
        self.menu.add_command(label="Conectar el móvil", command=show_phone_info)
        self.menu.add_command(label="Ocultar la bola", command=app.toggle_widget)
        for ev, fn in (
            ("<ButtonPress-1>", self._down),
            ("<B1-Motion>", self._drag),
            ("<ButtonRelease-1>", self._up),
            ("<Button-3>", lambda e: self.menu.tk_popup(e.x_root, e.y_root)),
        ):
            self.win.bind(ev, fn)
        from ultron.cacharro_personaje import Personaje

        self.personaje = Personaje(self.root, lambda: self.app.click(), self.menu)
        self._frame()

    def _look_key(self) -> tuple:
        s = self.app.s
        return s.get("orb_color", PALETA_DEFECTO), s.get("imagen"), tuple(s.get("boca") or ()), self._poses_key()

    def _poses_key(self) -> tuple:
        return tuple(sorted((m, p["id"], p["ver"]) for m, p in (self.app.s.get("poses") or {}).items()))

    def _recolor(self) -> None:
        """(Re)draw every look in the chosen colour, off the UI thread (takes a few seconds)."""
        color = self.app.s.get("orb_color", PALETA_DEFECTO)
        key = self.color = self._look_key()
        imagen, boca = self.app.s.get("imagen"), self.app.s.get("boca") or []
        pal = paleta(color)
        self.color_rotulo, self.nombre = pal[0] if pal else "#ff2a1f", cacharro_nombre.nombre()
        self.rotulo = self._rotulo(self.color_rotulo)
        pil: dict[str, list] = {}
        self.pil = pil

        def render():
            try:
                for st in (
                    "idle",
                    "starting",
                    "paused",
                    "hearing",
                    "speaking",
                    "thinking",
                    "follow",
                    "error",
                ):
                    if self.color != key:  # changed again meanwhile
                        return
                    if imagen:  # Cacharro: the user's picture instead of the sphere
                        try:
                            from ultron import cacharro_imagen

                            pil[st] = cacharro_imagen.frames(
                                st, self.SIZE, *(pal or ("#ff2a1f", "#ff9a1e")), boca
                            )
                            continue
                        except Exception:
                            log.exception("The picture couldn't be drawn; using the sphere")
                    pil[st] = orb_frames(st, self.SIZE, color)
                for m, ident, _ver in key[3] if imagen else ():  # its pictures for each moment
                    if self.color != key:
                        return
                    st = {"habla": "speaking", "pregunta": "speaking", "escucha": "hearing", "piensa": "thinking"}.get(m, "idle")
                    try:
                        pil["m:" + m] = cacharro_imagen.frames(st, self.SIZE, *(pal or ("#ff2a1f", "#ff9a1e")), [], ident)
                    except Exception:
                        log.exception("The picture for %r couldn't be drawn", m)
            except Exception:
                log.exception("Orb rendering failed")

        threading.Thread(target=render, daemon=True, name="ultron-orb").start()

    def _rotulo(self, color: str):
        """Its name for under the ball, with a soft shadow so it reads on any wallpaper."""
        from PIL import Image, ImageDraw, ImageFilter, ImageFont

        w, h, texto = self.SIZE, self.LABEL_H, self.nombre.upper()
        try:
            t = max(12, round(w * 0.145))
            font = ImageFont.truetype("segoeuib.ttf", t)
            if (largo := font.getlength(texto)) > w - 6:  # a long name, smaller
                font = ImageFont.truetype("segoeuib.ttf", max(7, int(t * (w - 6) / largo)))
        except OSError:
            font = ImageFont.load_default()
        sombra = Image.new("RGBA", (w, h), (2, 8, 14, 0))
        ImageDraw.Draw(sombra).text((w / 2, h / 2), texto, font=font, anchor="mm", fill=(2, 8, 14, 255), stroke_width=1)
        sombra = sombra.filter(ImageFilter.GaussianBlur(w / 64))
        out = Image.alpha_composite(sombra, sombra)
        ImageDraw.Draw(out).text((w / 2, h / 2), texto, font=font, anchor="mm", fill=color)
        return out

    def _pill_init(self, tk, sw: int) -> None:  # noqa: ANN001
        """Pilot mode's pill (drawn by pilot_pill): top centre, see-through to clicks."""
        from ultron import pilot_pill

        self.pill_k = self.SIZE / 96
        w, h = round(pilot_pill.W * self.pill_k), round(pilot_pill.H * self.pill_k)
        self.pill = tk.Toplevel(self.root)
        self.pill.overrideredirect(True)
        self.pill.attributes("-topmost", True, "-transparentcolor", self.KEY)
        self.pill.configure(bg=self.KEY)
        self.pill_label = tk.Label(self.pill, bg=self.KEY, bd=0, highlightthickness=0)
        self.pill_label.pack()
        self.pill.geometry(f"{w}x{h}+{(sw - w) // 2}+{round(10 * self.pill_k)}")
        self.pill.withdraw()
        self.pill_shown = False
        self.pill_last: tuple = ()
        self.pill.update_idletasks()
        user32 = ctypes.windll.user32
        hwnd = user32.GetParent(self.pill.winfo_id())
        ex = user32.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE: layered, click-through
        user32.SetWindowLongW(hwnd, -20, ex | 0x80000 | 0x20)

    def _pill_frame(self) -> None:
        from PIL import ImageTk

        from ultron import pilot_pill

        status, info = self.app.pilot, self.app.pilot_info
        if bool(status) != self.pill_shown:
            (self.pill.deiconify if status else self.pill.withdraw)()
            self.pill_shown = bool(status)
        if not status:
            return
        working = pilot_pill.mood(status) == "busy" and status != "ready"
        secs = (
            time.time() - info["since"] if working and info["since"] else info["took"]
        )
        frame = (status, info["step"], round(secs, 1), self.tick * 4 // 7 if working else 0)
        if frame == self.pill_last:  # idle: nothing moves, nothing to draw
            return
        self.pill_last = frame
        self.pill.attributes("-topmost", True)
        img = pilot_pill.render(status, info["step"], secs, self.tick * 4 // 7, self.pill_k)
        self.pill_img = ImageTk.PhotoImage(img)  # kept: Tk drops unreferenced images
        self.pill_label.configure(image=self.pill_img)

    def _down(self, e):
        self.press = [e.x_root, e.y_root, *self.pos, False]

    def _drag(self, e):
        if not self.press:
            return
        x0, y0, wx, wy, moved = self.press
        dx, dy = e.x_root - x0, e.y_root - y0
        if moved or abs(dx) + abs(dy) > 4:
            self.press[4] = True
            self.pos = [wx + dx, wy + dy]
            self._pintar()

    def _up(self, _e):
        if self.press and self.press[4]:
            self.app.s["widget_pos"] = list(self.pos)
            save_settings(self.app.s)
        else:
            self.app.click()
        self.press = None

    def _pintar(self) -> None:
        from PIL import Image

        from ultron import cacharro_personaje

        img = getattr(self, "ahora", None)
        if img is None or not self.shown:
            return
        if self.app.s.get("widget_name", True):  # Cacharro: just the sphere, or with its name
            con = Image.new("RGBA", (self.SIZE, self.SIZE + self.LABEL_H), (0, 0, 0, 0))
            con.paste(img, (0, 0))
            con.paste(self.rotulo, (0, self.SIZE))
            img = con
        cacharro_personaje.pintar(self.hwnd, img, *self.pos, self.op)

    def _con_gesto(self, img, que: str, g: float, t: float, pose: dict | None = None):  # noqa: ANN001, ANN202
        """Cacharro: the picture inside the ball, blushing. It sits as cacharro_imagen.frames puts it."""
        s, S = self.app.s, self.SIZE
        cual = (s["imagen"], (pose or {}).get("id"), (pose or {}).get("ver"))
        if getattr(self, "_medida", (None,))[0] != cual:
            from PIL import Image

            from ultron import cacharro_imagen

            w, h = Image.open(cacharro_imagen.archivo(pose["id"]) if pose else cacharro_imagen.ruta()).size
            k = S * 0.84 * 0.98 / max(w, h)
            self._medida = (cual, w * k, h * k)
        _, w, h = self._medida
        ox, oy = (S - w) / 2, (S - h) / 2
        c = pose or s
        p = cacharro_gestos.puntos(w, h, list(c.get("boca") or []), c.get("ojos") or [])
        if p:
            p["ojos"] = [(x + ox, y + oy) for x, y in p["ojos"]]
            p["mofletes"] = [(x + ox, y + oy) for x, y in p["mofletes"]]
        out = cacharro_gestos.cara(img, p, que, g, t).copy()
        cacharro_gestos.aire(out, que, g, t, S / 2, S * 0.2, w, S)
        return out

    def _frame(self):
        if self.app.done:
            self.root.destroy()
            return
        self._pill_frame()
        if self._look_key() != self.color:
            self._recolor()
        if self.nombre != cacharro_nombre.nombre():
            self.nombre = cacharro_nombre.nombre()
            self.rotulo = self._rotulo(self.color_rotulo)
        state = self.app.state or "starting"
        visible = self.app.s.get("widget", True) and not self.app.juego.activo
        que, desde = self.app.gesto
        gt = time.time() - desde
        # only a character reacts: the sphere has no face
        gesto = (que, gt) if que and self.app.s.get("imagen") and 0 <= gt < cacharro_gestos.DURA else None
        if visible and self.app.s.get("widget_auto"):
            # Cacharro: "solo al hablar": shown from "Cacharro" until the order is done,
            # then a moment more so it doesn't blink out mid-word.
            now = time.time()
            if (
                state in ("hearing", "thinking", "speaking", "follow")
                or self.app.answering
                or self.app.mouth.speaking
                or gesto
            ):
                self._active_at = now
            visible = now - getattr(self, "_active_at", 0.0) < 1.5
        # Cacharro: with a picture, the character leans out of a corner instead of the ball
        s = self.app.s
        lado = s.get("personaje", "derecha") if s.get("imagen") else ""
        poses = (s.get("poses") or {}) if s.get("imagen") else {}
        pose = cacharro_imagen.momento("speaking" if self.app.mouth.busy else state, self.app.mouth.pregunta, gesto[0] if gesto else "", poses)
        nivel = None
        if state == "speaking" or self.app.mouth.busy:
            nivel = self.app.mouth.level
            if nivel is None and self.app.mouth.busy:  # the offline voice gives no volume
                nivel = abs(math.sin(time.time() * 11))
        try:
            self.personaje.frame(
                (s["imagen"], tuple(s.get("boca") or ()), s.get("personaje_tam", 0.4), self._poses_key()) if lado else None,
                lado, visible, state, nivel, (paleta(s.get("orb_color")) or ("", "#ff9a1e"))[1],
                s.get("ojos"), gesto, pose, poses,
            )
        except Exception:
            log.exception("The character failed; back to the ball")
            s["personaje"] = lado = ""
        visible = visible and not lado
        # the idle look stands in until this state's frames are drawn
        otra = self.pil.get("m:" + pose) if pose else None
        frames = otra or self.pil.get(state) or self.pil.get("idle")
        quiere = self.ALPHA[state] if visible and frames else 0.0
        self.op += max(-0.16, min(0.16, quiere - self.op))  # fades in and out in about 0.25 s
        if (self.op > 0) != self.shown:
            self.shown = self.op > 0
            (self.win.deiconify if self.shown else self.win.withdraw)()
            if self.shown:
                from ultron import cacharro_personaje

                self.hwnd = cacharro_personaje.capa(self.win)
        if self.shown:
            if state != getattr(self, "_shown_state", None):
                self.win.attributes("-topmost", True)
                self._shown_state = state
            if frames:
                self.tick += 1  # Cacharro: 25 fps, every frame (the loops are long enough to be calm)
                i = self.tick % len(frames)
                if state == "speaking" and self.app.s.get("imagen") and len(frames) == cacharro_imagen.LEVELS:
                    lv = self.app.mouth.level  # the mouth follows the voice (closed between sentences)
                    if lv is None:
                        lv = abs(math.sin(self.tick * 0.45)) if self.app.mouth.busy else 0.0
                    i = min(len(frames) - 1, round(lv * (len(frames) - 1)))
                self.ahora = frames[i]
                if gesto and not (otra and pose == que):  # with its own picture for it, nothing on top
                    g = cacharro_gestos.fuerza(gt)
                    self.ahora = self._con_gesto(self.ahora, que, g, gt, poses[pose] if otra else None)
            self._pintar()
        self.root.after(500 if self.app.juego.activo and not self.shown else 40, self._frame)

    def run(self):
        self.root.mainloop()


# -- tray app -----------------------------------------------------------------------------------


class UltronApp:
    gesto: tuple[str, float] = ("", 0.0)  # Cacharro: the reaction it's showing and since when
    _gesto_at = 0.0
    _pregunta = False

    def _rgb_state(self, state: str) -> tuple[int, int, int]:
        pal = paleta(self.s.get("orb_color"))
        if pal is None or state in ("paused", "starting", "error"):
            return self.COLORS[state]
        return _rgb(pal[1] if state == "thinking" else pal[0])

    def _set_color(self, name: str):
        def fn(_icon, _item):
            self.s["orb_color"] = name
            save_settings(self.s)
            pal = paleta(name) or ("#ff2a1f", "#ff9a1e")
            try:
                httpx.put(f"{API}/api/cacharro/ajustes", json={"color": pal[0], "acento": pal[1]}, timeout=3)
            except Exception:
                pass
            if self.icon is not None:
                self.icon.icon = self._image(self._rgb_state(self.state or "idle"))

        return fn

    COLORS = {
        "idle": (255, 40, 30),
        "follow": (255, 90, 40),
        "hearing": (255, 70, 50),
        "thinking": (255, 150, 30),
        "speaking": (255, 30, 20),
        "paused": (110, 110, 110),
        "error": (180, 0, 200),
        "starting": (110, 110, 110),
    }
    TIPS = {
        "idle": 'Cacharro: di "oye Cacharro"',
        "follow": "Cacharro: te escucho",
        "hearing": "Cacharro: oyendo",
        "thinking": "Cacharro: pensando",
        "speaking": "Cacharro: hablando",
        "paused": "Cacharro: micrófono apagado",
        "error": "Cacharro: problema con el micrófono (mira desktop.log)",
        "starting": "Ultron: starting up",
    }

    def __init__(self):
        self.started = time.time()
        self.s = load_settings()
        self.mouth = Mouth(self.s)
        self.brain = Brain(self.mouth)
        self.brain.gesto = self._mira_gesto
        self.ears = Ears(self)
        self.hud_listening = False
        self.juego = cacharro_juego.Vigia()  # Cacharro: game mode
        self._juego_at = time.time()
        self.pilot = ""  # Pilot mode's status while it is on ("" = off)
        self.pilot_info = {"step": 0, "since": 0.0, "took": 0.0}
        self.conversing = False
        self._listen_at = 0.0
        self.state = ""
        self.icon = None
        self.done = False
        self.answering = False  # Cacharro: between hearing an order and finishing the reply
        self.started = time.time()

    def _image(self, rgb):
        from PIL import Image, ImageDraw

        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((4, 4, 60, 60), outline=rgb + (255,), width=6)
        d.ellipse((22, 22, 42, 42), fill=rgb + (255,))
        return img

    def set_state(self, state: str) -> None:
        if self.icon is None:
            return
        pregunta = state == "speaking" and self.mouth.pregunta
        if state == self.state:
            if pregunta != self._pregunta:
                self._pregunta = pregunta
                report_state(state, pregunta)
            return
        self.state, self._pregunta = state, pregunta
        report_state(state, pregunta)
        self.icon.icon = self._image(self._rgb_state(state))
        self.icon.title = cacharro_nombre.poner(self.TIPS[state])

    def _events(self) -> None:
        """Speak reminders / morning brief and pause while the HUD listens."""
        vision = False
        while True:
            try:
                d = httpx.get(
                    f"{API}/v1/ultron/events", params={"client": "desktop"}, timeout=5
                ).json()
                self.hud_listening = bool(d.get("hud_listening"))
                vision = bool(d.get("vision_on"))
                float_hud(vision and bool(d.get("vision_mini")))
                self.pilot = (
                    (d.get("pilot_status") or "ready") if d.get("pilot_on") else ""
                )
                self.pilot_info = {
                    k: d.get(f"pilot_{k}") or 0 for k in ("step", "since", "took")
                }
                try:  # Cacharro: colour, voice and "listen now" from the Cacharro window/phone
                    c = httpx.get(f"{API}/api/cacharro/desktop", timeout=3).json()
                    want = f"{c['color']},{c['acento']}"
                    if self.s.get("orb_color") != want and not (
                        paleta(self.s.get("orb_color")) == (c["color"], c["acento"])
                    ):
                        self.s["orb_color"] = want
                        save_settings(self.s)
                        if self.icon is not None:
                            self.icon.icon = self._image(self._rgb_state(self.state or "idle"))
                    self.s["voice"] = c.get("voz") or ""
                    self.s["juego_auto"] = c.get("juego_auto", True) is not False
                    j = c.get("juego") or {}
                    if j.get("at", 0) > self._juego_at:  # asked by voice, the window or the phone
                        self._juego_at = j["at"]
                        self.pon_juego(bool(j.get("pide")))
                    elif (bool(j.get("activo")), j.get("nombre", "")) != (self.juego.activo, self.juego.nombre):
                        self._di_juego()  # the server restarted, or it has just changed
                    if cacharro_voz_local.es_local(self.s["voice"]) and not self.juego.activo:
                        cacharro_voz_local.arranca()  # and keeps it awake; it closes by itself if unused
                    self.s["widget_auto"] = bool(c.get("bola_auto"))
                    self.s["widget_name"] = c.get("bola_nombre", True) is not False
                    self.s["boca"], self.s["imagen"] = c.get("boca") or [], c.get("imagen") or 0
                    self.s["ojos"], self.s["gestos"] = c.get("ojos") or [], c.get("gestos", True)
                    self.s["poses"] = c.get("poses") or {}
                    self._gesto_servidor(c.get("gesto") or {})
                    self.s["personaje"], self.s["personaje_tam"] = c.get("personaje", "derecha"), c.get("personaje_tam", 0.4)
                    if "bola" in c and bool(c["bola"]) != self.s.get("widget", True):
                        self.s["widget"] = bool(c["bola"])
                        save_settings(self.s)
                    os.environ["ULTRON_FX"] = str(c.get("fx", 0))
                    if c.get("apagar_at", 0) > self.started:
                        self.apagar()
                    if c.get("escuchar_at", 0) > self._listen_at:
                        if self._listen_at:  # not the request left over from before we started
                            self.listen_now()
                        self._listen_at = c["escuchar_at"]
                    elif not self._listen_at:
                        self._listen_at = c.get("escuchar_at", 0) or 1e-9
                except Exception:
                    pass
                if d.get("restart_at", 0) > self.started:  # "Ultron, restart yourself"
                    self._restart()
                for ev in d.get("events", []):
                    if (
                        time.time() - ev.get("ts", 0) < 600
                    ):  # don't read out stale reminders
                        self.mouth.say(_persona(ev["text"]))
                        if self.icon is not None:
                            self.icon.notify(ev["text"][:250], "Cacharro")
            except Exception:
                pass
            # the float and Pilot's pill follow quickly
            time.sleep(1 if vision or self.pilot else 2)

    def _restart(self) -> None:
        """Finish speaking, stop the services this app started, and exit: the watchdog
        starts a fresh copy, which starts the server again on the current code.
        ponytail: a server this app didn't start keeps running its old code."""
        end = time.time() + 15
        while self.mouth.speaking and time.time() < end:
            time.sleep(0.2)
        log.info("Restarting on request")
        stop_services()
        stop_server()
        os._exit(3)  # nonzero: the watchdog restarts us

    def _set_pilot(self, on: bool) -> None:
        try:
            r = httpx.post(f"{API}/v1/ultron/pilot", params={"on": on}, timeout=5)
            self.pilot = ("ready" if r.json().get("on") else "") if r.is_success else ""
            self.mouth.say(r.json().get("say", ""))
        except Exception:
            log.warning("Couldn't switch Pilot mode", exc_info=True)

    def _toggle(self, key: str):
        def fn(_icon, _item):
            self.s[key] = not self.s[key]
            save_settings(self.s)
            if key == "listening" and not self.s[key]:
                self.mouth.stop()

        return fn

    def _set_mic(self, name: str):
        def fn(_icon, _item):
            self.s["mic"] = name
            save_settings(self.s)
            self.ears.restart.set()

        return fn

    def menu(self):
        import pystray
        from pystray import MenuItem as Item

        mics = [
            Item(
                n,
                self._set_mic(n),
                checked=lambda _i, n=n: self.s["mic"] == n,
                radio=True,
            )
            for n in list_mics()
        ]
        return pystray.Menu(
            Item("Abrir Cacharro", lambda *_: self.click(), default=True),
            Item(lambda _i: f"Escúchame (sin decir «oye {cacharro_nombre.nombre()}»)", lambda *_: self.listen_now()),
            Item("Cállate", lambda *_: self.callar()),
            Item(
                "Ultron avanzado (necesita Node.js)",
                lambda *_: open_hud(),
                visible=os.environ.get("CACHARRO_HUD", "0") == "1",
            ),
            Item("Conectar el móvil (dirección y clave)", lambda *_: show_phone_info()),
            Item(
                "Bola flotante",
                lambda *_: self.toggle_widget(),
                checked=lambda _i: self.s.get("widget", True),
            ),
            Item(
                lambda _i: f'Escuchando ("oye {cacharro_nombre.nombre()}")',
                self._toggle("listening"),
                checked=lambda _i: self.s["listening"],
            ),
            Item(
                "Modo juego (suelta la gráfica y esconde la bola)",
                lambda *_: self.pon_juego(not self.juego.activo),
                checked=lambda _i: self.juego.activo,
            ),
            Item(
                "Voz privada (sin internet, robótica)",
                self._toggle("private_voice"),
                checked=lambda _i: self.s["private_voice"],
            ),
            Item(
                "Color de la bola",
                pystray.Menu(
                    *(
                        Item(
                            n,
                            self._set_color(n),
                            checked=lambda _i, n=n: self.s.get("orb_color", PALETA_DEFECTO) == n,
                            radio=True,
                        )
                        for n in PALETAS
                    )
                ),
            ),
            Item("Micrófono", pystray.Menu(*mics)),
            Item(
                "Arrancar con Windows",
                lambda *_: set_autostart(not autostart_on()),
                checked=lambda _i: autostart_on(),
            ),
            Item(
                "Modo piloto (yo manejo el PC)",
                lambda *_: self._set_pilot(not self.pilot),
                checked=lambda _i: bool(self.pilot),
            ),
            pystray.Menu.SEPARATOR,
            Item(
                "Créditos: basado en OpenUltron",
                lambda *_: webbrowser.open(
                    "https://github.com/codeWithNitish01/OpenUltron"
                ),
            ),
            Item("Cerrar Cacharro", self.quit),
        )

    def click(self) -> None:
        """Cacharro: open the Cacharro window (sphere + tabs)."""
        open_app()

    def listen_now(self) -> None:
        """Cacharro: listen without the wake word (a click on the big sphere)."""
        self.mouth.stop()
        self.conversing = True
        self.mouth.say("¿Sí? Dime.")  # al acabar de hablar escucha unos segundos sin "oye cacharro"

    def callar(self) -> None:
        """Cacharro: the "Callar" button: stop talking (or preparing the answer) at once."""
        log.info("Asked to be quiet")
        self.mouth.stop()
        self.conversing = False

    def pon_juego(self, on: bool) -> None:
        """Cacharro: game mode by hand."""
        antes = self.juego.activo
        self.juego.pon(on)
        if self.juego.activo != antes:
            self._cambia_juego()

    def pon_gesto(self, que: str) -> None:
        """Cacharro: react now, unless it's already doing the same."""
        if que and (que != self.gesto[0] or time.time() - self.gesto[1] > cacharro_gestos.DURA):
            self.gesto = (que, time.time())

    def _gesto_servidor(self, d: dict) -> None:
        if d.get("at", 0) > self._gesto_at:  # told by the AI, the window or the phone
            self._gesto_at = d["at"]
            if time.time() - d["at"] < 4:
                self.pon_gesto(d.get("que", ""))

    def _mira_gesto(self) -> None:
        def go() -> None:
            try:
                self._gesto_servidor(httpx.get(f"{API}/api/cacharro/gesto", timeout=3).json())
            except Exception:
                pass  # _events asks again

        threading.Thread(target=go, daemon=True).start()

    def _cambia_juego(self) -> None:
        log.info("Game mode %s %s", "on" if self.juego.activo else "off", self.juego.nombre)
        self.ears.restart.set()  # the ears move between the graphics card and the processor
        self.mouth.en_juego = self.juego.activo
        if self.juego.activo:
            cacharro_voz_local.para()
        self._di_juego()

    def _di_juego(self) -> None:
        try:
            httpx.post(f"{API}/api/cacharro/juego/estado", json={"activo": self.juego.activo, "nombre": self.juego.nombre}, timeout=3)
        except Exception:
            pass  # _events tries again

    def _juego_loop(self) -> None:
        while True:
            time.sleep(3)
            antes = self.juego.activo
            try:
                self.juego.mira(self.s.get("juego_auto", True))
            except Exception:
                log.debug("Game check failed", exc_info=True)
            if self.juego.activo != antes:
                self._cambia_juego()

    def _callar_loop(self) -> None:
        """The "Callar" button of the window. _events looks every 2 s, too slow to be hushed."""
        visto = time.time()
        while True:
            time.sleep(0.25)
            if not self.mouth.speaking and self.state not in ("thinking", "speaking"):
                continue
            try:
                at = httpx.get(f"{API}/api/cacharro/callar", timeout=2).json()["at"]
            except Exception:
                continue
            if at > visto:
                visto = at
                if time.time() - at < 3:  # not one pressed earlier, when it was already quiet
                    self.callar()

    def toggle_widget(self) -> None:
        self.s["widget"] = not self.s.get("widget", True)
        save_settings(self.s)
        try:  # Cacharro: the same switch in the Cacharro window
            httpx.put(f"{API}/api/cacharro/ajustes", json={"bola": self.s["widget"]}, timeout=3)
        except Exception:
            pass

    def apagar(self) -> None:
        """Cacharro: the app's "Apagar" button and the tray's "Cerrar": close everything and stay off.

        The process ends at once (TerminateProcess): leaving the normal way closed the sound
        library while the ears were still reading the microphone, which crashed, and the
        watchdog took that for an accident and started it again."""
        from ultron.cacharro_guardian import APAGADO

        log.info("Apagado a mano")
        try:
            (HOME_DIR / APAGADO).touch()
        except OSError:
            log.exception("Couldn't leave the mark")
        for paso in (self.mouth.stop, self._cierra_ventanas, self._quita_icono, stop_services, stop_server):
            try:
                paso()
            except Exception:
                log.exception("Turning off: %s", paso)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.TerminateProcess(ctypes.c_void_p(k32.GetCurrentProcess()), 0)

    def _cierra_ventanas(self) -> None:
        for name in ("Cacharro", "Ultron"):  # the app/HUD windows (Edge)
            if hwnd := _hud_window(name):
                ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE

    def _quita_icono(self) -> None:
        if self.icon is not None:
            self.icon.visible = False  # otherwise Windows leaves it there until the mouse goes over it

    def quit(self, _icon, _item) -> None:
        self.apagar()

    def _boot(self) -> None:
        self.set_state("starting")
        cacharro_ligero.vigila()
        ensure_services()
        # Online as soon as the brain answers; the voice models keep loading in the background.
        self.set_state("idle")
        threading.Thread(target=self._events, daemon=True, name="ultron-events").start()
        threading.Thread(target=self._juego_loop, daemon=True, name="cacharro-juego").start()
        threading.Thread(target=self._callar_loop, daemon=True, name="cacharro-callar").start()
        threading.Thread(target=self.ears.run, daemon=True, name="ultron-ears").start()
        self.mouth.say(_persona("Cacharro listo."))

    def run(self) -> None:
        import pystray

        self.icon = pystray.Icon(
            "ultron",
            self._image(self._rgb_state("starting")),
            "Cacharro: arrancando",
            self.menu(),
        )
        threading.Thread(target=self._boot, daemon=True, name="ultron-boot").start()
        self.icon.run_detached()  # tray runs in the background; the widget needs the main thread
        Widget(self).run()


def phone_info() -> str:
    """Cacharro: what to type into the Android app (address and key)."""
    from ultron import phone_link

    key = phone_link.pair()
    port = urlparse(API).port or 8000
    ips = []
    try:
        out = subprocess.run(
            ["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=5,
            creationflags=NOWIN,
        ).stdout.split()
        ips += [f"{ip} (Tailscale, desde cualquier sitio)" for ip in out[:1]]
    except Exception:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith(("127.", "169.254.", "100.")):
                ips.append(f"{ip} (wifi de casa)")
    except OSError:
        pass
    lines = "\n".join(f"   {ip.split()[0]}:{port}   {ip.split(' ', 1)[1]}" for ip in ips)
    return (
        "En la app Cacharro del móvil escribe:\n\n"
        f"Dirección:\n{lines or '   (no encuentro la IP de este PC)'}\n\n"
        f"Clave:   {key}\n\n"
        "La clave solo está en este PC. Para cambiarla, borra phone.key en\n"
        f"{phone_link.KEY.parent}"
    )


def show_phone_info() -> None:
    text = phone_info()
    threading.Thread(
        target=lambda: ctypes.windll.user32.MessageBoxW(None, text, "Cacharro: móvil", 0x40),
        daemon=True,
    ).start()


def main() -> None:
    HOME_DIR.mkdir(exist_ok=True)
    logging.basicConfig(
        filename=HOME_DIR / "desktop.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)  # no line per 4-second poll
    # One copy only (a second one would answer every question twice).
    ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\UltronDesktop")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        if "--open" in sys.argv:  # already running: the shortcut just opens the window
            load_env()
            open_app()
            time.sleep(3)
        return
    try:  # draw the orb at real pixels (sharp) instead of letting Windows stretch it
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    load_env()
    # 0 = solo la bola flotante. Cacharro: when it starts with Windows (no --open), no window
    # either: it's a whole Edge; the ball, the tray icon or the shortcut open it.
    if "--open" in sys.argv and os.environ.get("CACHARRO_VENTANA", "1") == "1":
        open_app()  # Cacharro: the sphere window, also after a restart
    try:
        UltronApp().run()
    except Exception:
        log.exception("Ultron desktop crashed")
        raise


if __name__ == "__main__":
    if "--check" in sys.argv:  # quick self-check, no mic or tray
        assert (
            cacharro_nombre.quitar("Oye Cacharro, ¿qué hora es?").strip() == "qué hora es?"
        )
        assert cacharro_nombre.quitar("Hey, cacharro abre Spotify").strip() == "abre Spotify"
        assert cacharro_nombre.presente("oye kacharro pon música") and cacharro_nombre.presente("Cacharro.")
        assert not cacharro_nombre.presente("he comprado un carro nuevo")
        assert _HALLUCINATION.match("Gracias.") and not _HALLUCINATION.match(
            "gracias por la ayuda"
        )
        assert _STOP.match("para") and not _STOP.match("para la música")
        assert _STOP.match("Cállate.")
        assert espera_respuesta("Voy a apagar el ordenador. ¿Lo hago? Di sí o cancela.", True)
        assert espera_respuesta("¿A quién se lo mando?") and not espera_respuesta("¿A quién se lo mando?", True)
        assert not espera_respuesta("Hecho. ¿Necesitas algo más?") and not espera_respuesta("Son las tres.")
        ej, con = cacharro_juego.es_juego, {"valorant-win64-shipping", "javaw"}
        assert ej(r"C:\Riot Games\VALORANT-Win64-Shipping.exe", False, con)
        assert not ej("C:/x/javaw.exe", False, con) and ej("C:/x/javaw.exe", True, con)
        assert not ej("C:/x/chrome.exe", True, con, True) and not ej("C:/x/raro.exe", True, con)
        v, hay = cacharro_juego.Vigia(), lambda: (7, "Juego")
        v.mira(True, hay)
        assert not v.activo  # once could be a window passing by
        v.mira(True, hay)
        assert v.activo and v.pid == 7
        v.mira(True, lambda: None, lambda _p: True)
        assert v.activo  # alt-tab: the game is still open
        v.pon(False, hay)
        v.mira(True, hay)
        v.mira(True, hay)
        assert not v.activo  # taken off by hand: not again for this game
        v.pon(True, hay)
        v.mira(True, lambda: None, lambda _p: False)
        assert not v.activo  # by hand, but over a game: until it is closed
        v.pon(True, lambda: None)
        v.mira(True, lambda: None, lambda _p: False)
        assert v.activo  # by hand with no game: until told
        print("mic:", pick_mic(""), list_mics())
        print("desktop checks ok")
    else:
        main()
