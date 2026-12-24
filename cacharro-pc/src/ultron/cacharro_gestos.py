"""Cacharro: it reacts to what it is told. A compliment makes it blush, an insult makes it sad…

de(text)        the reaction to clear words, at once and without asking anybody
filtra(stream)  the AI's own: it may put in its answer "[sonrojo]"; that never gets spoken
puntos(…)       where the eyes and cheeks of the user's picture are
cara(…), aire(…), ojitos(…)  the drawing, with Pillow (the desktop)

The same numbers are in server/cacharro_app/index.html and the phone's SphereView.kt.
"""

from __future__ import annotations

import functools
import math
import re
import unicodedata
from collections.abc import Iterable, Iterator
from typing import Any

from PIL import Image, ImageDraw, ImageFont

GESTOS = ("sonrojo", "amor", "risa", "triste", "sorpresa")
DURA = 6.0  # seconds, with a soft start and end
TONO = {"sonrojo": (255, 90, 140), "amor": (255, 60, 110), "risa": (255, 200, 60), "triste": (90, 140, 255), "sorpresa": (255, 240, 200)}
PARA_LA_IA = (
    " Your face shows feelings. ONLY if the user is saying something emotional to you or about you, start the reply with one tag: "
    "[sonrojo] (they praise or thank you), [amor] (they say they love you), [risa] (a joke or something funny, theirs or the one you tell), "
    "[triste] (they insult or scold you, or tell you something sad), [sorpresa] (amazing news). "
    "For orders, questions and normal talk: no tag."
)


# -- what they said ----------------------------------------------------------------------------

_BUENO = (r"(bien|genial|perfecto|increible|fantastico|estupendo|excelente|maravilloso|brutal|fenomenal|espectacular|impresionante|la leche|lo mas|"
          r"(el|la|lo) (mejor|puto amo|mas grande)|(un|una) (crack|maquina|genio|sol|fenomeno|artista|amor|cielo|campeon|figura|pasada|encanto)|(el|un) amo|crack|"
          r"buen\w*|gran\w*|list[oa]|inteligente|guap\w+|bonit[oa]|maj[oa]|simpatic[oa]|mon[oa]|adorable|util|rapid[oa]|amable|encantador\w*)")
_MALO = (r"(tont\w+|inutil\w*|idiota|imbecil|estupid[oa]|mal[oa]|fe[oa]|pesad[oa]|lent[oa]|un desastre|una (mierda|basura|porqueria)|basura|burr[oa]|"
         r"subnormal|gilipollas|torpe|cutre|penoso|horrible|lo peor|el peor|ridicul[oa]|patetic[oa])")
_MUY = r"(muy |tan |super |mas |el mas |la mas |bastante |realmente |de verdad |todo |toda )*"
_REGLAS = [
    ("amor", re.compile(r"\bte (quiero|amo|adoro)( (mucho|muchisimo|un monton|tio|tia|cacharro))*$|\beres (el amor de mi vida|mi amor)\b|\bme (encantas|enamoras)\b")),
    ("triste", re.compile(
        rf"\b(eres|estas|pareces) {_MUY}{_MALO}\b|\bque (tonto|inutil|torpe|malo|feo) eres\b|\bque te den\b|\bno (vales|sirves)( para)? nada\b|\bno sirves\b|\bte odio\b|"
        r"\b(lo )?(has|estas) (hecho|haciendo|hecho todo)( muy)? (mal|fatal)\b|\b(muy )?mal(isimo)? (trabajo|hecho)\b|\b(que|vaya) (mierda|basura|porqueria|desastre)( de asistente)?$|"
        r"\bme (has fallado|has decepcionado|decepcionas|caes mal)\b|\bno me (gustas|caes bien)\b|\bestoy (muy )?(triste|mal|deprimid[oa])\b")),
    ("risa", re.compile(r"\b(ja|je|ji){2,}j?\b|\bja ja\b|\bque (gracioso|risa|gracia)\b|\bme (parto|meo|muero|troncho)( de)?( la)?( risa)?$|\beres (muy |tan |la mar de )?(gracios[oa]|divertid[oa])\b")),
    ("sonrojo", re.compile(
        rf"\beres {_MUY}{_BUENO}\b|\bque {_MUY}(bien|bonito|guapo|listo|majo|mono|bueno|crack|rapido) (eres|lo haces|lo has hecho|hablas|funcionas|estas|te ha quedado|has quedado)\b|"
        rf"\b(muy |que |super |menudo )?(buen|gran|excelente) (trabajo|curro)\b|\b(lo )?(has|estas) (hecho|haciendo){{0,1}} ?{_MUY}(bien|genial|perfecto|de lujo|fenomenal|increible)\b|"
        r"\b(estoy|me siento) (muy )?orgullos[oa] de ti\b|\bme (gustas|caes( muy)? bien)\b|\bbien hecho\b|\bte (felicito|has superado|has lucido|mereces)\b|\bfelicidades\b|\benhorabuena\b")),
    ("sorpresa", re.compile(r"\bno te lo vas a creer\b|\badivina (que|quien)\b|^(guau|wow|hala|ostras|madre mia|no me digas|no puede ser)\b.{0,20}$")),
]
# said on their own: "Muy bien.", "Perfecto, gracias."
_SUELTO = re.compile(
    rf"((ah|oh|vale|ok|si|hala|jo|pues|oye|esta|ha estado|ha quedado|te ha quedado|que|asi me gusta|muchas|muchisimas|mil|gracias|{_MUY.strip('*')}|cacharro|tio|crack|maquina) ?)*"
    r"(muy bien|que bien|genial|perfecto|increible|fantastico|estupendo|excelente|maravilloso|brutal|fenomenal|espectacular|impresionante|asi me gusta|gracias|crack|maquina)"
    r"( (gracias|muchas gracias|cacharro|tio|crack|maquina|amigo|por todo))*"
)
_NO = re.compile(r"\b(no|ni|nunca|tampoco|nada|poco|dejado de)\b")


