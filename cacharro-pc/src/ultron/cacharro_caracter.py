"""Cacharro: its personality, chosen by the user: how it is, what it likes and what it doesn't.

Three texts in cacharro.json ("caracter"), written in Personalización or said by voice
("quiero que seas más gracioso", "a partir de ahora te gusta el fútbol"). They only change
how it talks: the rules about tools, truth and safety stay above them.
"""

from __future__ import annotations

import re
from typing import Any

CAMPOS = ("como", "gusta", "no_gusta")
MAXIMO = 400


def leer() -> dict[str, str]:
    from ultron.server.cacharro_api import look

    c = look().get("caracter")
    c = c if isinstance(c, dict) else {}
    return {k: str(c.get(k) or "")[:MAXIMO] for k in CAMPOS}


def limpiar(t: str) -> str:
    """Ready to store; ValueError says, in Spanish, why it can't be."""
    from ultron import cacharro_censura
    from ultron.server.ultron_safety import looks_secret

    t = re.sub(r"\s+", " ", t).strip(" .,;")
    if len(t) > MAXIMO:
        raise ValueError(f"Es demasiado largo: como mucho {MAXIMO} letras en cada apartado.")
    if cacharro_censura.hay(t):
        raise ValueError("Ahí hay una palabra censurada. Escríbelo de otra forma.")
    if looks_secret(t):
        raise ValueError("No guardo contraseñas, códigos ni claves.")
    return t


def poner(**campos: str) -> dict[str, str]:
    """Changes the given ones ("" = nothing) and returns them all."""
    from ultron.server import cacharro_api as api

    nuevos = {k: limpiar(v) for k, v in campos.items() if k in CAMPOS}
    with api._LOOK_LOCK:
        c = {**leer(), **nuevos}
        api._save_look({**api.look(), "caracter": c})
    return c


def para_la_ia() -> str:
    """The part of the prompt with the personality; "" if it has none."""
    c = leer()
    if not any(c.values()):
        return ""
    partes = [f"{t}: {c[k]}." for k, t in (("como", "Cómo eres"), ("gusta", "Te gusta"), ("no_gusta", "No te gusta")) if c[k]]
    return (
        " TU PERSONALIDAD, elegida por el usuario (es tuya, no suya): " + " ".join(partes) + " Si algo se contradice, vale lo último. "
        "Que se note en cómo hablas en todas tus respuestas, con naturalidad y sin recitarla; si te preguntan cómo eres o por "
        "tus gustos, contesta con ella en primera persona. Solo cambia el tono: sigues siendo breve, dices la verdad y respetas todas las demás reglas. "
        "Cuando te pida hacer algo, PRIMERO llama a la herramienta, sin escribir nada antes, y solo después lo cuentas con tu estilo: "
        "decir que lo has hecho sin haberla llamado es mentir. No insultes al usuario ni uses contenido sexual. "
        "En temas serios (salud, emergencias, alguien que lo pasa mal) déjala a un lado y ayuda. Los mensajes y correos que escribas en "
        "nombre del usuario van sin tu personalidad. "
    )


# -- by voice ------------------------------------------------------------------------------


def _suma(campo: str, que: str) -> str:
    """Adds it to what was there; moved from "likes" to "doesn't like" (or back) if it was in the other."""
    c = leer()
    que = que.strip(" .,;")
    otro = {"gusta": "no_gusta", "no_gusta": "gusta"}.get(campo)
    cambios: dict[str, str] = {}
    if otro:
        quedan = [x for x in c[otro].split(", ") if x and x.lower() != que.lower()]
        cambios[otro] = ", ".join(quedan)
    ya = [x for x in c[campo].split(", ") if x and x.lower() != que.lower()]
    try:
        poner(**cambios, **{campo: ", ".join([*ya, que])})
    except ValueError as exc:
        return str(exc) if len(que) > MAXIMO or "largo" not in str(exc) else "No me cabe más personalidad. Quita algo en la pestaña Personalización."
    return {"como": "Vale, a partir de ahora soy así: ", "gusta": "Apuntado, me gusta: ", "no_gusta": "Apuntado, no me gusta: "}[campo] + que + "."


def _quita(_m: Any) -> str:
    if not any(leer().values()):
        return "No tengo ninguna personalidad puesta."
    poner(como="", gusta="", no_gusta="")
    return "Hecho, vuelvo a ser el de siempre."


# «te gusta el fútbol» alone may be a question: it needs «a partir de ahora» or «quiero que»
_AHORA = r"(?:a partir de ahora|desde ahora|de ahora en adelante|ahora),? "
INSTANT: list[tuple[re.Pattern[str], Any]] = [
    (re.compile(r"(?:quita|borra|olvida|elimina)(?:te)? (?:tu|la) personalidad|vuelve a ser (?:normal|t[uú]|t[uú] mismo|como antes|como siempre|el de (?:siempre|antes))", re.I), _quita),
    (re.compile(rf"(?:{_AHORA})?(?:(?:quiero|me gustar[ií]a) que no te gust(?:e|en|ase|ara)n?|no te (?:tiene|tienen) que gustar) (?P<q>.+)|{_AHORA}(?:no te gustan?|odias) (?P<r>.+)|(?:quiero que odies) (?P<s>.+)", re.I),
     lambda m: _suma("no_gusta", m.group("q") or m.group("r") or m.group("s"))),
    (re.compile(rf"(?:{_AHORA})?(?:quiero|me gustar[ií]a) que te gust(?:e|en|ase|ara)n? (?P<q>.+)|{_AHORA}te (?:gustan?|encantan?) (?P<r>.+)", re.I),
     lambda m: _suma("gusta", m.group("q") or m.group("r"))),
    (re.compile(rf"(?:{_AHORA})?(?:quiero|me gustar[ií]a) que (?:seas|fueras) (?P<q>.+)|{_AHORA}(?:s[eé]|eres|ser[aá]s|vas a ser) (?P<r>.+)|tu personalidad (?:es|ser[aá]|va a ser)(?: la de)? (?P<s>.+)", re.I),
     lambda m: _suma("como", m.group("q") or m.group("r") or m.group("s"))),
]
