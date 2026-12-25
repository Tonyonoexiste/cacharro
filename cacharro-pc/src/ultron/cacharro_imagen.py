"""Cacharro: the user's own picture instead of the sphere, talking.

The picture in use is <config>/cacharro-imagen.png; all of them are kept in cacharro-imagenes. `boca` is where its mouth is:
[x, y, w], the centre and the width as fractions of the picture. Opening the mouth
pushes the lower lip down (the chin stays put) over a dark gap; the PC page and the
Android app do the same maths. Without a mouth, the picture bounces instead.
"""

from __future__ import annotations

import io
import json
import math
import re
import shutil
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from ultron.cacharro_gestos import GESTOS

MAX_SIDE = 800
MAX_PIXELS = 50_000_000
DARK = (38, 8, 12)  # inside of the mouth
LEVELS = 9  # mouth openings drawn for the floating ball


def ruta() -> Path:
    from ultron.core.paths import get_config_dir

    return get_config_dir() / "cacharro-imagen.png"


def _leer(raw: bytes) -> Image.Image:
    """Check it really is a picture and make it a reasonable size."""
    try:
        img = Image.open(io.BytesIO(raw))
        if img.width * img.height > MAX_PIXELS:
            raise ValueError("Esa imagen es demasiado grande.")
        img = ImageOps.exif_transpose(img).convert("RGBA")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("No puedo abrir esa imagen. Prueba con un PNG o un JPG.") from exc
    if img.getchannel("A").getextrema()[1] < 8:
        raise ValueError("Esa imagen es completamente transparente.")
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    if min(img.size) < 8:
        raise ValueError("Esa imagen es demasiado pequeña o demasiado estrecha.")
    return img


def _esquinas(img: Image.Image) -> Image.Image:
    """A photo with its background: soften its corners."""
    big = Image.new("L", (img.width * 2, img.height * 2), 0)
    ImageDraw.Draw(big).rounded_rectangle(
        (0, 0, big.width - 1, big.height - 1), radius=round(min(big.size) * 0.14), fill=255
    )
    img = img.copy()
    img.putalpha(big.resize(img.size, Image.LANCZOS))
    return img


# -- the history: <config>/cacharro-imagenes/<id>/ with original.png, imagen.png and datos.json ------
# datos.json: boca and ojos (in fractions of imagen.png), sin_fondo, recortable (it came with a background)
# and caja, the part of the original that imagen.png shows. The picture in use is also copied to ruta().
# poses: {moment: id}, other pictures of the history that this character changes to at each moment.

MOMENTOS = ("habla", "pregunta", "escucha", "piensa", *GESTOS)
_CUANDO = {"speaking": ("habla",), "follow": ("pregunta", "escucha"), "hearing": ("escucha",), "thinking": ("piensa",)}


def momento(state: str, pregunta: bool, gesto: str, poses: dict) -> str:
    """Which of its other pictures shows now ("" = its normal one). A reaction wins; without a
    picture for asking, the talking one. The page and the Android app choose the same way."""
    m = (gesto, *(("pregunta",) if state == "speaking" and pregunta else ()), *_CUANDO.get(state, ()))
    return next((x for x in m if x and x in poses), "")


def carpeta() -> Path:
    return ruta().with_name("cacharro-imagenes")


def _dir(ident: str) -> Path:
    if not re.fullmatch(r"\d{1,20}", ident or "") or not (carpeta() / ident / "datos.json").exists():
        raise ValueError("Esa imagen ya no está en el historial.")
    return carpeta() / ident


def datos(ident: str) -> dict:
    return json.loads((_dir(ident) / "datos.json").read_text(encoding="utf-8"))


def _escribir(ident: str, d: dict) -> None:
    (carpeta() / ident / "datos.json").write_text(json.dumps(d), encoding="utf-8")


def _guardar_png(img: Image.Image, p: Path) -> None:
    tmp = p.with_suffix(".tmp")
    img.save(tmp, "PNG")
    tmp.replace(p)


def _a_original(boca: list, caja: list) -> list:
    x0, y0, x1, y1 = caja
    return [x0 + boca[0] * (x1 - x0), y0 + boca[1] * (y1 - y0), boca[2] * (x1 - x0)] if boca else []


def _a_recorte(boca: list, caja: list) -> list:
    x0, y0, x1, y1 = caja
    if not boca:
        return []
    b = [(boca[0] - x0) / (x1 - x0), (boca[1] - y0) / (y1 - y0), min(1.0, boca[2] / (x1 - x0))]
    return [round(v, 4) for v in b] if 0 <= b[0] <= 1 and 0 <= b[1] <= 1 else []