def _plano(t: str) -> str:
    t = unicodedata.normalize("NFD", t.lower())
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in t if unicodedata.category(c) != "Mn")))


# words for somebody else, or the name of something
_RECADO = re.compile(r"\b(dile|diles|decirle|manda|mandale|envia|enviale|escribe|escribele|responde|respondele|contesta|traduce|apunta|recuerdame|correo|mensaje)\b")
_ORDEN = re.compile(r"^(oye |y |ahora |por favor |cacharro )*(pon|ponme|reproduce|canta|busca|abre|di|anade|toca|llama|que significa|como se dice)\b")


def de(dicho: str) -> str:
    """The reaction to what was said; "" when it isn't plain (then the AI may tell)."""
    from ultron import cacharro_nombre

    dicho = cacharro_nombre.quitar(dicho or "")
    if len(dicho.split()) > 16 or _RECADO.search(_plano(dicho)):
        return ""
    for frase in re.split(r"(?<=[.,;:!?…])\s+", dicho):
        p = re.sub(rf"\b{re.escape(_plano(cacharro_nombre.nombre()))}\b", "cacharro", _plano(frase))
        if not p or _ORDEN.search(p):
            continue
        for que, patron in _REGLAS:
            m = patron.search(p)
            if m and (que == "triste" or not _NO.search(p[: m.start()])) and not (que == "sonrojo" and "?" in frase):  # "¿eres rápido?"
                return que
        if "?" not in frase and _SUELTO.fullmatch(p):
            return "sonrojo"
    return ""


_MARCA = re.compile(rf"\[\s*({'|'.join(GESTOS)})\s*\]\s*", re.I)


def filtra(trozos: Iterable[Any], avisa) -> Iterator[Any]:  # noqa: ANN001
    """Pass the answer on without its tags, and tell avisa(gesture) about them."""
    guarda = ""

    def quita(m: re.Match[str]) -> str:
        avisa(m.group(1).lower())
        return ""

    for x in trozos:
        if not isinstance(x, str):
            yield x
            continue
        guarda = _MARCA.sub(quita, guarda + x)
        i = guarda.rfind("[")  # a tag may be half way: keep it until it's whole
        corta = i if i >= 0 and "]" not in guarda[i:] and len(guarda) - i < 14 else len(guarda)
        sale, guarda = guarda[:corta], guarda[corta:]
        if sale:
            yield sale
    if guarda:
        yield guarda


# -- the drawing ---------------------------------------------------------------------------------


def fuerza(t: float) -> float:
    """How strong it is t seconds after it began, 0..1."""
    return max(0.0, min(1.0, t / 0.35, DURA - t)) if 0 <= t < DURA else 0.0


def sube(que: str, g: float, t: float) -> float:
    """How much the figure goes up, as a part of its height."""
    if que == "risa":
        return 0.012 * g * abs(math.sin(t * 11))
    if que == "sorpresa":
        return 0.014 * abs(math.sin(t * 6)) * math.exp(-t * 1.2)
    return -0.03 * g if que == "triste" else 0.0


