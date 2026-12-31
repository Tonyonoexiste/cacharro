"""Cacharro: simple orders are done inside the PC, said in any normal way, and nothing else is taken for one."""

import re
import sys

import pytest

from ultron import cacharro_rapido as r
from ultron.server import assistant_tools, cacharro_apps, pc_control
from ultron.server import ultron_brain as b
from ultron.server import ultron_safety as us


@pytest.fixture(autouse=True)
def pc(tmp_path, monkeypatch):
    """Invented programs; nothing is opened or moved."""
    monkeypatch.setattr(us, "DB_PATH", tmp_path / "x.db")
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    apps = [cacharro_apps.App(n, "x", n) for n in ("Roblox Player", "WhatsApp", "Spotify", "Discord", "Google Chrome")]
    monkeypatch.setattr(cacharro_apps, "todas", lambda: apps)
    monkeypatch.setattr(r, "_de", lambda app: [])
    hechas = []
    antes = b._run_tool

    def tool(conv, name, args, said=""):
        if name in ("window_control", "open_app", "media_control"):
            hechas.append((name, args))
            return "Hecho."
        return antes(conv, name, args, said)

    monkeypatch.setattr(b, "_run_tool", tool)
    return hechas


HORA = r"(Son las|Es la) \d\d:\d\d\."


@pytest.mark.parametrize("dicho", [
    "¿Qué hora es?", "Cacharro, ¿qué hora es?", "¿Se acarro? ¿Qué hora es?", "¿Me puedes decir la hora, por favor?", "¿Sabes qué hora es?",
    "dime qué hora es ahora", "qué hora tienes", "oye, me dices la hora", "¿Qué hora es en Barcelona?", "la hora porfa",
])  # fmt: skip
def test_la_hora(dicho):
    assert re.fullmatch(HORA.replace(r"(Son", r"(En Barcelona (son las|es la)|Son"), b._instant("t", dicho) or ""), dicho


def test_otras_preguntas_sencillas(monkeypatch):
    assert b._instant("t", "¿qué hora es en Japón?").startswith("En Japón ")
    assert b._instant("t", "¿Qué día es mañana?").startswith("Mañana es ")
    assert b._instant("t", "¿a qué día estamos?").startswith("Hoy es ")
    for dicho, sale in {
        "¿Cuánto es 25 por 4?": "Son 100.", "cuánto son dos más dos": "Son 4.", "calcula el 20% de 150": "Son 30.", "cuánto es 10 entre 4": "Son 2,5.",
        "cuánto es 1.500 x 2": "Son 3.000.", "cuánto es 5 entre 0": "No se puede dividir entre cero.", "¿cuánto es 0,1 más 0,2?": "Son 0,3.",
    }.items():  # fmt: skip
        assert b._instant("t", dicho) == sale, dicho


def test_temporizador(monkeypatch):
    puestos = []
    monkeypatch.setattr(assistant_tools, "pon_aviso", lambda c, t: puestos.append(t))
    assert b._instant("t", "ponme un temporizador de 10 minutos") == "Vale, te aviso en 10 minutos."
    assert b._instant("t", "avísame en una hora y media") == "Vale, te aviso en una hora y media."
    assert puestos == ["ya han pasado 10 minutos", "ya ha pasado una hora y media"]


