"""Escucha continua offline con Vosk: detecta "hey cacharro" y manda la orden al cerebro.

Ejemplos:  "hey cacharro, ¿tengo correos nuevos?"   (todo seguido)
           "oye cacharro"  ->  "¿Sí?"  ->  "abre spotify"   (en dos pasos)
"""
import json
import queue
import re
import threading
import time
import unicodedata
from pathlib import Path

MODEL_DIR = Path(__file__).parent / "data" / "vosk-model-es"
RATE = 16000


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFD", t.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


class Voice:
    def __init__(self, brain, log, get_settings):
        self.brain, self.log, self.get_settings = brain, log, get_settings
        self.running = False
        self.speaking = False
        self.status = "apagado"
        self._thread = None

    # ---------- voz de salida ----------
    def say(self, text: str):
        if not text or not self.get_settings().get("speak_replies", True):
            return
        self.speaking = True
        try:
            import pyttsx3
            eng = pyttsx3.init()
            for v in eng.getProperty("voices"):
                if "es" in (v.id + v.name).lower() and ("spanish" in v.name.lower() or "espa" in v.name.lower()
                                                         or "helena" in v.name.lower() or "pablo" in v.name.lower()
                                                         or "laura" in v.name.lower()):
                    eng.setProperty("voice", v.id)
                    break
            eng.setProperty("rate", 185)
            eng.say(text)
            eng.runAndWait()
        except Exception as e:
            self.log(f"⚠️ No puedo hablar: {e}")
        finally:
            time.sleep(0.3)
            self.speaking = False

    # ---------- escucha ----------
    def start(self):
        if self.running:
            return
        if not MODEL_DIR.exists():
            raise RuntimeError("Falta el modelo de voz. Ejecuta: python descargar_modelo.py")
        self.running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self.running = False
        self.status = "apagado"

    def _wake_regex(self):
        words = self.get_settings().get("wake_words") or ["cacharro"]
        alts = "|".join(re.escape(_norm(w)) for w in sorted(words, key=len, reverse=True))
        # tolera transcripciones típicas: cacharo, kacharro...
        alts += "|[ck]ach?arr?o"
        return re.compile(rf"\b(?:{alts})\b[\s,]*(.*)$")

    def _loop(self):
        import sounddevice as sd
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)
        model = Model(str(MODEL_DIR))
        rec = KaldiRecognizer(model, RATE)
        q: queue.Queue = queue.Queue()

        def cb(indata, frames, t, status):
            if not self.speaking:
                q.put(bytes(indata))

        awaiting_command_until = 0.0
        with sd.RawInputStream(samplerate=RATE, blocksize=8000, dtype="int16", channels=1, callback=cb):
            self.status = "escuchando"
            self.log("🎙️ Escuchando... di 'hey cacharro'")
            while self.running:
                try:
                    data = q.get(timeout=0.5)
                except queue.Empty:
                    continue
                if not rec.AcceptWaveform(data):
                    continue
                text = _norm(json.loads(rec.Result()).get("text", ""))
                if not text:
                    continue
                command = None
                m = self._wake_regex().search(text)
                if m:
                    command = m.group(1).strip()
                    if not command:
                        self.log("👂 ¿Sí?")
                        self.say("¿Sí?")
                        awaiting_command_until = time.time() + 8
                        continue
                elif time.time() < awaiting_command_until:
                    command = text
                if command:
                    awaiting_command_until = 0
                    self._handle(command)
        self.status = "apagado"

    def _handle(self, command: str):
        self.status = "pensando"
        self.log(f"🗣️ Tú: {command}")
        reply = self.brain.ask(command)
        self.log(f"🤖 Cacharro: {reply}")
        self.status = "hablando"
        self.say(reply)
        self.status = "escuchando" if self.running else "apagado"