def puntos(w: float, h: float, boca: list[float], ojos: list[float]) -> dict[str, Any] | None:
    """Pixels: both eyes, both cheeks and d, the distance between the eyes. With only the mouth, a guess."""
    m = (boca[0] * w, boca[1] * h) if boca else None
    if ojos:
        a, b = (ojos[0] * w, ojos[1] * h), (ojos[2] * w, ojos[3] * h)
        if a[0] > b[0]:
            a, b = b, a
        d = math.dist(a, b)
    if ojos and d > 2 and not (m and m[1] <= (a[1] + b[1]) / 2):
        cx, cy = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        ux, uy = (b[0] - a[0]) / d, (b[1] - a[1]) / d
        if not m:
            m = (cx - uy * d * 1.1, cy + ux * d * 1.1)
    elif m:
        d = max(4.0, min(boca[2] * w * 1.3, 0.42 * w))
        cx, cy, ux, uy = m[0], max(h * 0.08, m[1] - 1.1 * d), 1.0, 0.0
        a, b = (cx - d / 2, cy), (cx + d / 2, cy)
    else:
        return None
    bx, by = 0.62 * (m[0] - cx), 0.62 * (m[1] - cy)
    return {
        "ojos": [a, b], "d": d, "boca": m,
        "mofletes": [(a[0] - ux * 0.18 * d + bx, a[1] - uy * 0.18 * d + by), (b[0] + ux * 0.18 * d + bx, b[1] + uy * 0.18 * d + by)],
    }


