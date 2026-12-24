"""Cacharro: cut a picture out of its background and find its mouth, on this PC.

quitar_fondo(img)  the picture without its background (None if it can't tell them apart)
buscar_cara(img)   its mouth [x, y, width] and its eyes [x, y, x, y], as fractions of the picture
                   ([], [] if there is no face)
cara_gemini(img)   the same, asking Gemini: for drawings and animals. It sends the picture
                   to Google, so it only runs when the user presses its button.
"""

from __future__ import annotations

import base64
import functools
import io
import os
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

MODELOS = Path(__file__).with_name("modelos")


@functools.lru_cache(maxsize=2)
def _modelo(nombre: str):  # noqa: ANN202
    import onnxruntime as ort

    op = ort.SessionOptions()
    op.intra_op_num_threads = 4
    return ort.InferenceSession(str(MODELOS / nombre), op, providers=["CPUExecutionProvider"])


def tiene_fondo(img: Image.Image) -> bool:
    """False when the picture already comes cut out (a good part of it is see-through)."""
    a = np.asarray(img.getchannel("A"))
    return float((a < 30).mean()) < 0.03


def _figura(rgb: Image.Image) -> np.ndarray:
    """How likely each pixel is part of the subject, 0..1."""
    x = np.asarray(rgb.resize((320, 320), Image.LANCZOS), np.float32)
    x = (x / max(1.0, float(x.max())) - (0.485, 0.456, 0.406)) / (0.229, 0.224, 0.225)
    s = _modelo("u2netp.onnx")
    m = s.run(None, {s.get_inputs()[0].name: x.transpose(2, 0, 1)[None].astype(np.float32)})[0][0, 0]
    m = (m - m.min()) / max(1e-6, float(m.max() - m.min()))
    big = Image.fromarray((m * 255).astype(np.uint8)).resize(rgb.size, Image.BICUBIC)
    return np.asarray(big, np.float32) / 255


def _liso(rgb: np.ndarray) -> np.ndarray | None:
    """The background when it is one flat colour (typical of drawings): sharper than the model."""
    from scipy import ndimage

    borde = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]]).astype(np.int16)
    color = np.median(borde, axis=0)
    if (np.abs(borde - color).max(axis=1) < 16).mean() < 0.85:
        return None
    zonas, _ = ndimage.label(np.abs(rgb.astype(np.int16) - color).max(axis=2) < 24)
    toca = np.unique(np.concatenate([zonas[0], zonas[-1], zonas[:, 0], zonas[:, -1]]))
    return np.isin(zonas, toca[toca > 0])


def quitar_fondo(img: Image.Image) -> Image.Image | None:
    from scipy import ndimage

    rgb = img.convert("RGB")
    fig = _figura(rgb)
    fondo = _liso(np.asarray(rgb))
    if fondo is not None:
        # what the model is sure about stays, even if it has the background's colour (a white shirt)
        m = ~fondo | (fig > 0.9)
        m = ndimage.binary_erosion(m, iterations=1, border_value=1)  # the halo around drawings
        alpha = Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.7))
    else:
        m = np.clip((fig - 0.3) / 0.45, 0, 1)
        zonas, n = ndimage.label(m > 0.3)
        if n > 1:  # loose bits of background
            tam = np.bincount(zonas.ravel())[1:]
            m = m * ~np.isin(zonas, 1 + np.flatnonzero(tam < tam.max() * 0.05))
        alpha = Image.fromarray((m * 255).astype(np.uint8))
    lleno = float((np.asarray(alpha) > 128).mean())
    if not 0.02 < lleno < 0.985:
        return None
    out = img.convert("RGBA")
    out.putalpha(Image.fromarray(np.minimum(np.asarray(alpha), np.asarray(out.getchannel("A")))))
    return out


