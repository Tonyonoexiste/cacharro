"""Cacharro reacts to what it's told: which words mean what, and the AI's tag never gets spoken."""

import pytest
from PIL import Image

from ultron import cacharro_gestos as G

CASOS = {
    "sonrojo": ["Muy bien", "Está muy bien", "Muy buen trabajo", "Buen trabajo, Cacharro", "Qué bien lo haces", "Eres el mejor", "Eres muy listo",
                "Lo has hecho genial", "Has hecho muy bien", "Perfecto, gracias", "Muchas gracias", "Eres un crack", "Estoy orgulloso de ti", "¡Qué guapo eres!",
                "Oye Cacharro, muy buen trabajo", "Gracias, eres increíble", "Me gustas", "Así me gusta", "Bien hecho", "Pon música, eres el mejor", "No está mal, eres muy bueno"],
    "amor": ["Te quiero", "Te quiero mucho", "Te amo", "Me encantas", "Eres el amor de mi vida"],
    "triste": ["Eres tonto", "Eres muy malo", "Qué inútil eres", "Lo has hecho fatal", "No sirves para nada", "Te odio", "Estoy triste", "Eres una basura", "No me gustas"],
    "risa": ["Jajaja", "ja ja ja", "Qué gracioso", "Eres muy gracioso", "Me parto de risa"],
    "sorpresa": ["No te lo vas a creer", "¡Guau!", "¡Madre mía!"],
    "": ["Pon música", "Enciende la luz", "¿Qué tiempo hace?", "Te quiero preguntar una cosa", "Quiero que me digas la hora", "¿Eres rápido?", "¿Eres bueno en mates?",
         "No eres muy listo que digamos", "¿Qué tal estás?", "Busca el mejor restaurante", "Manda un correo a Ana y dile que muy buen trabajo con la presentación de ayer por la tarde",
         "No está muy bien", "Apaga la luz, gracias a ti veo", "Pon la canción te quiero", "Dile a Ana que hola, te quiero", "Busca vídeos de eres tonto", "¿Qué es una mierda?", "Baja el volumen", "No está bien", "Vale", ""],
}


@pytest.mark.parametrize(("dicho", "que"), [(d, q) for q, ds in CASOS.items() for d in ds])
def test_de(dicho, que):
    assert G.de(dicho) == que


@pytest.mark.parametrize("trozos", [["[sonrojo] Gracias, señor."], ["[son", "rojo", "] ", "Gracias, señor."], ["[", "SONROJO]Gracias, ", "señor."], [{"x": 1}, "Gracias, ", "[sonrojo] señor."]])
def test_filtra(trozos):
    visto = []
    out = "".join(x for x in G.filtra(trozos, visto.append) if isinstance(x, str))
    assert (out.strip(), visto) == ("Gracias, señor.", ["sonrojo"])


def test_filtra_deja_lo_demas():
    assert "".join(G.filtra(["Mira [1", "] y [algo largo que no acaba"], print)) == "Mira [1] y [algo largo que no acaba"


def test_dibujo():
    cara = Image.new("RGBA", (200, 260), (0, 0, 0, 0))
    cara.paste((240, 200, 170, 255), (40, 20, 160, 240))
    p = G.puntos(200, 260, [0.5, 0.6, 0.2], [0.38, 0.35, 0.62, 0.35])
    (x1, y1), (x2, _) = p["mofletes"]
    assert x1 < 76 < 124 < x2 and 0.35 * 260 < y1 < 0.6 * 260  # under the eyes, beside the mouth
    for que in G.GESTOS:
        for t in (0, 0.2, 2, 5.9, 7):
            g = G.fuerza(t)
            im = G.cara(cara, p, que, g, t)
            assert im.getchannel("A").tobytes() == cara.getchannel("A").tobytes()  # never outside the figure
            G.aire(im.copy(), que, g, t, 100, 30, 200, 260)
    assert G.cara(cara, p, "sonrojo", 1, 2).getpixel((round(x1), round(y1)))[1] < 160
    assert G.puntos(200, 260, [], []) is None  # no face: only the hearts


@pytest.mark.parametrize(("imagen", "gestos", "sale"), [(7, True, True), (0, True, False), (7, False, False)])
def test_solo_los_personajes(monkeypatch, imagen, gestos, sale):
    from ultron.server import cacharro_api as A

    monkeypatch.setattr(A, "look", lambda: {**A.DEFAULTS, "imagen": imagen, "gestos": gestos})
    monkeypatch.setattr(A, "_GESTO", {"que": "", "at": 0.0})
    A.gesto("sonrojo")
    assert (A._GESTO["que"] == "sonrojo") is sale
