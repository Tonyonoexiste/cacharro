"""Cacharro: when it is being called and when it isn't (all taken from what it really heard)."""

import pytest

from ultron import cacharro_nombre as n

LLAMAN = ["¡Chacarro!", "Cacharro", "Oye, cacharro.", "¡Ey casarro!", "A ver, ¡cacharro!", "Che carro", "Chao, carro.", "¡Caciaro!",
          "¡Cacharrú!", "¡Cacharrón!", "Cachorro.", "Cachar.", "¡Cacharlo!", "Quizás es ¡Ey, cacharro!", "¿Cacharro? ¿Cacharro?",
          "Hoy echa carro.", "Hoy hecha carro.", "Hecha carro.", "Eicha carro quita el modo juego.", "Oji Chacarro"]
NO = ["¡Claro!", "Ya, claro, me viene por la espalda", "carro", "Cacho de codo el flipper 0", "La cacharro es...", "chao", "Un caro par",
      "que yo le he dicho cacharro", "Cambiar el nombre", "Calla, que te calles.", "cada vez un poco.", "acaso", "Nacho.", "Hoy es claro", "el día de agarro", "Hoy ha comprado un carro", "Oye, claro", "Ay, qué caro", "Gracias.", ""]


@pytest.mark.parametrize("nombre", ["Cacharro", "Chacarro"])
def test_llamadas(monkeypatch, nombre):
    monkeypatch.setattr(n, "nombre", lambda: nombre)
    assert [t for t in LLAMAN if n.llamada(t) is None] == []
    assert [t for t in NO if n.llamada(t) is not None] == []
    assert n.quitar("A ver, chacarro, abre Discord") == "abre Discord"
    assert n.quitar("Cacharro, ¿qué hora es?") == "qué hora es?"
    assert n.quitar("abre Discord") == "abre Discord"


def test_otro_nombre(monkeypatch):
    monkeypatch.setattr(n, "nombre", lambda: "Albert")
    assert n.llamada("Oye Alberto, abre Discord") is not None
    assert n.llamada("Cacharro") is None and n.llamada("al ver eso") is None
