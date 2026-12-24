"""Cacharro: the name it answers to, chosen by the user ("Albert" instead of "Cacharro").

It is stored in cacharro.json with the other looks. A chosen name is compared by how it
sounds in Spanish, so "Alberto" or "Alber" still count when speech-to-text misspells it.
"""

from __future__ import annotations

import json
import re
import unicodedata

DEFECTO = "Cacharro"
_SALUDO = "oje|oi|j|jei|hey|hei|hi|he|ey|eh|ei|ay|y|oye|hoy|oiga|hola|okay|ok|vale"
# How Whisper writes "cacharro" (add more here if it misses you).
_CACHARRO = (
    r"(cacharro|cacharros|chacarro|chacarros|cacharr[uú]|cacharr[oó]n|cacharrillo|cacharo|cacharrito|kacharro|catcharro|gacharro|cachorro|cacharra|ca charro"
    r"|caja rro|casarro|cajarro|kasarro|cachaarro|ultron)"
)
_PREFIJO = re.compile(rf"^\W*({_SALUDO}|hoy he)?\W*{_CACHARRO}\b\W*", re.I)
_DENTRO = re.compile(rf"\b{_CACHARRO}\b", re.I)
_COMUNES = set(
    "hola oye para vale que como calla basta espera gracias bueno pues esto eso mira dime pon abre cierra sube baja "
    "luz casa hoy ahora bien nada todo silencio cancela por favor asistente tonto".split()
)
# "a partir de ahora te llamas Albert", "quiero que te llames Albert", "llámate Albert"
CAMBIAR = re.compile(
    r"(?:(?:a partir de ahora|desde ahora|ahora)[, ]+)?(?:(?<=ahora )te llamas|(?<=ahora, )te llamas|ll[aá]mate|te voy a llamar|te vas a llamar|quiero que te llames"
    r"|quiero llamarte|c[aá]mbiate el nombre (?:a|por)|tu nuevo nombre es|tu nombre ahora es)\s+(?P<n>[^\W\d_]{3,20}(?: [^\W\d_]{2,16})?)"
    r"(?:,? (?:a partir de ahora|desde ahora))?[.!]?",
    re.I,
)

# "Cacharro" and "Chacarro" get mixed up all the time, saying them and hearing them: being
# called either of them, it answers to both (and to "Cacharrú", "Caciaro", "Che carro"…).
_FAMILIA = ("kaxaro", "xakaro")
# what one says before the name to call somebody
_ANTES = re.compile(r"^\W*(?:(?:a ver|bueno|pues|venga|mira|perdona|quiz[aá]s es)\W+)+", re.I)

_cache: tuple[float, str] = (-1.0, DEFECTO)


def nombre() -> str:
    global _cache
    from ultron.core.paths import get_config_dir

    p = get_config_dir() / "cacharro.json"
    try:
        t = p.stat().st_mtime
        if t != _cache[0]:
            _cache = (t, json.loads(p.read_text(encoding="utf-8")).get("nombre") or DEFECTO)
        return _cache[1]
    except (OSError, ValueError):  # missing, or being written right now
        return _cache[1] if p.exists() else DEFECTO


def limpiar(n: str) -> str:
    """The name ready to store; ValueError says, in Spanish, why it can't be."""
    n = " ".join(n.split())
    if not n:
        return DEFECTO
    if len(n) > 20 or not re.fullmatch(r"[^\W\d_]{3,}( [^\W\d_]{2,})?", n):
        raise ValueError("Pon un nombre de 3 a 20 letras, de una o dos palabras, sin números ni signos.")
    from ultron.cacharro_censura import hay

    if hay(n):
        raise ValueError("Esa palabra está censurada. Elige otro nombre.")
    if n.lower() in _COMUNES:
        raise ValueError(f"«{n}» se dice mucho al hablar y saltaría sin querer. Elige otro.")
    return " ".join(w[0].upper() + w[1:] for w in n.split())


def _suena(t: str) -> str:
    """A rough key of how it sounds in Spanish."""
    t = unicodedata.normalize("NFD", t.lower().replace("ñ", "ny"))
    t = re.sub(r"[^a-z]", "", t)
    for a, b in (("ch", "x"), ("sh", "x"), ("ph", "f"), ("ll", "y"), ("qu", "k"), ("h", ""), ("v", "b"), ("w", "u"), ("z", "s")):
        t = t.replace(a, b)
    t = re.sub(r"c(?=[ei])", "s", t).replace("c", "k")
    t = re.sub(r"g(?=[ei])", "j", t)
    return re.sub(r"(.)\1+", r"\1", t)


