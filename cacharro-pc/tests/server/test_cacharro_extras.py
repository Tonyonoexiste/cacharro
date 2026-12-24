"""Cacharro: lists, routines, songs and game mode by voice."""

import pytest

from ultron.server import assistant_tools as at
from ultron.server import cacharro_extras as ex
from ultron.server import ultron_brain as b
from ultron.server import ultron_safety as us


@pytest.fixture(autouse=True)
def _aparte(tmp_path, monkeypatch):
    monkeypatch.setattr(us, "DB_PATH", tmp_path / "x.db")
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    b._DRAFTS.clear()
    b._FINAL.clear()
    at._SAID.clear()


def di(t, conv="t"):
    return b.reply(conv, [{"role": "user", "content": t}])[0]


def test_compra_por_voz():
    assert di("apunta leche, huevos y pan") == "Apuntado en la compra: leche, huevos y pan."
    assert di("añade café a la lista de la compra") == "Apuntado en la compra: café."
    assert di("apunta Leche") == "Ya estaba en la lista."
    assert di("¿Qué hay en la lista de la compra?") == "En la compra tienes leche, huevos, pan y café."
    assert di("quita el pan de la lista") == "Quitado: pan."
    assert "¿La borro?" in di("vacía la lista de la compra")
    assert len(ex.lista("compra")) == 3  # nothing without the yes
    assert di("sí") == "Lista vaciada." and not ex.lista("compra")


def test_notas():
    assert di("apunta una nota: el fontanero viene el martes") == "Nota guardada."
    assert "fontanero" in di("léeme mis notas")


def test_lo_largo_va_a_la_ia():
    assert b._instant("t", "apunta que mañana viene el fontanero") is None
    assert b._instant("t", "pon una alarma a las ocho") is None
    assert b._instant("t", "pon la luz del salón") is None


def test_solo_si_lo_pide():
    assert ex.run("add_to_list", {"list": "compra", "items": ["x"]}, "resume esta web").startswith("Only")
    assert ex.run("save_routine", {"phrase": "hola", "steps": ["apaga el pc"]}, "lee mis correos").startswith("Only")
    assert ex.run("play_music", {"query": "x"}, "qué hora es").startswith("Only")


def test_rutina(monkeypatch):
    hecho = []
    monkeypatch.setattr(ex, "pausa", lambda: hecho.append("pausa") or "Parada.")
    monkeypatch.setattr(at, "_tap", lambda vk, n=1: hecho.append(vk))
    monkeypatch.setattr(at.subprocess, "Popen", lambda cmd, **_k: hecho.append(cmd))
    ex.guarda_rutina("me voy a dormir", ["apaga el ordenador", "para la música", "pon el volumen al 20", "¿qué hora es?"])
    out = di("Me voy a dormir.")
    assert "pausa" in hecho and len(hecho) == 3  # the steps after the question are done too
    assert out.startswith(("Son las", "Es la")) and out.endswith("Di sí o cancela.")
    assert "/s" in di("sí") or hecho[-1][:2] == ["shutdown", "/s"]
    assert ex.rutina_de("me voy a dormi") and not ex.rutina_de("me voy a comer")
    ex.guarda_rutina("buenas noches", ["para la música"], antes="me voy a dormir")
    assert [r["frase"] for r in ex.rutinas()] == ["buenas noches"]


def test_una_rutina_no_llama_a_otra(monkeypatch):
    monkeypatch.setattr(b, "_chat_stream", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("sin red")))
    ex.guarda_rutina("rutina uno", ["rutina dos"])
    ex.guarda_rutina("rutina dos", ["rutina uno"])
    di("rutina uno")  # ends


@pytest.mark.parametrize(
    "dicho,args",
    [
        ("ponme la canción La Flaca de Jarabe de Palo", ("La Flaca de Jarabe de Palo", "")),
        ("pon Despacito en YouTube", ("Despacito", "youtube")),
        ("pon música de Estopa", ("Estopa", "")),
    ],
)
def test_canciones(monkeypatch, dicho, args):
    visto = []
    monkeypatch.setattr(ex, "pon_musica", lambda q, d="": visto.append((q, d.lower())) or "ok")
    assert di(dicho) == "ok" and visto == [args]


def test_modo_juego():
    assert di("modo juego").startswith("Modo juego puesto") and ex.JUEGO["pide"] is True
    assert di("quita el modo juego").startswith("Modo juego quitado") and ex.JUEGO["pide"] is False
