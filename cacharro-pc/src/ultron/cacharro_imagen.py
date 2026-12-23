"""Cacharro: the user's own picture instead of the sphere, talking.

The picture lives in <config>/cacharro-imagen.png. `boca` is where its mouth is:
[x, y, w], the centre and the width as fractions of the picture. Opening the mouth
pushes the lower lip down (the chin stays put) over a dark gap; the PC page and the
Android app do the same maths. Without a mouth, the picture bounces instead.
"""

from __future__ import annotations

import io
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps

MAX_SIDE = 800
MAX_PIXELS = 50_000_000
DARK = (38, 8, 12)  # inside of the mouth
LEVELS = 9  # mouth openings drawn for the floating ball


def ruta() -> Path:
    from ultron.core.paths import get_config_dir

    return get_config_dir() / "cacharro-imagen.png"


def guardar(raw: bytes) -> None:
    """Check it really is a picture, make it a reasonable size and store it as PNG."""
    try:
        img = Image.open(io.BytesIO(raw))
        if img.width * img.height > MAX_PIXELS:
            raise ValueError("Esa imagen es demasiado grande.")
        img = ImageOps.exif_transpose(img).convert("RGBA")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("No puedo abrir esa imagen. Prueba con un PNG o un JPG.") from exc
    alpha = img.getchannel("A")
    if alpha.getextrema()[1] < 8:
        raise ValueError("Esa imagen es completamente transparente.")
    if alpha.getextrema()[0] < 250:
        img = img.crop(alpha.point(lambda a: 255 if a > 8 else 0).getbbox())
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    if min(img.size) < 8:
        raise ValueError("Esa imagen es demasiado pequeña o demasiado estrecha.")
    if img.getchannel("A").getextrema()[0] >= 250:  # a photo: soften its corners
        big = Image.new("L", (img.width * 2, img.height * 2), 0)
        ImageDraw.Draw(big).rounded_rectangle(
            (0, 0, big.width - 1, big.height - 1), radius=round(min(big.size) * 0.14), fill=255
        )
        img.putalpha(big.resize(img.size, Image.LANCZOS))
    p = ruta()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    img.save(tmp, "PNG")
    tmp.replace(p)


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


def frames(state: str, size: int, color: str, accent: str, boca: list[float]) -> list[Image.Image]:
    """The floating ball's frames. "speaking" gives one per mouth opening (LEVELS of them),
    picked by how loud the voice is; the other states are loops."""
    base = Image.open(ruta()).convert("RGBA")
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
        fr = fr.resize((size, size), Image.LANCZOS)
        # the ball's window has no half-transparent pixels: a hard edge avoids a dark fringe
        fr.putalpha(fr.getchannel("A").point(lambda a: 255 if a > 120 else 0))
        out.append(fr)
    return out
