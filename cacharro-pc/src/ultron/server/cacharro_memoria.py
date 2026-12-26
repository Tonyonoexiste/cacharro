"""Cacharro's memory: what the user asks it to remember, kept when it's closed.

It lives in ultron.db (table `memory`, only on this PC) and goes with every question to the AI.
«Acuérdate de que me llamo Toni» is saved here directly, without waiting for the AI to decide it.
"""

from __future__ import annotations

import re
import time
import unicodedata
from typing import Any

from ultron.server.ultron_safety import _lock, db, looks_secret

MAXIMO = 500
_NO_SECRETOS = "No guardo contraseñas, códigos ni claves. Usa un gestor de contraseñas."
_SECRETO = re.compile(r"\b(contrase[ñn]as?|pin|cvv|clave (del?|es|para)|claves)\b", re.I)
PIDE = re.compile(
    r"\b(remember|don'?t forget|note (that|down)|keep in mind|save (this|that)|recuerda(lo)?|acu[eé]rda(te|telo)|acordarte|"
    r"no (te )?olvides|no se te olvide|memor[ií]za(lo)?|apunta|anota|gu[aá]rda(lo|te)?|ten en cuenta)\b",
    re.I,
)
# A new one replaces the old one: you have one name, one age, one home.
_UNICOS = [
    ("nombre", re.compile(r"(yo )?(me llamo|mi nombre es|se llama|el usuario se llama)\b")),
    ("edad", re.compile(r"(yo )?(tengo|tiene) \d+ anos\b")),
    ("casa", re.compile(r"(yo )?(vivo|vive) en\b")),
]
_MIO = re.compile(r"((?:mi|mis) .{2,50}?) (?:es|son|esta|estan|se llama|se llaman)\b")


def _plano(t: str) -> str:
    t = unicodedata.normalize("NFD", t.lower().replace("ñ", "\0"))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn").replace("\0", "n")
    return " ".join(re.findall(r"[a-z0-9]+", t))


def _clave(dato: str) -> str:
    """What the fact is about; two facts with the same key can't both be true."""
    p = _plano(dato)
    for clave, pat in _UNICOS:
        if pat.match(p):
            return clave
    m = _MIO.match(p)
    return m.group(1) if m else p


def todo() -> list[dict[str, Any]]:
    """Oldest first."""
    with _lock, db() as con:
        return [{"id": i, "texto": t} for i, t in con.execute("SELECT id, fact FROM memory ORDER BY id")]


def _limpio(dato: str) -> str:
    dato = re.sub(r"\s+", " ", dato).strip(" .,;:¡!")[:300]
    if not dato:
        raise ValueError("¿Qué quieres que recuerde?")
    if looks_secret(dato) or _SECRETO.search(dato):
        raise ValueError(_NO_SECRETOS)
    return dato[0].upper() + dato[1:]


def guarda(dato: str) -> str:
    """Saves it and returns it as saved. ValueError, with words for the user, if it can't."""
    dato = _limpio(dato)
    clave = _clave(dato)
    viejos = [x["id"] for x in todo() if _clave(x["texto"]) == clave]
    with _lock, db() as con:
        if not viejos and con.execute("SELECT COUNT(*) FROM memory").fetchone()[0] >= MAXIMO:
            raise ValueError("Tengo la memoria llena. Borra algo en la pestaña Memoria.")
        con.executemany("DELETE FROM memory WHERE id=?", [(i,) for i in viejos])
        con.execute("INSERT OR REPLACE INTO memory (fact, ts) VALUES (?,?)", (dato, time.time()))
    return dato


def cambia(ident: int, dato: str) -> str:
    """Corrects one in its place. Another that says the same thing (or your old name) goes."""
    dato = _limpio(dato)
    hay = todo()
    if ident not in {x["id"] for x in hay}:
        raise ValueError("Eso ya no está en la memoria.")
    sobran = [(x["id"],) for x in hay if x["id"] != ident and _clave(x["texto"]) == _clave(dato)]
    with _lock, db() as con:
        con.executemany("DELETE FROM memory WHERE id=?", sobran)
        con.execute("UPDATE memory SET fact=?, ts=? WHERE id=?", (dato, time.time(), ident))
    return dato


def quita(ident: int) -> None:
    with _lock, db() as con:
        con.execute("DELETE FROM memory WHERE id=?", (ident,))


def vacia() -> int:
    with _lock, db() as con:
        return con.execute("DELETE FROM memory").rowcount


_VACIAS = set("que de del la el lo los las un una mi mis me te se es son en a y yo tu su sobre como".split())


def olvida(que: str) -> str:
    """Forgets the fact that says that. If several do, it asks instead of guessing."""
    if re.fullmatch(r"(como me llamo|mi nombre)", _plano(que)):
        hay = [x for x in todo() if _clave(x["texto"]) == "nombre"]
    else:
        palabras = set(_plano(que).split()) - _VACIAS
        hay = [x for x in todo() if palabras and palabras <= set(_plano(x["texto"]).split())]
    if not hay:
        return "No tengo nada de eso en la memoria."
    if len(hay) > 1:
        return "Recuerdo varias cosas así: " + "; ".join(_tu(x["texto"]) for x in hay[:4]) + ". ¿Cuál olvido?"
    quita(hay[0]["id"])
    return f"Olvidado: {_tu(hay[0]['texto'])}."


_A_TI = {
    "me": "te", "mi": "tu", "mis": "tus", "yo": "tú", "mí": "ti", "conmigo": "contigo", "soy": "eres", "tengo": "tienes",
    "llamo": "llamas", "vivo": "vives", "trabajo": "trabajas", "estudio": "estudias", "odio": "odias", "prefiero": "prefieres",
    "quiero": "quieres", "nací": "naciste", "cumplo": "cumples", "juego": "juegas", "uso": "usas", "utilizo": "utilizas",
    "estoy": "estás", "voy": "vas", "puedo": "puedes", "como": "comes",
}  # fmt: skip


