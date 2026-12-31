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


def _de_un_tiron(monkeypatch, dicho, sigue):
    """«Cacharro, …» in one go. sigue: more voice came in while it was understanding."""
    oido = []

    class Stream:
        def __init__(self):
            self.xs = [True] * 12 + [False] * 6 + ([True] * 5 if sigue else [])
            self.read_available = 0

        def read(self, n):
            if not self.xs:
                ears.restart.set()
            voz = self.xs.pop(0) if self.xs else False
            return (np.full((n, 1), 3000 if voz else 0, np.int16), False)

    st = Stream()

    def burst(wake, audio):
        st.read_available = ud.CHUNK if sigue else 0
        return dicho

    monkeypatch.setattr(ud.voice_id, "is_owner", lambda a: True)
    monkeypatch.setattr(ud, "_ding", lambda: None)
    mouth = NS(speaking=False, last_spoke=0.0, stop=lambda: None)
    ears = ud.Ears(NS(s={"listening": True, "follow_up_s": 6}, hud_listening=False, conversing=False, set_state=lambda s: None, mouth=mouth))
    ears.gpu = True
    monkeypatch.setattr(ears, "burst_text", burst)
    monkeypatch.setattr(ears, "_entendido", lambda audio, t: oido.append("ya"))

    def hear(*a, **k):
        oido.append("espera")
        ears.restart.set()

    monkeypatch.setattr(ears, "_hear", hear)
    ears._loop(st, None, None)
    return oido


def test_a_whole_simple_order_is_answered_without_waiting(monkeypatch):
    assert _de_un_tiron(monkeypatch, "Cacharro, ¿qué hora es?", False) == ["ya"]
    assert _de_un_tiron(monkeypatch, "Cacharro, ¿qué hora es?", True) == ["espera"]
    assert _de_un_tiron(monkeypatch, "Cacharro, cuéntame algo", False) == ["espera"]