def _mueve(ojos: list, de: list, a: list) -> list:
    """The eyes, from fractions of one crop of the original to fractions of another."""
    out = []
    for i, v in enumerate(ojos):
        o = de[i % 2] + v * (de[i % 2 + 2] - de[i % 2])
        out.append(round((o - a[i % 2]) / (a[i % 2 + 2] - a[i % 2]), 4))
    return out if all(0 <= v <= 1 for v in out) else []


def _preparar(ident: str, d: dict, quitar: bool) -> bool:
    """Draw imagen.png with or without its background; False if it couldn't be removed."""
    from ultron import cacharro_recorte

    orig = Image.open(carpeta() / ident / "original.png").convert("RGBA")
    boca = _a_original(d.get("boca") or [], d.get("caja") or [0, 0, 1, 1])
    cut = cacharro_recorte.quitar_fondo(orig) if quitar and d["recortable"] else None
    ok = cut is not None or not quitar or not d["recortable"]
    img = cut or orig
    caja = [0.0, 0.0, 1.0, 1.0]
    if cut is not None or not d["recortable"]:  # trim the empty margin
        l, t, r, b = img.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
        if min(r - l, b - t) >= 8:
            img = img.crop((l, t, r, b))
            caja = [l / orig.width, t / orig.height, r / orig.width, b / orig.height]
    elif orig.getchannel("A").getextrema()[0] >= 250:
        img = _esquinas(img)
    _guardar_png(img, carpeta() / ident / "imagen.png")
    if d.get("ojos"):
        d["ojos"] = _mueve(d["ojos"], d.get("caja") or [0, 0, 1, 1], caja)
    d.update(caja=caja, sin_fondo=cut is not None, boca=_a_recorte(boca, caja))
    _escribir(ident, d)
    return ok


