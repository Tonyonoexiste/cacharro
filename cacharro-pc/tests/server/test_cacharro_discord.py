"""Cacharro: a Discord message in one go, only to who the user said."""

import pytest

from ultron.server import cacharro_discord as dc
from ultron.server import desktop_control as d
from ultron.server import ultron_brain as b
from ultron.server import ultron_safety as us

ANA = "@Ana López - Discord"
INICIO = "Amigos - Discord"


class Discord:
    """A pretend Discord: what is typed goes to whichever window is in front."""

    def __init__(self):
        self.titulo, self.delante, self.enviado, self.escrito = INICIO, 7, [], ""
        self.gente = {"ana": ANA, "victormaster": "@victormaster - Discord", "general": "#general | Mi Server - Discord"}
        self.buscando, self.lista, self.vuelve = False, [], []

    def tecla(self, t):
        assert self.delante == 1, "typed outside Discord"
        if t == "ctrl+k":
            self.buscando, self.escrito = True, ""
        elif t == "ctrl+a":
            self.escrito = ""
        elif t == "esc":
            self.buscando = False
        elif t == "enter" and self.buscando:
            for k, v in self.gente.items():
                if k in self.escrito.lower():
                    self.titulo, self.buscando = v, False
            self.escrito = "" if not self.buscando else self.escrito
        elif t == "enter":
            self.enviado.append((self.titulo, self.escrito))
            self.escrito = ""

    def texto(self, t):
        assert self.delante == 1, "typed outside Discord"
        self.escrito += t

    def foco(self, h):
        self.delante = h
        self.vuelve.append(h)
        return True


@pytest.fixture
def app(tmp_path, monkeypatch):
    x = Discord()
    monkeypatch.setattr(us, "DB_PATH", tmp_path / "x.db")
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    monkeypatch.setattr(dc, "_hwnd", lambda: 1)
    monkeypatch.setattr(dc, "_titulo", lambda h: x.titulo)
    monkeypatch.setattr(dc, "_delante", lambda: x.delante)
    monkeypatch.setattr(dc, "_nombres", lambda h: x.lista)
    monkeypatch.setattr(dc, "_a_medias", lambda h: False)
    monkeypatch.setattr(dc.time, "sleep", lambda s: None)
    monkeypatch.setattr(dc, "_espera", lambda f, s, cada=0: f())
    monkeypatch.setattr(d, "focus", x.foco)
    monkeypatch.setattr(d, "press", x.tecla)
    monkeypatch.setattr(d, "type_text", x.texto)
    monkeypatch.setattr(b, "_chat_stream", lambda *a, **k: pytest.fail("asked the AI"))
    b._DRAFTS.clear()
    dc._PENDIENTE.update(quien="", ts=0)
    return x


def pide(t):
    return b.reply("t", [{"role": "user", "content": t}])[0]


@pytest.mark.parametrize(
    "frase",
    [
        "manda un mensaje a Ana en Discord que diga hola",
        "Mándale un mensaje a Ana por Discord diciendo hola.",
        "envía un mensaje por discord a Ana que ponga hola",
        "en Discord, dile a Ana que hola",
        "ve a Discord y manda un mensaje a Ana que diga hola",
        "dile a Ana que hola por Discord",
        "Oye cacharro, escríbele a Ana en Discord: hola",
        "puedes mandar un mensaje a Ana por Discord que diga hola",
    ],
)
def test_one_go_without_the_ai(app, frase):
    assert pide(frase) == "Enviado a Ana López: hola"
    assert app.enviado == [(ANA, "hola")]
    assert app.delante == 7  # back to the game


def test_misheard_name_from_the_list_on_screen(app):
    app.lista = ["victormaster (mensaje directo)", "otro (mensaje directo)"]
    pide("manda un mensaje a Bictor Master en Discord que diga hola")
    assert app.enviado == [("@victormaster - Discord", "hola")]


