"""Cacharro: opens and closes the installed apps by name, Microsoft Store ones too."""

import time
import webbrowser

import pytest

from ultron.server import cacharro_apps as ap
from ultron.server import desktop_control
from ultron.server import pc_control as pc
from ultron.server import ultron_brain as b
from ultron.server import ultron_safety as us

LISTA = {
    "WhatsApp": "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App", "Steam": "D:\\steam\\steam.exe", "EA": "ElectronicArts.EADesktop",
    "Counter-Strike 2": "steam://rungameid/730", "Cámara": "Microsoft.WindowsCamera_8wekyb3d8bbwe!App",
    "UltiMaker Cura 5.2.2": "c52", "UltiMaker Cura 5.8.0": "c58", "Uninstall Kindle": "u.exe", "Calculadora (1)": "Chrome._crx_a.UserData.P1",
    "Discord": "com.squirrel.Discord.Discord", "Notepad++": "n.exe", "Node.js website": "https://nodejs.org/",
}  # fmt: skip


class _Proc:
    def __init__(self, nombre, ruta):
        self.info, self._ruta = {"name": nombre, "username": "yo"}, ruta

    def exe(self):
        return self._ruta


@pytest.fixture(autouse=True)
def abiertas(tmp_path, monkeypatch):
    monkeypatch.setattr(us, "DB_PATH", tmp_path / "x.db")
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    monkeypatch.setattr(ap, "_de_windows", lambda: [ap.App(n, "shell:AppsFolder\\" + i, i) for n, i in LISTA.items()])
    monkeypatch.setattr(ap, "_del_escritorio", list)
    monkeypatch.setattr(ap, "_cache", (-1e9, []))
    monkeypatch.setattr(desktop_control, "app_window", lambda n: None)
    b._DRAFTS.clear()
    out = []
    monkeypatch.setattr(ap.os, "startfile", out.append, raising=False)
    return out


@pytest.mark.parametrize(
    ("dicho", "app"),
    [
        ("abre WhatsApp", "WhatsApp"), ("Cacharro, abre el guasap.", "WhatsApp"), ("ábreme la aplicación de WhatsApp de Windows", "WhatsApp"),
        ("abre counter strike 2", "Counter-Strike 2"), ("abre la cámara", "Cámara"), ("abre EA", "EA"), ("abre cura", "UltiMaker Cura 5.8.0"),
        ("abre Notepad++", "Notepad++"),
    ],
)  # fmt: skip
def test_abre_sin_la_ia(abiertas, dicho, app):
    assert b._instant("t", dicho) == f"Abierto: {app}."
    assert abiertas == ["shell:AppsFolder\\" + LISTA[app]]


def test_lo_que_no_es_una_app_va_a_la_ia(abiertas):
    for t in ("abre la puerta", "inicia sesión en Google", "abre WhatsApp y escribe hola", "cierra la pestaña", "cierra WhatsApp", "abre kindle"):
        assert b._instant("t", t) is None, t
    assert not abiertas
    assert "No encuentro" in pc.run("open_app", {"name": "photoshop"}, "abre photoshop")


def test_webs_conocidas_y_varias_a_la_vez(abiertas, monkeypatch):
    webs = []
    monkeypatch.setattr(webbrowser, "open", webs.append)
    assert b._instant("t", "abre Netflix") == "Abierto: Netflix." and webs == ["https://www.netflix.com"]
    assert b._instant("t", "me abres WhatsApp, la cámara y YouTube") == "Abierto: WhatsApp, Cámara y YouTube."
    assert len(abiertas) == 2 and webs[1:] == ["https://www.youtube.com"]
    assert b._instant("t", "abre Netflix y pon una serie") is None and len(webs) == 2


def test_oido_un_poco_mal(abiertas):
    assert pc.run("open_app", {"name": "Discor"}, "abre discor") == "Abierto: Discord."


def test_ya_abierta_la_trae_delante(abiertas, monkeypatch):
    delante = []
    monkeypatch.setattr(desktop_control, "app_window", lambda n: 7 if n == "whatsapp" else None)
    monkeypatch.setattr(desktop_control, "focus", delante.append)
    assert b._instant("t", "abre el wasap") == "Abierto: WhatsApp." and delante == [7] and not abiertas


def test_cierra_una_de_la_tienda_y_pregunta_antes(monkeypatch):
    ruta = r"C:\Program Files\WindowsApps\5319275A.WhatsAppDesktop_2.2.0_x64__cv1g1gvanyjgm\Principal.exe"
    otra = _Proc("steamwebhelper.exe", r"D:\steam\steamwebhelper.exe")
    monkeypatch.setattr(pc.psutil, "process_iter", lambda a: [_Proc("Principal.exe", ruta), otra])
    assert "Voy a cerrar WhatsApp" in b._instant("t", "cierra WhatsApp")
    assert [p.exe() for p in pc._match_processes("guasap")] == [ruta]
    assert pc._match_processes("ea") == []  # «ea» is inside «steam»


def test_se_renueva_sin_hacer_esperar(monkeypatch):
    ap.todas()
    monkeypatch.setattr(ap, "_de_windows", lambda: [ap.App("Nueva", "x", "x")])
    monkeypatch.setattr(ap, "_cache", (time.monotonic() - 999, ap._cache[1]))
    assert ap.busca("whatsapp")
    for _ in range(50):
        if ap.busca("nueva"):
            break
        time.sleep(0.02)
    assert ap.busca("nueva")
