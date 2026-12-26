"""Cacharro: add a mail account with its address and password."""

import imaplib
import smtplib

import pytest

from ultron.server import correo


@pytest.fixture
def red(tmp_path, monkeypatch):
    """A made-up internet: only these servers exist, with these passwords."""
    monkeypatch.setattr(correo, "_file", lambda: tmp_path / "cuentas-correo.json")
    monkeypatch.delenv("GMAIL_ADDRESS", raising=False)
    r = {"imap": {}, "smtp": {}, "claves": [], "enviado": []}

    class Imap:
        def __init__(self, host, port, ssl_context=None, timeout=None):
            assert ssl_context.check_hostname and ssl_context.verify_mode  # the certificate is checked
            if host not in r["imap"]:
                raise OSError("no such host")
            self.host = host

        def login(self, quien, clave):
            r["claves"].append((self.host, clave))
            if r["imap"][self.host] != clave:
                raise imaplib.IMAP4.error("bad password")

        def logout(self):
            pass

    class Smtp:
        def __init__(self, host, port, timeout=None, context=None):
            if r["smtp"].get(host) != port:
                raise OSError("closed")
            self.host, self.tls = host, port == 465

        def starttls(self, context):
            self.tls = context.check_hostname

        def login(self, quien, clave):
            assert self.tls
            if clave != r["imap"].get(self.host.replace("smtp", "imap"), clave):
                raise smtplib.SMTPAuthenticationError(535, b"no")

        def send_message(self, msg):
            r["enviado"].append((self.host, msg["From"], msg["To"]))

        def quit(self):
            pass

        close = quit

    monkeypatch.setattr(imaplib, "IMAP4_SSL", Imap)
    monkeypatch.setattr(smtplib, "SMTP_SSL", Smtp)
    monkeypatch.setattr(smtplib, "SMTP", Smtp)
    return r


def test_gmail(red):
    red["imap"]["imap.gmail.com"], red["smtp"]["smtp.gmail.com"] = "abcdefghijklmnop", 465
    with pytest.raises(ValueError, match="16 letras"):
        correo.anadir("ana@gmail.com", "micontraseña")
    assert not correo.listar()
    correo.anadir(" ana@gmail.com ", "abcd efgh ijkl mnop")
    assert correo.listar() == [{"correo": "ana@gmail.com", "tipo": "gmail"}]  # never the password
    assert correo.enviar("b@x.es", "Hola", "Qué tal") == "ana@gmail.com"
    assert red["enviado"] == [("smtp.gmail.com", "ana@gmail.com", "b@x.es")]


def test_otro_correo_encuentra_su_servidor(red):
    red["imap"]["imap.miempresa.es"], red["smtp"]["smtp.miempresa.es"] = "con espacio", 587
    correo.anadir("ana@miempresa.es", "con espacio")
    c = correo._load()[0]
    assert c["imap"] == ["imap.miempresa.es", 993] and c["smtp"] == ["smtp.miempresa.es", 587]
    correo.enviar("b@x.es", "Hola", "x")
    assert red["enviado"][0][0] == "smtp.miempresa.es"


def test_yahoo_e_icloud(red):
    red["imap"] = {"imap.mail.yahoo.com": "a", "imap.mail.me.com": "b"}
    correo.anadir("ana@yahoo.es", "a")
    correo.anadir("ana@icloud.com", "b")
    assert len(correo.listar()) == 2
    with pytest.raises(ValueError, match="contraseña de aplicación"):
        correo.anadir("leo@yahoo.com", "mal")


def test_la_clave_mala_no_va_a_otro_servidor(red):
    red["imap"] = {"imap.miempresa.es": "buena", "mail.miempresa.es": "buena", "imap.gmail.com": "x"}
    with pytest.raises(ValueError, match="no son correctos"):
        correo.anadir("ana@miempresa.es", "mala")
    assert red["claves"] == [("imap.miempresa.es", "mala")]


def test_lo_que_no_se_puede(red):
    for dir_, dice in (("ana@hotmail.com", "Iniciar sesión con Microsoft"), ("ana@proton.me", "cifrado"), ("ana", "bien escrito"), ("ana@noexiste.es", "No consigo conectar")):
        with pytest.raises(ValueError, match=dice):
            correo.anadir(dir_, "x")
    assert ("noexiste" not in str(red["claves"])) and not correo.listar()
