"""A picture for each moment: which one shows, and how they are kept."""

import base64
import io

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from ultron import cacharro_imagen as I


@pytest.mark.parametrize(
    ("state", "pregunta", "gesto", "hay", "sale"),
    [
        ("speaking", False, "", "habla pregunta", "habla"),
        ("speaking", True, "", "habla pregunta", "pregunta"),
        ("speaking", True, "", "habla", "habla"),
        ("speaking", False, "", "escucha", ""),
        ("follow", False, "", "pregunta escucha", "pregunta"),
        ("hearing", False, "", "pregunta escucha", "escucha"),
        ("thinking", False, "", "piensa", "piensa"),
        ("idle", False, "", "habla piensa", ""),
        ("speaking", False, "risa", "habla risa", "risa"),
        ("speaking", False, "risa", "habla", "habla"),
    ],
)
def test_momento(state, pregunta, gesto, hay, sale):
    assert I.momento(state, pregunta, gesto, dict.fromkeys(hay.split())) == sale


def _png(color):
    b = io.BytesIO()
    Image.new("RGB", (60, 80), color).save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


@pytest.fixture
def web(tmp_path, monkeypatch):
    from ultron import cacharro_recorte
    from ultron.server import cacharro_api as A

    monkeypatch.setattr(I, "ruta", lambda: tmp_path / "cacharro-imagen.png")
    monkeypatch.setattr(A, "_home", lambda: tmp_path)
    monkeypatch.setattr(A, "_guard", lambda *a, **k: None)
    monkeypatch.setattr(cacharro_recorte, "buscar_cara", lambda img: ([], []))
    app = FastAPI()
    app.include_router(A.router)
    return TestClient(app)


def test_guardar(web):
    pose = lambda **k: web.post("/api/cacharro/imagen/pose", json=k)  # noqa: E731
    assert pose(momento="habla", datos=_png("red")).status_code == 400  # no character yet
    a = web.post("/api/cacharro/imagen", json={"datos": _png("blue")}).json()
    assert a["poses"] == {}
    d = pose(momento="habla", datos=_png("red")).json()
    rojo = d["poses"]["habla"]["id"]
    assert d["id"] == a["id"] and d["imagen"] == a["imagen"] and rojo in d["historial"]  # the normal one stays
    assert set(pose(momento="triste", id=rojo).json()["poses"]) == {"habla", "triste"}
    assert web.get(f"/api/cacharro/imagenes/{rojo}/entera").status_code == 200
    assert set(web.get("/api/cacharro/estado").json()["poses"]) == {"habla", "triste"}
    assert pose(momento="nada", id=rojo).status_code == pose(momento="habla", id="../x").status_code == 400
    assert web.get("/api/cacharro/imagenes/999/entera").status_code == 404
    assert set(pose(momento="triste").json()["poses"]) == {"habla"}
    # each character keeps its own
    assert web.post("/api/cacharro/imagen", json={"datos": _png("green")}).json()["poses"] == {}
    assert set(web.post("/api/cacharro/imagenes/usar", json={"id": a["id"]}).json()["poses"]) == {"habla"}
    assert web.post("/api/cacharro/imagenes/borrar", json={"id": rojo}).json()["poses"] == {}
    assert web.post("/api/cacharro/imagen/quitar", json={}).json()["poses"] == {}