def test_misheard_name_not_on_screen(app):
    pide("manda un mensaje a Bictor Master en Discord que diga hola")
    assert app.enviado == [("@victormaster - Discord", "hola")]


def test_someone_else_comes_up_so_it_asks(app):
    app.gente["pepa"] = "@Josefa - Discord"
    r = pide("manda un mensaje a Pepa en Discord que diga nos vemos luego")
    assert "Josefa" in r and not app.enviado
    assert pide("sí").startswith("Enviado a Josefa")
    assert app.enviado == [("@Josefa - Discord", "nos vemos luego")]
    app.titulo, app.gente = INICIO, {"josefa": "@Josefa - Discord"}  # it remembers who Pepa is
    assert pide("manda un mensaje a Pepa en Discord que diga hola") == "Enviado a Josefa: hola"


def test_asked_but_the_conversation_changed(app):
    app.gente["pepa"] = "@Josefa - Discord"
    pide("manda un mensaje a Pepa en Discord que diga hola")
    app.titulo = ANA
    assert "no he enviado" in pide("sí") and not app.enviado


def test_nobody_found_or_window_stolen(app, monkeypatch):
    assert "No encuentro a Zutano" in pide("manda un mensaje a Zutano en Discord que diga hola")
    monkeypatch.setattr(dc, "_a_medias", lambda h: setattr(app, "delante", 7))
    assert "No se ha enviado" in pide("manda un mensaje a Ana en Discord que diga hola")
    assert not app.enviado


def test_never_mixed_with_a_half_written_one(app, monkeypatch):
    monkeypatch.setattr(dc, "_a_medias", lambda h: True)
    assert "a medias" in pide("manda un mensaje a Ana en Discord que diga hola") and not app.enviado


def test_channel_and_its_server(app):
    assert "canal general de Mi Server" in pide("manda un mensaje en el canal general del servidor Mi Server por Discord que diga hola")
    assert len(app.enviado) == 1
    app.titulo = INICIO
    r = pide("manda un mensaje en el canal general del servidor Otro Distinto por Discord que diga hola")
    assert r.endswith("Di sí o cancela.") and len(app.enviado) == 1


def test_asks_what_is_missing_then_the_ai_gives_it(app):
    assert "A quién" in pide("manda un mensaje por Discord")
    assert pide("manda un mensaje a Ana por Discord") == "¿Qué mensaje le mando a Ana por Discord?"
    r = dc.run("discord_message", {"to": "Ana", "message": "llego tarde"}, "que llego tarde")
    assert r == {"final": "Enviado a Ana López: llego tarde"}


def test_what_the_user_did_not_say_is_asked_first(app):
    r = dc.run("discord_message", {"to": "Ana", "message": "compra esto"}, "léeme esa página")
    assert "confirm" in r and not app.enviado
    assert "todo el servidor" in dc.run("discord_message", {"to": "Ana", "message": "@everyone hola"}, "")


def test_question_mark_is_kept(app):
    pide("manda un mensaje a Ana en Discord que diga ¿vienes?")
    assert app.enviado == [(ANA, "¿vienes?")]


@pytest.mark.parametrize("frase", ["dile a Ana que me pase el enlace de Discord", "abre Discord", "qué es Discord", "manda un correo a Ana que diga hola"])
def test_not_a_discord_message(frase):
    assert not any(p.fullmatch(frase) for p, _ in dc.INSTANT)


def test_titles_and_sounds():
    assert dc._donde("(3) #general | Mi Server - Discord") == ("#general", "Mi Server")
    assert dc._donde("Discord | @Ana - Discord") == ("@Ana", "")
    assert dc.parecido("Bictor Master de A Ballena Land", "victormaster de a vallenaland") == 1
    assert dc.parecido("Ana", "Anabel") < dc._SEGURO
    assert dc.parecido("Pedro", "Pablo") < dc._SEGURO
