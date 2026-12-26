"""Cacharro: the personality the user gives it."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ultron import cacharro_caracter as car
from ultron.server import cacharro_api as api
from ultron.server import ultron_brain as b
from ultron.server import ultron_safety as us


@pytest.fixture(autouse=True)
def limpio(tmp_path, monkeypatch):
    monkeypatch.setattr(us, "DB_PATH", tmp_path / "x.db")
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    monkeypatch.setattr(api, "_home", lambda: tmp_path)


def di(t):
    return b._instant("t", t)


def test_sin_personalidad_no_cambia_nada():
    assert car.para_la_ia() == ""
    assert "ninguna" in di("quita tu personalidad")


def test_por_voz():
    assert di("Cacharro, quiero que seas más gracioso") == "Vale, a partir de ahora soy así: más gracioso."
    di("a partir de ahora sé un poco sarcástico")
    di("a partir de ahora te gusta el fútbol")
    di("quiero que te gusten los gatos")
    di("a partir de ahora no te gustan los lunes")
    assert car.leer() == {"como": "más gracioso, un poco sarcástico", "gusta": "el fútbol, los gatos", "no_gusta": "los lunes"}
    di("a partir de ahora no te gusta el fútbol")  # it can't be in both
    assert car.leer()["gusta"] == "los gatos" and car.leer()["no_gusta"] == "los lunes, el fútbol"
    assert "siempre" in di("vuelve a ser normal") and not any(car.leer().values())


def test_las_preguntas_y_lo_demas_van_a_la_ia():
    for t in ("¿te gusta el fútbol?", "te gusta el fútbol", "¿cómo eres?", "¿qué no te gusta?", "me gusta el té", "quiero que me ayudes"):
        assert di(t) is None, t
    assert "me llamo Albert" in di("a partir de ahora te llamas Albert")
    assert not any(car.leer().values())


def test_no_guarda_lo_que_no_debe():
    for malo in ("x" * 401, "su clave es sk-" + "a1B2" * 12):
        with pytest.raises(ValueError):
            car.poner(como=malo)
    assert not any(car.leer().values())


def test_la_ia_la_recibe_y_no_pisa_otros_ajustes(monkeypatch):
    api._save_look({**api.look(), "color": "#112233"})
    car.poner(como="pirata", gusta="el ron")
    assert api.look()["color"] == "#112233"
    visto = []

    def ia(convo, *a, **k):
        visto.append(convo[0]["content"])
        raise RuntimeError("no network in tests")

    monkeypatch.setattr(b, "_prefetch", lambda *a: None)
    monkeypatch.setattr(b, "_chat_stream", ia)
    with pytest.raises(RuntimeError):
        b.reply("t", [{"role": "user", "content": "cuéntame algo"}])
    assert "Cómo eres: pirata." in visto[0] and "Te gusta: el ron." in visto[0]


def test_por_la_ventana(monkeypatch):
    monkeypatch.setattr(api, "_guard", lambda *a, **k: None)
    app = FastAPI()
    app.include_router(api.router)
    c = TestClient(app)
    assert c.put("/api/cacharro/ajustes", json={"caracter": {"como": " alegre. ", "no_gusta": "madrugar"}}).status_code == 200
    assert c.get("/api/cacharro/ajustes").json()["caracter"] == {"como": "alegre", "gusta": "", "no_gusta": "madrugar"}
    assert c.put("/api/cacharro/ajustes", json={"caracter": {"como": "x" * 500}}).status_code == 400
    c.put("/api/cacharro/ajustes", json={"fx": 0.5})  # another setting leaves it alone
    assert car.leer()["como"] == "alegre"


def test_gemini_solo_lee_un_system():
    s, u = (lambda t: {"role": "system", "content": t}), {"role": "user", "content": "hola"}
    assert b._un_system([s("uno"), u, s("dos")]) == [s("uno\n\ndos"), u]
    assert b._un_system([s("uno"), u]) == [s("uno"), u]
