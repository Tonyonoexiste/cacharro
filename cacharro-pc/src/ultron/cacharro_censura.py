"""Words Cacharro never says, writes, plays or answers to.

FIJAS (racist and homophobic slurs) are always blocked; the user adds more in Ajustes
(cacharro.json "censura"). An order with one of them is refused; in an answer it becomes ***,
which the voice skips. Whole words only: "jagger" doesn't block "Jägermeister".
"""

from __future__ import annotations

import functools
import re
import unicodedata

DEFECTO = ["jagger", "yagger", "jager", "yager", "jaguer", "yaguer"]  # and how speech recognition may write it
FIJAS = [
    "nigger", "nigga", "niggah", "negrata", "sudaca", "maricon", "maricona", "marica",
    "faggot", "bollera", "travelo", "spic", "chink", "tranny",
]
NO = "Eso no lo digo ni lo pongo."
_LETRAS = {"a": "a4@", "e": "e3", "i": "i1!", "o": "o0", "s": "s5$", "g": "g9"}


def _plano(t: str) -> str:
    """Lower case without accents, one character for each of the original's."""
    return "".join((unicodedata.normalize("NFD", c)[0].lower() or c)[0] for c in t)


@functools.lru_cache(maxsize=8)
def _patron(palabras: tuple[str, ...]) -> re.Pattern[str]:
    alts = []
    for p in sorted({_plano(p) for p in palabras}, key=len, reverse=True):
        trozos = []
        for palabra in p.split():
            sep, letras = r"[._*\-]*", []  # "jaggger", "j4gger" and "j.a.g.g.e.r" too
            for m in re.finditer(r"(.)\1*", palabra):  # a double letter stays double: Níger is a country
                c = f"[{re.escape(_LETRAS.get(m.group(1), m.group(1)))}]"
                letras.append(f"{c}(?:{sep}{c}){{{len(m.group()) - 1},}}")
            trozos.append(sep.join(letras))
        alts.append(r"[\W_]+".join(trozos))
    return re.compile(rf"(?<![^\W_])(?:{'|'.join(alts)})(?:e?s)?(?![^\W_])")


def lista(t: str) -> list[str]:
    """What the user typed in Ajustes (commas or lines) as a clean list."""
    out: list[str] = []
    for p in re.split(r"[,;\n]+", t):
        p = " ".join(re.findall(r"[^\W_]+", p.lower()))[:40]
        if len(p) >= 3 and p not in out:
            out.append(p)
    return out[:200]


def _mias() -> tuple[str, ...]:
    from ultron.server.cacharro_api import look

    v = look().get("censura")
    return tuple(FIJAS) + tuple(DEFECTO if v is None else v)


def hay(t: str) -> bool:
    return bool(_patron(_mias()).search(_plano(t)))


def tapa(t: str) -> str:
    """The text with every blocked word as ***."""
    for m in reversed(list(_patron(_mias()).finditer(_plano(t)))):
        t = t[: m.start()] + "***" + t[m.end() :]
    return t


def filtra(trozos):
    """tapa() for an answer that arrives in pieces: the last words wait, they may be cut in half."""
    espera = max(len(p.split()) for p in _mias())
    resto = ""
    for x in trozos:
        if not isinstance(x, str):
            yield x
            continue
        resto += x
        resto = tapa(resto) if re.search(r"\s$", resto) else resto
        cortes = [m.end() for m in re.finditer(r"\s+", resto)]
        if len(cortes) >= espera and not hay(resto):
            yield resto[: cortes[-espera]]
            resto = resto[cortes[-espera] :]
    if resto:
        yield tapa(resto)


if __name__ == "__main__":
    _mias = lambda: tuple(FIJAS + DEFECTO + ["mick jones"])  # noqa: E731
    for t in ("pon Jagger", "PON JÁGGER!", "j.a.g.g.e.r", "J4gger", "jaggers", "eres un sudaca", "pon a Mick  Jones"):
        assert hay(t), t
    for t in ("un jaguar", "Jägermeister", "Nigeria", "Níger", "Kike", "el coche negro", "maricarmen", "Mick canta", "viaja, gerente", "qué hora es"):
        assert not hay(t), t
    for t in ("Suena Jagger, vale", "Hola Mick Jones y adiós", "nada raro aquí", "Jagger", "a Mick Jones Jagger b"):
        for n in (1, 2, 3, 7):
            assert "".join(filtra(t[i : i + n] for i in range(0, len(t), n))) == tapa(t), (t, n)
    assert lista("Uno, dos tres\nuno; a") == ["uno", "dos tres"]
    print("censura ok")