V = "window_control"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
@pytest.mark.parametrize(("dicho", "accion", "app", "pantalla"), [
    ("Ponte Roblox en la segunda pantalla.", "move", "roblox", "segunda"), ("mueve esto a la otra pantalla", "move", "", "otra"),
    ("¿puedes pasarme Discord a la segunda pantalla?", "move", "discord", "segunda"), ("pásalo a la pantalla principal", "move", "", "principal"),
    ("quiero que pongas Spotify en el monitor de la izquierda", "move", "spotify", "izquierda"), ("en la segunda pantalla abre Netflix", "open", "netflix", "segunda"),
    ("abre WhatsApp en mi segunda pantalla porfa", "open", "whatsapp", "segunda"), ("pon esta ventana en la pantalla 2", "move", "", "segunda"),
    ("En Chrome, abre Netflix.", "open", "netflix", None), ("minimiza Discord", "minimize", "discord", None), ("minimízalo", "minimize", "", None),
    ("¿me minimizas todo?", "show_desktop", "", None), ("maximiza la ventana", "maximize", "", None), ("pon Spotify a la derecha", "right_half", "spotify", None),
    ("cambia a Discord", "focus", "discord", None), ("pon Chrome en pantalla completa", "maximize", "chrome", None),
])  # fmt: skip
def test_ventanas(pc, dicho, accion, app, pantalla):
    assert b._instant("t", dicho) == "Hecho.", dicho
    (nombre, x), = pc
    assert (nombre, x["action"], x["app"], x.get("screen")) == (V, accion, app, pantalla)


@pytest.mark.parametrize("dicho", ["¿me puedes abrir Discord, porfa?", "quiero que me abras Discord", "¿me abres Discord?", "abre Discord ahora", "venga, abre Discord ya"])
def test_abrir_dicho_de_cualquier_manera(pc, dicho):
    assert b._instant("t", dicho) == "Hecho." and pc[0][0] == "open_app", dicho


@pytest.mark.parametrize("dicho", [
    "a qué hora es la cena", "qué hora es buena para cenar", "pregúntale a Ana qué hora es", "pon la luz a la derecha", "pon un vídeo de gatos en la segunda pantalla",
    "qué hay en la segunda parte de la película", "abre Discord en la segunda pantalla y escribe hola", "cuánto es un kilo de pan", "cuánto es mucho",
    "en mi segunda pantalla selecciona el segundo vídeo", "qué hora es en la luna", "me gusta la segunda pantalla", "cómo minimiza Windows las ventanas",
    "cambia a otro tema de conversación", "qué día es el cumpleaños de Ana", "en mi segunda pantalla",
])  # fmt: skip
def test_lo_demas_es_para_la_ia(pc, dicho):
    assert r.resuelve(dicho) is None and not pc


def test_sabe_cuando_la_orden_esta_entera():
    assert {t: r.completa(t) for t in ("¿qué hora es?", "sube el volumen", "mueve esto a la otra pantalla", "para")} == dict.fromkeys(
        ("¿qué hora es?", "sube el volumen", "mueve esto a la otra pantalla", "para"), 2)  # fmt: skip
    assert r.completa("abre Discord") == r.completa("pon Roblox en la segunda pantalla") == 1
    for t in ("abre", "abre el", "abre la aplicación de", "minimiza", "manda un mensaje a Ana", "pon", "cuéntame algo", ""):
        assert r.completa(t) == 0, t


def test_elige_y_encaja():
    p = [{"h": 1, "mon": (0, 0, 1920, 1080), "principal": True}, {"h": 2, "mon": (-1536, 0, 0, 864), "principal": False}]
    assert [r.elige(p, c, 1)["h"] for c in ("segunda", "otra", "principal", "izquierda", "derecha")] == [2, 2, 1, 2, 1]
    assert r.elige(p, "otra", 2)["h"] == 1 and r.elige(p[:1], "segunda") is None
    assert r.encaja((0, 0, 1920, 1040), (0, 0, 1920, 1040), (-1536, 0, 0, 824)) == (-1536, 0, 1536, 824)
    assert r.encaja((1120, 0, 1920, 600), (0, 0, 1920, 1040), (-1536, 0, 0, 824)) == (-800, 0, 800, 600)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_una_sola_pantalla(monkeypatch):
    monkeypatch.setattr(r, "_pantallas", lambda: [{"h": 1, "mon": (0, 0, 1, 1), "work": (0, 0, 1, 1), "principal": True}])
    assert "una pantalla" in r._abre_en("discord", "segunda", "", "") and pc_control
