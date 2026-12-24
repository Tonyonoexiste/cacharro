"""Cacharro: the Legrand lights, against a pretend house."""

import threading
import time
from datetime import datetime, timedelta

import httpx
import pytest

from tests.server.casa_legrand import Casa
from ultron.server import assistant_tools as at
from ultron.server import cacharro_luces as L
from ultron.server import inicio_sesion as ini
from ultron.server import ultron_brain as b
from ultron.server import ultron_safety as us


@pytest.fixture
def casa(tmp_path, monkeypatch):
    c = Casa()
    monkeypatch.setattr(us, "DB_PATH", tmp_path / "x.db")
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    monkeypatch.setenv("LEGRAND_CLIENT_ID", "cliente12345")
    monkeypatch.setenv("LEGRAND_CLIENT_SECRET", "secreto12345")
    monkeypatch.setattr(L, "API", c.url)
    L._CASA.update(at=0.0, luces=[], sitio=None)
    b._DRAFTS.clear()
    b._FINAL.clear()
    at._SAID.clear()
    L._save({"refresh": "r0", "access": "", "hasta": 0})
    L.luces()
    yield c
    c.srv.shutdown()
    c.srv.server_close()


def di(t):
    return b._instant("t", t)


def test_encender_y_apagar(casa):
    assert casa.on() == ["l2"]
    assert di("enciende la luz de la cocina") == "Enciendo la luz de Cocina."
    assert di("Apaga las luces del salón.") == "Apago las luces de Salón."
    assert casa.on() == ["l3"]
    assert di("Cacharro, enciende la lámpara de la mesa, por favor") == "Enciendo Lámpara mesa."
    assert di("enciende el pasillo") == "Enciendo Pasillo."
    assert di("enciende el pasillo y la cocina") == "Enciendo Pasillo y la luz de Cocina."
    assert casa.on() == ["l1", "l3", "l5"]
    assert di("¿Qué luces hay encendidas?") == "Están encendidas: Lámpara mesa, Techo y Pasillo."
    assert di("apaga todas las luces") == "Apago todas las luces."
    assert casa.on() == [] and casa.mods["p1"][3]["on"] and casa.mods["p2"][3]["on"]  # never the fridge
    assert di("enciende las luces") and len(casa.on()) == 5


def test_regular(casa):
    assert di("pon la luz de la mesita al 30%") == "Pongo Mesita al 30 por ciento."
    assert casa.mods["l4"][3] == {"on": True, "brightness": 30}
    assert di("sube la luz de la mesita") == "Pongo Mesita al 55 por ciento."
    assert di("pon la mesita al máximo") == "Pongo Mesita al 100 por ciento."
    assert "no se puede regular" in di("pon la luz de la cocina al 30")
    assert di("pon la luz de la mesita al 0") == "Apago Mesita."


def test_dudas(casa):
    antes = casa.on()
    assert "¿Cuál?" in di("enciende la luz") and "¿Cuál?" in di("enciende la luz del techo")
    assert "No encuentro esa luz" in di("apaga la luz del garaje")
    assert di("enciende la luz del sarón") == "Enciendo las luces de Salón."  # misheard
    di("apaga la lámpara mesa")
    assert casa.on() == antes
    casa.caidas.add("l3")
    assert di("enciende la luz de la cocina") == "Techo no responde."


@pytest.mark.parametrize("t", ["apaga la tele", "enciende el ventilador", "pon la calefacción al 21", "apaga la luz del salón en 10 minutos",
                               "enciende las luces a las 8", "apaga la luz de la pantalla", "apaga las luces del salón, que me voy al cine", "apaga todas las luces menos la cocina"])
def test_no_es_cosa_suya(casa, t):
    assert not any(p.fullmatch(t) and a(p.fullmatch(t)) for p, a in L.INSTANT)


def test_menos(casa):
    di("enciende todas las luces")
    r = L.run("set_lights", {"where": "todas", "on": False}, "apaga todas las luces menos la cocina")  # as Gemini did
    assert r["final"] == "Apago todas las luces menos la luz de Cocina." and casa.on() == ["l3"]
    L.run("set_lights", {"where": "todas", "on": True, "except": "el salón y la cocina"}, "enciende todas menos el salón y la cocina")
    assert casa.on() == ["l3", "l4", "l5"]
    assert "No encuentro" in L.run("set_lights", {"where": "todas", "on": False}, "apaga las luces menos el garaje")["final"]
    assert casa.on() == ["l3", "l4", "l5"]