def _cerca(a: str, b: str) -> bool:
    """The same sound, or one letter apart when the name is long enough not to be confused."""
    if a == b:
        return True
    if len(b) < 6 or abs(len(a) - len(b)) > 1 or not a or a[0] != b[0]:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    return a[i + (len(a) >= len(b)) :] == b[i + (len(b) >= len(a)) :]


def _letras(a: str, b: str) -> int:
    """How many letters have to change to get from one to the other."""
    fila = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        antes, fila[0] = fila[0], i
        for j, y in enumerate(b, 1):
            antes, fila[j] = fila[j], min(fila[j] + 1, fila[j - 1] + 1, antes + (x != y))
    return fila[-1]


def _familia(toks: list[re.Match[str]], i: int) -> int | None:
    """Where the call ends if a word (or two: "Che carro") at i sounds nearly like Cacharro."""
    for k in (1, 2):
        if i + k <= len(toks):
            s = _suena("".join(t.group() for t in toks[i : i + k]))
            for clave in _FAMILIA:
                d = _letras(s, clave)
                if s[:1] == clave[0] and (d <= 1 or (d == 2 and len(s) > len(clave))):
                    return toks[i + k - 1].end()
    # "Oye Chacarro" and "Ey Chacarro" run together: "Hoy echa carro", "Eicha carro"
    for k in range(1, 5) if i == 0 else ():
        if k <= len(toks):
            s = _suena("".join(t.group() for t in toks[:k]))
            if "x" in s and s.endswith("aro") and any(
                _letras(s, saludo + clave) <= margen for saludo, margen in (("oye", 2), ("ey", 1)) for clave in _FAMILIA
            ):
                return toks[k - 1].end()
    return None


def _en(toks: list[re.Match[str]], i: int, clave: str, n: int) -> int | None:
    """Where the name ends if it starts at word i ("Al Bert" counts too)."""
    for k in range(1, n + 2):
        if i + k <= len(toks):
            s = _suena("".join(t.group() for t in toks[i : i + k]))
            if s == clave or ((k <= n or i) and _cerca(s, clave)):  # "Oye, al ver" is Albert; just "al ver" is not
                return toks[i + k - 1].end()
    return None


def llamada(texto: str) -> int | None:
    """Where the order starts, if the text begins by calling it: "Oye Albert, …"."""
    n = nombre()
    if m := _ANTES.match(texto):  # "A ver, Cacharro…"
        fin = llamada(texto[m.end() :])
        if fin is not None:
            return m.end() + fin
    toks, clave = list(re.finditer(r"\w+", texto)), _suena(n)
    if clave in _FAMILIA:
        if m := _PREFIJO.match(texto):
            return m.end()
        for i in (0, 1):
            if i == 0 or (toks and re.fullmatch(_SALUDO, toks[0].group(), re.I)):
                fin = _familia(toks, i)
                if fin is not None:
                    return fin + len(re.match(r"\W*", texto[fin:]).group())
        return None
    for i in (0, 1, 2):  # "Oye Albert"; the small CPU model also writes "Hoy el Albert"
        if i == 1 and not (toks and re.fullmatch(_SALUDO, toks[0].group(), re.I)):
            break
        if i == 2 and not (len(toks) > 1 and re.fullmatch("(hoy|oye) (he|el|e)", f"{toks[0].group()} {toks[1].group()}", re.I)):
            break
        fin = _en(toks, i, clave, len(n.split()))
        if fin is not None:
            return fin + len(re.match(r"\W*", texto[fin:]).group())
    return None


def quitar(texto: str) -> str:
    """The text without the call at the start."""
    fin = llamada(texto)
    return texto if fin is None else texto[fin:]


def presente(texto: str) -> bool:
    n = nombre()
    if _suena(n) in _FAMILIA and _DENTRO.search(texto):
        return True
    if n == DEFECTO:
        return False
    toks, clave = list(re.finditer(r"\w+", texto)), _suena(n)
    return any(_en(toks[i:], 0, clave, len(n.split())) is not None for i in range(len(toks)))


def poner(texto: str) -> str:
    """Its own name in what it says and shows."""
    return re.sub(r"\b(Ultron|Cacharro)\b", nombre(), texto)