def anadir(raw: bytes) -> tuple[str, dict]:
    """A new picture: without its background and with its mouth already found, if it can."""
    from ultron import cacharro_recorte

    orig = _leer(raw)
    ident = str(time.time_ns() // 1_000_000)
    p = carpeta() / ident
    p.mkdir(parents=True)
    try:
        _guardar_png(orig, p / "original.png")
        # the mouth is looked for in the original: the background helps the detector
        boca, ojos = cacharro_recorte.buscar_cara(orig)
        d = {"recortable": cacharro_recorte.tiene_fondo(orig), "boca": boca, "ojos": ojos, "caja": [0, 0, 1, 1]}
        _preparar(ident, d, True)
    except BaseException:
        shutil.rmtree(p, ignore_errors=True)
        raise
    return ident, d


def fondo(ident: str, quitar: bool) -> dict:
    _dir(ident)
    d = datos(ident)
    if not _preparar(ident, d, quitar):
        raise ValueError("No distingo el fondo en esa imagen, así que la dejo entera.")
    return d


def boca_auto(ident: str, gemini: bool = False) -> dict:
    """Look for the mouth again; ValueError when there is none to be found."""
    from ultron import cacharro_recorte

    orig = Image.open(_dir(ident) / "original.png").convert("RGBA")
    b, ojos = (cacharro_recorte.cara_gemini if gemini else cacharro_recorte.buscar_cara)(orig)
    d = datos(ident)
    b = _a_recorte(b, d["caja"])
    if not b:
        raise ValueError("No encuentro la boca en esa imagen. Haz clic donde esté.")
    _escribir(ident, {**d, "ojos": _mueve(ojos, [0, 0, 1, 1], d["caja"])})
    return poner_boca(ident, b)


def ojos(ident: str) -> list:
    """Where its eyes are; looked for once in the pictures from before it had reactions."""
    d = datos(ident)
    if "ojos" not in d:
        from ultron import cacharro_recorte

        orig = Image.open(_dir(ident) / "original.png").convert("RGBA")
        d["ojos"] = _mueve(cacharro_recorte.buscar_cara(orig)[1], [0, 0, 1, 1], d["caja"])
        _escribir(ident, d)
    return d["ojos"]


def poner_boca(ident: str, boca: list[float]) -> dict:
    _dir(ident)
    d = {**datos(ident), "boca": boca}
    _escribir(ident, d)
    return d


def usar(ident: str) -> dict:
    """Make it the picture that shows; returns its data."""
    d = datos(ident)
    tmp = ruta().with_suffix(".tmp")
    shutil.copyfile(_dir(ident) / "imagen.png", tmp)
    tmp.replace(ruta())
    return d


def archivo(ident: str) -> Path:
    return _dir(ident) / "imagen.png"


def poner_pose(ident: str, cuando: str, otra: str) -> None:
    """The picture `otra` for that moment of the character `ident` ("" = none)."""
    if cuando not in MOMENTOS:
        raise ValueError("Ese momento no existe.")
    d = datos(ident)
    p = {k: v for k, v in (d.get("poses") or {}).items() if k != cuando}
    if otra:
        _dir(otra)
        p[cuando] = otra
    _escribir(ident, {**d, "poses": p})


def poses(ident: str) -> dict[str, dict]:
    """{moment: {id, ver, boca, ojos}}, without the ones deleted from the history. ver changes with the picture."""
    out = {}
    for m, i in (datos(ident).get("poses") or {}).items():
        try:
            d = datos(i)
            out[m] = {"id": i, "ver": archivo(i).stat().st_mtime_ns // 1_000_000, "boca": d.get("boca") or [], "ojos": d.get("ojos") or []}
        except (ValueError, OSError):
            continue
    return out


def historial() -> list[str]:
    try:
        ids = [p.name for p in carpeta().iterdir() if p.name.isdigit() and (p / "datos.json").exists()]
    except OSError:
        return []
    return sorted(ids, key=int, reverse=True)


def miniatura(ident: str) -> bytes:
    img = Image.open(_dir(ident) / "imagen.png").convert("RGBA")
    img.thumbnail((200, 200), Image.LANCZOS)
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def borrar(ident: str) -> None:
    shutil.rmtree(_dir(ident))


def rescatar(ident: int, boca: list) -> str:
    """A picture set before there was a history: put it there as it is."""
    img = Image.open(ruta()).convert("RGBA")
    p = carpeta() / str(ident)
    p.mkdir(parents=True, exist_ok=True)
    _guardar_png(img, p / "original.png")
    _guardar_png(img, p / "imagen.png")
    from ultron import cacharro_recorte

    _escribir(str(ident), {"recortable": cacharro_recorte.tiene_fondo(img), "sin_fondo": False, "boca": boca, "caja": [0, 0, 1, 1]})
    return str(ident)


def abrir_boca(img: Image.Image, boca: list[float], o: float) -> Image.Image:
    """The picture with its mouth open by `o` (0 closed, 1 wide open)."""
    if not boca or o <= 0.01:
        return img
    src = np.asarray(img)
    h, w = src.shape[:2]
    half = max(1.0, boca[2] * w / 2)
    cx, my = boca[0] * w, min(h - 2, int(boca[1] * h))
    lip = min(h - my, max(2, round(half * 2.2)))  # how far down the face moves
    out = src.copy()
    for x in range(max(0, math.ceil(cx - half)), min(w, int(cx + half) + 1)):
        gap = min(lip * 0.6, half * 0.9 * o * (1 - ((x - cx) / half) ** 2))
        g = round(gap)
        if g < 1:
            continue
        ys = my + (np.arange(lip - g) * lip / (lip - g)).astype(int)
        out[my + g : my + lip, x] = src[ys, x]
        out[my : my + g, x, :3] = DARK
        out[my : my + g, x, 3] = src[my, x, 3]
    return Image.fromarray(out, "RGBA")


def _rgb(h: str) -> tuple[int, int, int]:
    return tuple(int(h[i : i + 2], 16) for i in (1, 3, 5))


def frames(state: str, size: int, color: str, accent: str, boca: list[float], pose: str = "") -> list[Image.Image]:
    """The floating ball's frames. "speaking" gives one per mouth opening (LEVELS of them),
    picked by how loud the voice is; the other states are loops. pose = another picture of the history."""
    base = Image.open(archivo(pose) if pose else ruta()).convert("RGBA")
    S = size * 2
    base.thumbnail((round(S * 0.84), round(S * 0.84)), Image.LANCZOS)
    talking = state == "speaking"
    n = LEVELS if talking else 50
    out = []
    for i in range(n):
        p = i / n
        o = i / (LEVELS - 1) if talking else 0.0
        img = abrir_boca(base, boca, o)
        k = 1 + (0.02 if boca else 0.09) * o if talking else 1 + 0.015 * math.sin(math.tau * p)
        k *= 0.98
        img = img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.LANCZOS)
        fr = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(fr)
        w = max(3, S // 40)
        box = (w, w, S - w - 1, S - w - 1)
        if state == "thinking":
            for a in (0, 180):
                d.arc(box, 360 * p + a, 360 * p + a + 90, fill=_rgb(accent) + (255,), width=w)
        elif state in ("hearing", "follow", "speaking"):
            d.ellipse(box, outline=_rgb(color) + (255,), width=w)
        elif state == "error":
            d.ellipse(box, outline=(190, 60, 220, 255), width=w)
        fr.alpha_composite(img, ((S - img.width) // 2, (S - img.height) // 2))
        out.append(fr.resize((size, size), Image.LANCZOS))
    return out
