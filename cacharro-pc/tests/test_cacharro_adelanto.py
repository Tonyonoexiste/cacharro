"""Cacharro starts understanding at the first short silence, and never loses what comes after a pause."""

import time
from types import SimpleNamespace as NS

import numpy as np

from ultron import ultron_desktop as ud


def _oye(monkeypatch, plan):
    """plan: seconds of voice, silence, voice… Returns (heard, transcriptions, seconds waited after the voice)."""
    monkeypatch.setattr(ud.voice_id, "is_owner", lambda a: True)
    dicho, veces = [], []

    class Stream:
        def __init__(self):
            self.xs = [i % 2 == 0 for i, s in enumerate(plan) for _ in range(round(s / 0.08))]
            self.fin = None

        def read(self, n):
            time.sleep(0.08)
            voz = self.xs.pop(0) if self.xs else False
            if voz:
                self.fin = time.time()
            return (np.full((n, 1), 3000 if voz else 0, np.int16), False)

    def transcribe(audio, **k):
        time.sleep(0.3)
        seg = round(float((np.abs(audio) > 0.01).mean()) * len(audio) / 16000, 1)
        veces.append(seg)
        return [NS(text=f"{seg} segundos de orden")], None

    app = NS(s={"pause_s": 0.75}, conversing=False, set_state=lambda s: None, mouth=NS(echo=lambda t: False, stop=lambda: None))
    ears = ud.Ears(app)
    ears.gpu = True
    monkeypatch.setattr(ears, "_answer", lambda t: dicho.append((t, time.time())))
    st = Stream()
    ears._hear(st, NS(transcribe=transcribe), [], 20, wake_word=True, voiced=False)
    time.sleep(0.1)
    return dicho[0][0], veces, dicho[0][1] - st.fin


def test_the_wait_and_the_work_overlap(monkeypatch):
    texto, veces, espera = _oye(monkeypatch, [0.8])
    assert texto.startswith("0.8") and len(veces) == 1
    assert espera < 1.0  # 0.75 + 0.3 one after the other


def test_a_pause_in_the_middle_loses_nothing(monkeypatch):
    texto, veces, _ = _oye(monkeypatch, [0.8, 0.56, 0.8])
    assert texto.startswith("1.6"), (texto, veces)