def buscar_cara(img: Image.Image) -> tuple[list[float], list[float]]:
    """YuNet, on two sizes: a face that fills the picture is found better with some margin."""
    plano = Image.new("RGBA", img.size, (128, 128, 128, 255))
    plano.alpha_composite(img.convert("RGBA"))
    s = _modelo("face_detection_yunet_2023mar.onnx")
    w, h = img.size
    mejor, boca, ojos = 0.0, [], []
    for lado in (640, 380):
        k = lado / max(w, h)
        ox, oy = (640 - w * k) / 2, (640 - h * k) / 2
        lienzo = Image.new("RGB", (640, 640), (128, 128, 128))
        lienzo.paste(plano.convert("RGB").resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS), (round(ox), round(oy)))
        x = np.asarray(lienzo, np.float32)[:, :, ::-1].transpose(2, 0, 1)[None]
        r = dict(zip([o.name for o in s.get_outputs()], s.run(None, {"input": np.ascontiguousarray(x)})))
        for paso in (8, 16, 32):
            p = np.sqrt(np.clip(r[f"cls_{paso}"][0, :, 0], 0, 1) * np.clip(r[f"obj_{paso}"][0, :, 0], 0, 1))
            ancho = np.exp(r[f"bbox_{paso}"][0, :, 2]) * paso / k
            nota = np.where(p > 0.6, p * ancho, 0)  # the biggest clear face
            i = int(nota.argmax())
            if nota[i] <= mejor:
                continue
            fila, col = divmod(i, 640 // paso)
            pts = (r[f"kps_{paso}"][0, i].reshape(5, 2) + (col, fila)) * paso
            (x1, y1), (x2, y2) = pts[3:]  # the corners of the mouth
            bx, by = ((x1 + x2) / 2 - ox) / k / w, ((y1 + y2) / 2 - oy) / k / h
            if 0 < bx < 1 and 0 < by < 1:
                mejor = float(nota[i])
                boca = _boca(bx, by, float(np.hypot(x2 - x1, y2 - y1)) * 1.1 / k / w)
                ojos = _ojos([v for x, y in pts[:2] for v in ((x - ox) / k / w, (y - oy) / k / h)])
    return boca, ojos


def _boca(x: float, y: float, ancho: float) -> list[float]:
    return [round(float(x), 4), round(float(y), 4), round(min(0.9, max(0.04, float(ancho))), 4)]


def _ojos(v: list[float]) -> list[float]:
    return [round(float(x), 4) for x in v] if all(0 < x < 1 for x in v) else []


def cara_gemini(img: Image.Image) -> tuple[list[float], list[float]]:
    import httpx

    from ultron.server.cacharro_api import _value

    clave = _value("GEMINI_API_KEY")
    if not clave:
        raise ValueError("Falta la clave de Gemini. Ponla en Ajustes.")
    plano = Image.new("RGBA", img.size, (128, 128, 128, 255))
    plano.alpha_composite(img.convert("RGBA"))
    b = io.BytesIO()
    plano.convert("RGB").save(b, "JPEG", quality=88)
    pide = (
        "Find the mouth and both eyes of the main character in this picture (person, animal, drawing or object with a face). "
        'Answer only JSON: {"mouth": [ymin, xmin, ymax, xmax], "eye1": [ymin, xmin, ymax, xmax], "eye2": [ymin, xmin, ymax, xmax]} with the tight '
        "boxes around the lips or mouth and around each eye, normalized to 0-1000. If it has a face but no visible mouth, give where the mouth "
        'would be. An eye that cannot be seen: null. If there is no face at all: {"mouth": null, "eye1": null, "eye2": null}'
    )
    try:
        r = httpx.post(
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            headers={"Authorization": f"Bearer {clave}"},
            json={
                "model": os.environ.get("CACHARRO_MODELO_BOCA", "gemini-flash-lite-latest"),
                "max_tokens": 300,
                "reasoning_effort": "none",
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": pide},
                    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()}},
                ]}],
            },
            timeout=30,
        )
        r.raise_for_status()
        texto = r.json()["choices"][0]["message"]["content"] or ""
    except Exception as exc:
        raise ValueError("Gemini no ha contestado. Prueba otra vez dentro de un momento.") from exc
    n = r"\s*(-?[\d.]+)\s*"  # read piece by piece: the small model doesn't always close its JSON well
    cajas = {k: [min(1.0, max(0.0, float(v) / 1000)) for v in m.groups()] if (m := re.search(rf'"{k}"\s*:\s*\[{n},{n},{n},{n}\]', texto)) else None
             for k in ("mouth", "eye1", "eye2")}
    if not cajas["mouth"]:
        return [], []
    y0, x0, y1, x1 = cajas["mouth"]
    ojos = [v for k in ("eye1", "eye2") if (c := cajas[k]) for v in ((c[1] + c[3]) / 2, (c[0] + c[2]) / 2)]
    return _boca((x0 + x1) / 2, (y0 + y1) / 2, x1 - x0) if x1 > x0 and y1 > y0 else [], _ojos(ojos) if len(ojos) == 4 else []
