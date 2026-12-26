"""Cacharro: what is saved (memory, shopping, notes) can be corrected in its place."""

import pytest

from ultron.server import cacharro_extras as ex
from ultron.server import cacharro_memoria as me
from ultron.server import ultron_brain as b
from ultron.server import ultron_safety as us


@pytest.fixture(autouse=True)
def limpio(tmp_path, monkeypatch):
    monkeypatch.setattr(us, "DB_PATH", tmp_path / "x.db")
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))


def test_memoria_se_corrige_en_su_sitio():
    me.guarda("me gusta el té")
    me.guarda("me llamo Toni")
    uno, dos = me.todo()
    assert me.cambia(uno["id"], "me gusta el café.") == "Me gusta el café"
    assert [x["texto"] for x in me.todo()] == ["Me gusta el café", "Me llamo Toni"]
    me.cambia(uno["id"], "me llamo Leo")  # two names can't both be true
    assert [x["texto"] for x in me.todo()] == ["Me llamo Leo"]
    with pytest.raises(ValueError, match="ya no está"):
        me.cambia(dos["id"], "me llamo Ana")
    with pytest.raises(ValueError, match="No guardo"):
        me.cambia(uno["id"], "mi pin es 4821")
    assert [x["texto"] for x in me.todo()] == ["Me llamo Leo"]


def test_lista_se_corrige_y_sigue_marcada():
    ex.anade("compra", ["leche", "pan"])
    leche, pan = ex.lista("compra")
    ex.marca(leche["id"], True)
    ex.cambia(leche["id"], " leche de  avena ")
    assert {(x["texto"], x["hecho"]) for x in ex.lista("compra")} == {("pan", False), ("leche de avena", True)}
    ex.cambia(leche["id"], "Pan")
    assert [x["texto"] for x in ex.lista("compra")] == ["Pan"]
    for malo in ("", "  "):
        with pytest.raises(ValueError):
            ex.cambia(leche["id"], malo)
    with pytest.raises(ValueError):
        ex.cambia(999, "x")


def test_por_voz():
    ex.anade("compra", ["leche", "pan"])
    assert b._instant("t", "cambia la leche por leche de avena en la lista de la compra") == "Cambiado: leche por leche de avena."
    assert b._instant("t", "en la lista cambia pan por tortitas") == "Cambiado: pan por tortitas."
    assert "No tengo" in b._instant("t", "cambia arroz por pasta en la lista")


def test_ni_listas_ni_notas_guardan_claves():
    ex.anade("notas", ["cambiar la contraseña del wifi"])
    nota = ex.lista("notas")[0]
    for malo in ("la contraseña del wifi es hola1234", "PIN: 4821"):
        with pytest.raises(ValueError, match="No guardo"):
            ex.anade("notas", [malo])
        with pytest.raises(ValueError, match="No guardo"):
            ex.cambia(nota["id"], malo)
    assert [x["texto"] for x in ex.lista("notas")] == ["cambiar la contraseña del wifi"]