def test_solo_si_lo_pide_el_usuario(casa):
    assert L.run("set_lights", {"where": "todas", "on": False}, "resúmeme este correo") == "Only touch the lights when the user asks."
    assert casa.on() == ["l2"]


def test_tokens(casa):
    casa.token = "otro"  # it died early: a new one by itself, once
    assert di("enciende la luz de la cocina") and L._load()["refresh"] == casa.refresh
    d = L._load()
    L._save({**d, "hasta": 0})
    hs = [threading.Thread(target=L.estado) for _ in range(6)]  # all at once: one refresh, nobody left out
    n = casa.n
    [h.start() for h in hs]
    [h.join() for h in hs]
    assert casa.n == n + 1
    casa.refresh = casa.token = "revocado"
    assert "vuelvas a dar permiso" in di("apaga la cocina")
    L.desconectar()
    assert "Aún no has conectado" in di("enciende la luz de la cocina")
    assert di("enciende el pasillo") is None


def test_horarios(casa):
    ahora = datetime.now().replace(second=0, microsecond=0)
    if ahora.hour == 23 or (ahora.hour == 0 and ahora.minute < 5):
        pytest.skip("too near midnight")
    en1 = ahora + timedelta(minutes=2)
    r = L.run("schedule_lights", {"where": "la cocina", "on": True, "time": f"{en1:%H:%M}", "once": True}, "enciende la luz de la cocina en 2 minutos")
    assert r["final"].startswith("Vale: enciendo la luz de Cocina a la") and r["final"].endswith("hoy.")
    todos = L.nuevo_horario("salón", False, f"{en1:%H:%M}")
    L._repasa(ahora)
    assert casa.on() == ["l2"]
    L._repasa(en1 + timedelta(seconds=10))
    assert casa.on() == ["l3"]
    assert [h["id"] for h in L.horarios()] == [todos["id"]]  # the single one is gone
    di("enciende el salón")
    L._repasa(en1 + timedelta(minutes=1))
    assert "l2" in casa.on()  # only once a day
    L._repasa(en1 + timedelta(days=1, hours=3))
    assert "l2" in casa.on()  # the PC was off then: not three hours late
    L._repasa(en1 + timedelta(days=2))
    assert "l2" not in casa.on()
    assert L.borra_horario(todos["id"]) and not L.horarios()


def test_textos_y_sol(casa):
    assert L.cuenta(L.nuevo_horario("todas", False, "1:05", [0, 1, 2, 3, 4])) == "apago todas las luces a la 1:05, de lunes a viernes"
    assert L.cuenta(L.nuevo_horario("mesita", True, "Anochecer", [5, 0], 20)) == "pongo Mesita al 20 % al anochecer, los lunes y sábados"
    for mal in ("25:00", "luego", ""):
        with pytest.raises(L.ErrorLuces):
            L.nuevo_horario("salón", True, mal)
    # Barcelona: 24 December 2026 (UTC+1) and 21 June 2026 (UTC+2)
    if time.timezone == -3600:
        for d, sale, bien in ((datetime(2026, 12, 24), False, "17:27"), (datetime(2026, 12, 24), True, "08:15"), (datetime(2026, 6, 21), False, "21:28")):
            hora = L._sol(d.date(), 41.38, 2.17, sale)
            ref = datetime.combine(d.date(), datetime.strptime(bien, "%H:%M").time())
            assert abs((hora - ref).total_seconds()) < 240, (hora, bien)


def test_conectar(casa, monkeypatch):
    L.desconectar()
    monkeypatch.setattr(ini, "abrir", lambda url: None)
    ini.legrand()
    e = ini.legrand()  # pressed twice: the first one gives way
    r = httpx.get(e["url"], follow_redirects=True)
    assert "ya ve 5 luces" in r.text and ini.estado()["estado"] == "hecho"
    assert casa.pedidos[0]["scope"] == "read_magellan write_magellan" and casa.pedidos[0]["redirect_uri"] == "http://localhost:8767/"
    assert L.conectado() and di("apaga el salón") == "Apago las luces de Salón."
