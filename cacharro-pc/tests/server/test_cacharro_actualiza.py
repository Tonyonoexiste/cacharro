"""Cacharro: turning it off stays off, and the update from GitHub."""

import hashlib
import json

import httpx
import pytest

from ultron import cacharro_guardian
from ultron.server import cacharro_actualiza as act


@pytest.fixture(autouse=True)
def limpio():
    antes = dict(act.ESTADO)
    yield
    act.ESTADO.update(antes)


def _guardian(monkeypatch, tmp_path, salidas):
    """Run the watchdog over pretend children: each is (exit code, turned off on purpose?)."""
    monkeypatch.setattr("ultron.core.paths.get_config_dir", lambda: tmp_path)
    monkeypatch.setattr(cacharro_guardian.time, "sleep", lambda s: None)
    veces = []

    def call(_orden):
        rc, apagado = salidas[len(veces)]
        veces.append(rc)
        if apagado:
            (tmp_path / cacharro_guardian.APAGADO).touch()
        return rc

    monkeypatch.setattr(cacharro_guardian.subprocess, "call", call)
    cacharro_guardian.vigila()
    return veces


def test_apagado_no_vuelve_aunque_falle_al_cerrarse(monkeypatch, tmp_path):
    assert _guardian(monkeypatch, tmp_path, [(0xC0000374, True), (0, False)]) == [0xC0000374]


def test_un_fallo_de_verdad_si_lo_vuelve_a_encender(monkeypatch, tmp_path):
    (tmp_path / cacharro_guardian.APAGADO).touch()  # left over from the last time
    assert _guardian(monkeypatch, tmp_path, [(0xC0000374, False), (3, False), (0, False)]) == [0xC0000374, 3, 0]


def _github(monkeypatch, paginas):
    def responde(req):
        cuerpo = paginas.get(req.url.path.rsplit("/", 1)[1])
        return httpx.Response(200, content=cuerpo) if cuerpo is not None else httpx.Response(404)

    cli = httpx.Client(transport=httpx.MockTransport(responde))
    monkeypatch.setattr(act.httpx, "get", cli.get)
    monkeypatch.setattr(act.httpx, "stream", cli.stream)


@pytest.mark.parametrize(("suya", "hay"), [("1.10", True), ("1.9", False), ("1.8", False), ("1.9.1", True), ("2", True)])
def test_version_nueva(monkeypatch, suya, hay):
    monkeypatch.setattr(act, "version", lambda: "1.9")
    _github(monkeypatch, {"cacharro_version.json": json.dumps({"version": suya, "novedades": "x"}).encode()})
    assert act.mira() is hay
    assert act.ESTADO["nueva"] == (suya if hay else "")


def test_el_archivo_de_version_vale():
    assert act._num(act.version()) >= (1, 2)


def test_solo_se_instala_lo_publicado(monkeypatch, tmp_path):
    exe = b"MZ" + b"x" * 200_000
    suma = hashlib.sha256(exe).hexdigest().upper().encode() + b"  Instalar-Cacharro.exe\r\n"
    _github(monkeypatch, {"Instalar-Cacharro.exe": exe, "Instalar-Cacharro.exe.sha256": suma})
    assert act.descarga(tmp_path).read_bytes() == exe
    _github(monkeypatch, {"Instalar-Cacharro.exe": exe + b"!", "Instalar-Cacharro.exe.sha256": suma})
    with pytest.raises(ValueError, match="no ha llegado bien"):
        act.descarga(tmp_path)
    assert not (tmp_path / "Instalar-Cacharro.exe").exists()


def test_con_cambios_propios_no_toca_la_carpeta(monkeypatch):
    ordenes = []
    monkeypatch.setattr(act, "es_git", lambda: True)
    monkeypatch.setattr(act, "_git", lambda *a: ordenes.append(a[0]) or " M algo.py")
    act._trabaja()
    assert act.ESTADO["fase"] == "error" and "cambios" in act.ESTADO["error"]
    assert ordenes == ["status"]


def test_sin_version_nueva_no_hace_nada():
    act.ESTADO.update(nueva="", fase="")
    with pytest.raises(ValueError, match="última"):
        act.empieza()