@functools.lru_cache(maxsize=8)
def _moflete(r: int) -> Image.Image:
    import numpy as np

    n = r * 2 + 1
    y, x = np.mgrid[-1 : 1 : n * 1j, -1 : 1 : n * 1j]
    k = np.clip(1 - np.hypot(x, y / 0.72), 0, 1) ** 0.8
    a = np.zeros((n, n, 4), np.uint8)
    a[..., :3] = (255, 60, 100)
    a[..., 3] = (k * 185).astype(np.uint8)
    im = Image.fromarray(a, "RGBA")
    S = Image.new("RGBA", (n * 3, n * 3), (0, 0, 0, 0))
    d = ImageDraw.Draw(S)
    for i in (-1, 0, 1):
        cx, c, q = n * 1.5 + i * n * 0.62, n * 1.5, n * 0.3
        d.line((cx + q * 0.45, c - q, cx - q * 0.45, c + q), fill=(225, 30, 75, 170), width=max(2, n // 7))
    im.alpha_composite(S.resize((n, n), Image.LANCZOS))
    return im


def _con(im: Image.Image, g: float) -> Image.Image:
    if g >= 0.995:
        return im
    im = im.copy()
    im.putalpha(im.getchannel("A").point(lambda a: int(a * g)))
    return im


def _gota(d: ImageDraw.ImageDraw, x: float, y: float, r: float, a: float) -> None:
    c = (120, 200, 255, int(235 * a))
    d.polygon([(x, y - r * 2), (x - r * 0.9, y - r * 0.2), (x + r * 0.9, y - r * 0.2)], fill=c)
    d.ellipse((x - r, y - r, x + r, y + r), fill=c)


def cara(img: Image.Image, p: dict[str, Any] | None, que: str, g: float, t: float) -> Image.Image:
    """The picture with its cheeks red or its tears, never outside the figure."""
    if not p or g <= 0.01 or que == "sorpresa":
        return img
    capa = Image.new("RGBA", img.size, (0, 0, 0, 0))
    if que in ("sonrojo", "amor", "risa"):
        r = max(3, round(p["d"] * 0.3))
        im = _con(_moflete(r), g * (0.6 if que == "risa" else 1))
        for x, y in p["mofletes"]:
            capa.paste(im, (round(x) - r, round(y) - r))
    else:
        d = ImageDraw.Draw(capa)
        r = max(1.5, p["d"] * 0.07)
        for i, (x, y) in enumerate(p["ojos"]):
            k = (t * 0.55 + i * 0.5) % 1
            mx, my = p["mofletes"][i]
            _gota(d, x + (mx - x) * k, y + p["d"] * 0.2 + (my - y) * 1.3 * k, r * min(1, k * 4 + 0.3), g * min(1, (1 - k) * 4))
    from PIL import ImageChops

    capa.putalpha(ImageChops.multiply(capa.getchannel("A"), img.getchannel("A")))
    return Image.alpha_composite(img, capa)


@functools.lru_cache(maxsize=16)
def _corazon(r: int) -> Image.Image:
    n, k = r * 2 + 3, 4
    im = Image.new("RGBA", (n * k, n * k), (255, 70, 120, 0))
    pts = []
    for i in range(36):
        a = i / 36 * math.tau
        pts.append((n * k / 2 + r * k * math.sin(a) ** 3, n * k / 2 - r * k * (13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)) / 16))
    ImageDraw.Draw(im).polygon(pts, fill=(255, 70, 120, 255))
    return im.resize((n, n), Image.LANCZOS)


@functools.lru_cache(maxsize=8)
def _letra(px: int) -> Any:
    try:
        return ImageFont.truetype("segoeuib.ttf", max(6, px))
    except OSError:
        return ImageFont.load_default()


def aire(fr: Image.Image, que: str, g: float, t: float, cx: float, alto: float, ancho: float, h: float) -> None:
    """What floats around the head: hearts, "ja", "!". alto = y of the top of the head; h = the figure's height."""
    if g <= 0.01 or que == "triste":
        return
    capa = Image.new("RGBA", fr.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(capa)
    if que == "sorpresa":
        k = 1 + 0.5 * math.exp(-t * 5) * math.cos(t * 16)
        d.text((cx, alto + h * 0.03), "!", font=_letra(round(h * 0.17 * k)), anchor="mb", fill=(255, 210, 60, int(255 * g)),
               stroke_width=max(1, round(h * 0.008)), stroke_fill=(20, 12, 0, int(200 * g)))
    else:
        n = {"sonrojo": 3, "amor": 6, "risa": 4}[que]
        for i in range(n):
            p = (t * 0.45 + i / n) % 1
            x = cx + math.sin(i * 2.4 + 0.8) * ancho * 0.36 + math.sin(p * 6 + i) * ancho * 0.02
            y = alto + h * 0.38 * (1 - p) - h * 0.03
            a = int(235 * g * math.sin(math.pi * p))
            if que == "risa":
                d.text((x, y), "ja", font=_letra(round(h * 0.075)), anchor="mm", fill=(255, 215, 70, a), stroke_width=max(1, round(h * 0.005)), stroke_fill=(20, 12, 0, a * 3 // 4))
            else:
                im = _con(_corazon(max(2, round(h * (0.026 + 0.008 * (i % 3))))), a / 255)
                esq = (round(x - im.width / 2), round(y - im.height / 2))
                capa.paste(Image.alpha_composite(capa.crop((*esq, esq[0] + im.width, esq[1] + im.height)), im), esq)
    fr.alpha_composite(capa)


def ojitos(im: Image.Image, que: str, g: float, t: float) -> Image.Image:
    """The sphere has no face: tint it and give it little eyes for a moment."""
    if g <= 0.01:
        return im
    S = im.width
    c, R = S / 2, S * 0.45
    from PIL import ImageChops

    tinte = Image.new("RGBA", im.size, TONO[que] + (0,))
    tinte.putalpha(im.getchannel("A").point(lambda a: int(a * 0.28 * g)))
    out = Image.alpha_composite(im, tinte)
    k = 3
    capa = Image.new("RGBA", (S * k, S * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(capa)
    a = int(255 * g)
    d.ellipse([(c - R * 0.6) * k, (c - R * 0.6) * k, (c + R * 0.6) * k, (c + R * 0.6) * k], fill=(6, 10, 20, int(190 * g)))
    y = c - R * 0.08 - R * sube(que, g, t) * 3
    for s in (-1, 1):
        x, r = c + s * R * 0.24, R * 0.12
        caja = [(x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k]
        w = max(2, round(R * 0.055 * k))
        if que == "sorpresa":
            d.ellipse(caja, outline=(255, 255, 255, a), width=w)
        elif que == "triste":
            d.arc(caja, 20, 160, fill=(255, 255, 255, a), width=w)
            p = (t * 0.55 + (s > 0) * 0.5) % 1
            _gota(d, x * k, (y + r * 1.4 + p * R * 0.3) * k, R * 0.05 * k, g * min(1, (1 - p) * 4))
        else:
            d.arc(caja, 200, 340, fill=(255, 255, 255, a), width=w)
    if que in ("sonrojo", "amor", "risa"):
        r = max(3, round(R * 0.14 * k))
        m = _con(_moflete(r), g)
        for s in (-1, 1):
            capa.alpha_composite(m, (round((c + s * R * 0.38) * k) - r, round((y + R * 0.2) * k) - r))
    out = Image.alpha_composite(out, capa.resize(im.size, Image.LANCZOS))
    out.putalpha(ImageChops.lighter(out.getchannel("A"), im.getchannel("A")))
    aire(out, que, g, t, c, S * 0.2, S * 0.9, S)
    return out
