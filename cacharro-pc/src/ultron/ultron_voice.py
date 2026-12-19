"""Ultron's voice: a deep Edge neural voice plus a metallic, layered effect.

Used by the desktop app, the HUD (/v1/ultron/speak) and Telegram voice notes.
ponytail: plain numpy/scipy filters (comb + doubling + ring mod), no DSP library.
Tune with ULTRON_VOICE / ULTRON_PITCH / ULTRON_FX (0 = clean, 1 = default, 2 = heavy).
"""

from __future__ import annotations

import asyncio
import io
import os
import re
import threading

import numpy as np

VOICE = os.environ.get("ULTRON_VOICE", "es-ES-AlvaroNeural")  # Cacharro: voz española
PITCH = os.environ.get("ULTRON_PITCH", "+0Hz")  # Cacharro: natural pitch (Ultron was -6Hz)
RATE = os.environ.get("ULTRON_RATE", "+0%")
# Hindi (Devanagari) read by an English voice comes out mangled: it gets a Hindi voice.
HINDI_VOICE = os.environ.get("ULTRON_HINDI_VOICE", "hi-IN-MadhurNeural")
# Hindi in Latin letters ("haan sir, koi aur baat") too: the model often writes it that
# way, and the Hindi voice reads it far better (Whisper check: 0.97 vs 0.78 match).
# ponytail: a word list, not a language model; grow it from what Ultron actually says.
_HINGLISH = set(
    "hai hain tha thi nahi nahin kya kyun kyon haan aur toh bhi abhi kuch koi baat kar karo "
    "karna karenge karunga raha rahi rahe gaya gayi bolo batao theek thik accha acha aap tum "
    "mujhe aapka aapki aapko kaise kaisa kab kahan yeh woh mein ka ki ke ko se ne lekin "
    "kyunki bahut zyada thoda thodi chahiye sakta sakte hoga hogi baad pehle aaj kal".split()
)


def is_hindi(text: str) -> bool:
    """Devanagari, or mostly Hindi words written in Latin letters."""
    if os.environ.get("CACHARRO_LANG", "es") == "es" and not re.search("[\u0900-\u097f]", text):
        return False  # Cacharro: en español "se", "ne"... no son hindi
    if re.search("[\u0900-\u097f]", text):
        return True
    words = re.findall(r"[a-z]+", text.lower())
    hits = sum(w in _HINGLISH for w in words)
    return hits >= 2 and hits >= 0.25 * len(words)


def fx(audio: np.ndarray, sr: int, amount: float | None = None) -> np.ndarray:
    """Metallic resonance + a second, slightly late voice + a faint digital buzz."""
    from scipy.signal import butter, lfilter

    k = float(os.environ.get("ULTRON_FX", "0")) if amount is None else amount  # Cacharro: clean by default
    x = audio.mean(axis=1) if audio.ndim > 1 else audio
    x = x.astype(np.float32)
    if k <= 0:
        return x
    d = int(sr * 0.0085)  # ~118 Hz comb = hollow metal-mask ring
    a = np.zeros(d + 1)
    a[0], a[d] = 1.0, -0.5
    comb = lfilter([1.0], a, x)
    late = np.concatenate([np.zeros(int(sr * 0.021), np.float32), x])[
        : len(x)
    ]  # layered "many voices"
    b, a2 = butter(2, 260 / (sr / 2))
    low = lfilter(b, a2, x)
    t = np.arange(len(x)) / sr
    ring = x * np.sin(2 * np.pi * 46 * t)
    y = x + k * (0.32 * comb + 0.28 * late + 0.55 * low + 0.12 * ring)
    peak = float(np.max(np.abs(y))) or 1.0
    return (y / peak * 0.9).astype(np.float32)


def warm() -> None:
    """Import the voice libraries in the background so the first reply isn't late.

    scipy.signal alone took ~40 s to import on a busy PC, and the HUD waited on
    it before speaking the first sentence after every server start.
    """

    def load() -> None:
        import edge_tts  # noqa: F401
        import scipy.signal  # noqa: F401
        import soundfile  # noqa: F401

    threading.Thread(target=load, name="ultron-voice-warm", daemon=True).start()


# Cacharro: tone variants of a voice, written "es-ES-AlvaroNeural@grave" -> (pitch, rate).
VARIANTES = {
    "grave": ("-10Hz", "-4%"),
    "aguda": ("+12Hz", "+0%"),
    "rapida": ("+0Hz", "+15%"),
    "tranquila": ("-3Hz", "-12%"),
}
_AZURE_CACHE: dict[str, object] = {}


def _azure_conf() -> tuple[str, str]:
    """Azure Speech key and region: env first, then cloud-keys.env (saved from the app later)."""
    key = os.environ.get("AZURE_SPEECH_KEY", "")
    region = os.environ.get("AZURE_SPEECH_REGION", "")
    if not (key and region):
        try:
            from ultron.core.paths import get_config_dir

            for line in (get_config_dir() / "cloud-keys.env").read_text(encoding="utf-8-sig").splitlines():
                k, _, v = line.strip().partition("=")
                if k == "AZURE_SPEECH_KEY" and not key:
                    key = v.strip()
                elif k == "AZURE_SPEECH_REGION" and not region:
                    region = v.strip()
        except OSError:
            pass
    return key, region.lower()