def _tu(dato: str) -> str:
    """Said back to the user: «Me llamo Toni» -> «te llamas Toni»."""
    ps = dato.split(" ")
    out = []
    for i, p in enumerate(ps):
        antes = ps[i - 1].lower() if i else ""
        # «mi trabajo», «el juego», «como siempre» are not verbs
        verbo = p.lower() in ("trabajo", "estudio", "juego", "uso", "odio", "como")
        ok = not verbo or antes in ("", "yo", "no", "que", "y", "siempre", "nunca")
        out.append(_A_TI.get(p.lower(), p) if ok else p)
    if ps[0].lower() in _A_TI or ps[0] in ("El", "La", "Los", "Las", "No", "A", "En", "Cuando", "Siempre", "Nunca"):
        out[0] = out[0].lower()
    return " ".join(out)


def cuenta() -> str:
    xs = [_tu(x["texto"]) for x in todo()]
    if not xs:
        return "Todavía no me has pedido que recuerde nada. Dime, por ejemplo: acuérdate de que me llamo Ana."
    mas = f". Y {len(xs) - 10} cosas más, que tienes en la pestaña Memoria" if len(xs) > 10 else ""
    return "Recuerdo esto: " + "; ".join(xs[-10:]) + mas + "."


def para_la_ia(tope: int = 8000) -> list[str]:
    """The facts for the prompt: the name first, then the newest that fit."""
    xs = [x["texto"] for x in reversed(todo())]
    xs.sort(key=lambda t: _clave(t) != "nombre")
    out, n = [], 0
    for t in xs:
        n += len(t)
        if n > tope:
            break
        out.append(t)
    return out


# -- by voice ------------------------------------------------------------------------------

_ACUERDATE = r"(?:acu[eé]rdate|recuerda|no (?:te )?olvides|que no se te olvide|no se te olvide|memoriza|ten en cuenta|(?:guarda|apunta|anota)(?:te)? en (?:tu|la) memoria)"
_YO = r"(?:me|mi|mis|yo|soy|vivo|tengo|no|nac[ií]|trabajo|estudio|cumplo|odio|prefiero|a m[ií])"
# «acuérdate de que tengo que llamar a mamá mañana» is a reminder with a time: the AI sets it.
_AVISO = re.compile(
    r"\b(ma[ñn]ana|pasado|hoy|esta (tarde|noche)|luego|m[aá]s tarde|dentro de|en \d+ (minutos?|horas?|d[ií]as?)|"
    r"en (media|una) hora|a las? (\d|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce)\w*|av[ií]s\w+)\b",
    re.I,
)
_TAREA = re.compile(r"(?:yo )?(?:tengo que|hay que|debo|tengo (?:una )?(?:cita|reuni[oó]n|examen|m[eé]dico|dentista))\b", re.I)


def _recuerda(m: re.Match[str]) -> str | None:
    q = m.group("q")
    if _AVISO.search(q) or _TAREA.match(q) or re.match(r"(?:qu[eé]|c[oó]mo|cu[aá]ndo|d[oó]nde)\b(?<!que)", q, re.I):
        return None
    try:
        return f"Vale, lo recordaré: {_tu(guarda(q))}."
    except ValueError as exc:
        return str(exc)


def _mi_nombre() -> str | None:
    hay = [x["texto"] for x in todo() if _clave(x["texto"]) == "nombre"]
    return _tu(hay[-1])[0].upper() + _tu(hay[-1])[1:] + "." if hay else "Todavía no me lo has dicho. Dime: acuérdate de que me llamo, y tu nombre."


INSTANT: list[tuple[re.Pattern[str], Any]] = [
    (re.compile(rf"{_ACUERDATE}(?: siempre| bien| esto| por favor)*(?:(?:,|:)? (?:de )?que|:|,)(?: siempre)? (?P<q>.+)", re.I), _recuerda),
    (re.compile(rf"{_ACUERDATE}(?: siempre| bien)*,? (?P<q>{_YO} .+)", re.I), _recuerda),
    (re.compile(r"(?:sabes |recuerdas |te acuerdas de |dime )?c[oó]mo me llamo( yo)?|cu[aá]l es mi nombre|(?:sabes|recuerdas|te acuerdas de) mi nombre", re.I), lambda m: _mi_nombre()),
    (re.compile(r"(?:dime )?qu[eé] (?:cosas )?(?:recuerdas|sabes|te acuerdas)(?: de m[ií]| sobre m[ií])|(?:dime )?qu[eé] (?:cosas )?recuerdas|(?:dime )?qu[eé] (?:tienes|hay) en (?:tu|la) memoria", re.I), lambda m: cuenta()),
    (re.compile(r"(?:borra|vac[ií]a|limpia)(?: toda)? (?:tu|la) memoria|olv[ií]da(?:te)?(?:lo)?(?: de)? todo(?: lo que (?:sabes|recuerdas)(?: de m[ií])?)?", re.I), lambda m: ("forget", {"fact": "*"})),
    (re.compile(r"olv[ií]da(?:te)?(?: de)? (?:que )?(?P<q>(?!mi voz|eso\b|esto\b|lo\b|la\b|el\b).+)|(?:borra|quita|elimina) (?:de )?(?:tu|la) memoria (?:que |lo de )?(?P<r>.+)", re.I),
     lambda m: ("forget", {"fact": m.group("q") or m.group("r")})),
]
