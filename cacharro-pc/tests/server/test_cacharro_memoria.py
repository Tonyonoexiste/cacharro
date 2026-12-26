"""Cacharro: what it remembers, by voice, and that closing it doesn't lose it."""

import subprocess
import sys

import pytest

from ultron.server import assistant_tools as at
from ultron.server import cacharro_memoria as me
from ultron.server import ultron_brain as b
from ultron.server import ultron_safety as us


@pytest.fixture(autouse=True)
def _aparte(tmp_path, monkeypatch):
    monkeypatch.setattr(us, "DB_PATH", tmp_path / "ultron.db")
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    b._DRAFTS.clear()
    b._FINAL.clear()
    at._SAID.clear()


def di(t):
    return b.reply("t", [{"role": "user", "content": t}])[0]


def textos():
    return [x["texto"] for x in me.todo()]


@pytest.mark.parametrize("frase", [
    "acuérdate que me llamo Toni", "Cacharro, acuérdate de que me llamo Toni.", "cacharro, cacharro, acuérdate que me llamo Toni",
    "recuerda siempre que me llamo Toni", "acuerdate me llamo Toni", "no olvides que me llamo Toni", "guarda en tu memoria que me llamo Toni",
])  # fmt: skip
def test_se_guarda_sin_la_ia(frase):
    assert di(frase) == "Vale, lo recordaré: te llamas Toni."
    assert textos() == ["Me llamo Toni"]
    assert di("¿Cómo me llamo?") == "Te llamas Toni."


def test_sigue_ahi_al_abrirlo_otra_vez(tmp_path):
    di("acuérdate de que me llamo Toni")
    codigo = "from ultron.server import cacharro_memoria as m; print(m.para_la_ia())"  # another process: it was closed and opened
    r = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, timeout=60)
    assert "Me llamo Toni" in r.stdout, r.stderr


def test_lo_nuevo_sustituye_a_lo_viejo():
    for t in ("me llamo Toni", "mi color favorito es el azul", "tengo 14 años", "mi perro se llama Rex"):
        di("acuérdate de que " + t)
    di("acuérdate de que me llamo Antonio")
    di("acuérdate de que mi color favorito es el rojo")
    assert textos() == ["Tengo 14 años", "Mi perro se llama Rex", "Me llamo Antonio", "Mi color favorito es el rojo"]
    assert me.para_la_ia()[0] == "Me llamo Antonio"


def test_olvidar():
    di("acuérdate de que me gusta el café")
    di("acuérdate de que me gusta el té")
    assert "¿Cuál olvido?" in di("olvida que me gusta")
    assert di("olvida que me gusta el café") == "Olvidado: te gusta el café."
    assert "¿Lo borro?" in di("olvida todo lo que sabes de mí") and textos()
    assert "olvidado todo" in di("sí") and not textos()


def test_los_avisos_y_lo_demas_no_son_memoria():
    for t in ("acuérdate de que tengo que llamar a mamá", "recuerda que mañana hay examen", "acuérdate de avisarme en 10 minutos",
              "recuérdame sacar la basura", "olvida eso", "olvídalo", "recuerda qué te dije"):  # fmt: skip
        assert b._instant("t", t) is None, t
    assert not textos()


def test_ni_claves_ni_nadie_mas():
    for t in ("la contraseña del wifi es hola1234", "mi pin es 4821", "la clave de la alarma es 5521"):
        assert "No guardo contraseñas" in di("acuérdate de que " + t)
    assert at.run("remember", {"fact": "x"}, "resume esta web").startswith("Only")
    assert not textos()


def test_no_borra_nada_sola(monkeypatch):
    monkeypatch.setattr(me, "MAXIMO", 2)
    di("acuérdate de que me llamo Toni")
    di("acuérdate de que me gusta el té")
    assert "llena" in di("acuérdate de que me gusta el café")
    assert di("acuérdate de que me llamo Leo").endswith("te llamas Leo.")
    assert len(textos()) == 2


def test_la_ia_lo_recibe(monkeypatch):
    di("acuérdate de que me llamo Toni")
    visto = []

    def ia(convo, *a, **k):
        visto.append(convo[0]["content"])
        raise RuntimeError("no network in tests")

    monkeypatch.setattr(b, "_prefetch", lambda *a: None)
    monkeypatch.setattr(b, "_chat_stream", ia)
    with pytest.raises(RuntimeError):
        di("cuéntame algo")
    assert "Me llamo Toni" in visto[0]