def azure_voces(force: bool = False) -> dict[str, str]:
    """Spain voices of the user's Azure Speech account: {"azure:es-ES-ArnauNeural": "Arnau"}."""
    import time

    import httpx

    key, region = _azure_conf()
    if not (key and region):
        return {}
    c = _AZURE_CACHE.get("voces")
    if c and not force and time.time() - c[0] < 3600 and c[1] == key:  # type: ignore[index]
        return c[2]  # type: ignore[index]
    try:
        r = httpx.get(
            f"https://{region}.tts.speech.microsoft.com/cognitiveservices/voices/list",
            headers={"Ocp-Apim-Subscription-Key": key},
            timeout=10,
        )
        r.raise_for_status()
        out = {
            f"azure:{v['ShortName']}": v.get("DisplayName") or v["ShortName"]
            for v in r.json()
            if v.get("Locale") == "es-ES"
        }
    except Exception:
        out = {}
    _AZURE_CACHE["voces"] = (time.time(), key, out)
    return out


def _azure(text: str, name: str, pitch: str, rate: str) -> bytes:
    import html

    import httpx

    key, region = _azure_conf()
    if not (key and region):
        raise RuntimeError("Azure Speech isn't set up")
    ssml = (
        f"<speak version='1.0' xml:lang='es-ES'><voice name='{html.escape(name)}'>"
        f"<prosody pitch='{pitch}' rate='{rate}'>{html.escape(text)}</prosody></voice></speak>"
    )
    r = httpx.post(
        f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
        headers={
            "Ocp-Apim-Subscription-Key": key,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm",
            "User-Agent": "cacharro",
        },
        content=ssml.encode("utf-8"),
        timeout=20,
    )
    r.raise_for_status()
    return r.content


def synth(text: str, voice: str | None = None) -> tuple[np.ndarray, int]:
    """Text -> (mono float32 audio with the Ultron effect, sample rate). Needs internet (Edge TTS)."""
    import edge_tts
    import soundfile as sf

    name, _, var = (voice or VOICE).partition("@")
    pitch, rate = VARIANTES.get(var, (PITCH, RATE))
    raw = None
    if name.startswith("azure:"):
        try:
            raw = _azure(text, name[6:], pitch, rate)
        except Exception as exc:  # no key, no quota left, no internet: the free voice
            import logging

            logging.getLogger(__name__).warning("Azure voice failed (%s); using Álvaro", exc)
            name = VOICE

    async def grab() -> bytes:
        buf = b""
        async for chunk in edge_tts.Communicate(
            text,
            HINDI_VOICE if is_hindi(text) else name,
            rate=rate,
            pitch=pitch,
        ).stream():
            if chunk["type"] == "audio":
                buf += chunk["data"]
        return buf

    data, sr = sf.read(io.BytesIO(raw or asyncio.run(grab())), dtype="float32")
    return fx(data, sr), sr


def wav_bytes(
    audio: np.ndarray, sr: int, fmt: str = "WAV", subtype: str | None = None
) -> bytes:
    import soundfile as sf

    out = io.BytesIO()
    sf.write(out, audio, sr, format=fmt, subtype=subtype)
    return out.getvalue()


if __name__ == "__main__":
    import sys

    os.environ["CACHARRO_LANG"] = "hi"  # the Hinglish checks below
    assert is_hindi("Haan, sir, koi aur baat?")
    os.environ["CACHARRO_LANG"] = "es"
    assert not is_hindi("Se ha enviado el correo, ¿algo más que necesites?")
    os.environ["CACHARRO_LANG"] = "hi"

    sr = 24000
    tone = np.sin(2 * np.pi * 220 * np.arange(sr) / sr).astype(np.float32) * 0.5
    y = fx(tone, sr, 0.5)  # the robot effect when asked for (off by default)
    assert (
        y.shape == tone.shape and np.max(np.abs(y)) <= 0.91 and not np.allclose(y, tone)
    )
    assert np.allclose(fx(tone, sr, 0), tone)
    assert is_hindi("Haan, sir, Vishal sir ne kiya hai. Koi aur baat?")
    assert is_hindi(
        "Aaj Hyderabad mein clear sky hai, temperature 23.7°C aur feels like 24.9°C."
    )
    assert is_hindi("नमस्ते सर")
    assert not is_hindi("It's 12:26 AM. Your latest email is from GitHub.")
    assert not is_hindi("Open my email and read the latest message to me.")
    print("ultron fx ok")
    if len(sys.argv) > 1:  # python -m ultron.ultron_voice out.wav "text"
        a, r = synth(
            sys.argv[2] if len(sys.argv) > 2 else "I am Ultron. How can I help, sir?"
        )
        open(sys.argv[1], "wb").write(wav_bytes(a, r))
        print("wrote", sys.argv[1])
