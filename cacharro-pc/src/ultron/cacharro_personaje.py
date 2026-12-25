"""Cacharro: the user's picture as a character that leans out of a corner of the screen.

It slides up from the bottom corner when called, answers from there moving its mouth
with the voice, and goes back down. Drawn with UpdateLayeredWindow (real transparency),
so its edges are smooth over any window. All methods run on Tk's thread.
"""

from __future__ import annotations

import ctypes
import logging
import math
import threading
import time
from ctypes import wintypes

import numpy as np
from PIL import Image, ImageDraw

from ultron import cacharro_gestos, cacharro_imagen

log = logging.getLogger("ultron-desktop")
OVER = 0.03  # this much stays below the edge, so swaying never shows a gap


class _BLEND(ctypes.Structure):
    _fields_ = [("op", ctypes.c_byte), ("flags", ctypes.c_byte), ("alpha", ctypes.c_ubyte), ("fmt", ctypes.c_byte)]


class _BMI(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("w", wintypes.LONG), ("h", wintypes.LONG), ("planes", wintypes.WORD),
        ("bits", wintypes.WORD), ("comp", wintypes.DWORD), ("img", wintypes.DWORD), ("x", wintypes.LONG),
        ("y", wintypes.LONG), ("used", wintypes.DWORD), ("imp", wintypes.DWORD), ("colors", wintypes.DWORD * 3),
    ]


_user = ctypes.WinDLL("user32")
_gdi = ctypes.WinDLL("gdi32")
_H, _P = wintypes.HANDLE, ctypes.c_void_p
_user.GetDC.restype, _user.GetDC.argtypes = _H, [_H]
_user.ReleaseDC.argtypes = [_H, _H]
_user.GetParent.restype, _user.GetParent.argtypes = _H, [_H]
_user.GetWindowLongW.argtypes = [_H, ctypes.c_int]
_user.SetWindowLongW.argtypes = [_H, ctypes.c_int, ctypes.c_long]
_user.UpdateLayeredWindow.argtypes = [_H, _H, _P, _P, _H, _P, wintypes.DWORD, _P, wintypes.DWORD]
_gdi.CreateCompatibleDC.restype, _gdi.CreateCompatibleDC.argtypes = _H, [_H]
_gdi.CreateDIBSection.restype = _H
_gdi.CreateDIBSection.argtypes = [_H, _P, wintypes.UINT, _P, _H, wintypes.DWORD]
_gdi.SelectObject.restype, _gdi.SelectObject.argtypes = _H, [_H, _H]
_gdi.DeleteObject.argtypes = [_H]
_gdi.DeleteDC.argtypes = [_H]


def capa(win) -> int:  # noqa: ANN001
    """Make a Tk window layered (real transparency), out of the taskbar and never taking the
    keyboard from what you are doing. Tk may undo it when showing the window: call it then."""
    h = _user.GetParent(win.winfo_id())
    _user.SetWindowLongW(h, -20, _user.GetWindowLongW(h, -20) | 0x80000 | 0x80 | 0x08000000)
    return h


def pintar(hwnd: int, img: Image.Image, x: int, y: int, alpha: float = 1.0) -> None:
    """Show an RGBA picture as the window, at x, y."""
    a = np.asarray(img, np.uint16)
    bgra = np.empty(a.shape, np.uint8)
    bgra[..., :3] = a[..., 2::-1] * a[..., 3:] // 255  # premultiplied, as Windows wants
    bgra[..., 3] = a[..., 3]
    h, w = a.shape[:2]
    info = _BMI(size=40, w=w, h=-h, planes=1, bits=32)
    bits = _P()
    scr = _user.GetDC(None)
    dc = _gdi.CreateCompatibleDC(scr)
    bmp = _gdi.CreateDIBSection(dc, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
    try:
        if not bmp:
            return
        ctypes.memmove(bits, bgra.tobytes(), w * h * 4)
        old = _gdi.SelectObject(dc, bmp)
        _user.UpdateLayeredWindow(
            hwnd, scr, ctypes.byref(wintypes.POINT(x, y)), ctypes.byref(wintypes.SIZE(w, h)), dc,
            ctypes.byref(wintypes.POINT(0, 0)), 0, ctypes.byref(_BLEND(0, 0, round(255 * alpha), 1)), 2,
        )
        _gdi.SelectObject(dc, old)
    finally:
        if bmp:
            _gdi.DeleteObject(bmp)
        _gdi.DeleteDC(dc)
        _user.ReleaseDC(None, scr)


def _zona() -> tuple[int, int, int, int]:
    """The main screen without the taskbar."""
    r = wintypes.RECT()
    _user.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
    return r.left, r.top, r.right, r.bottom


class Personaje:
    def __init__(self, root, clic, menu):  # noqa: ANN001
        import tkinter as tk

        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.withdraw()
        self.win.update_idletasks()
        self.win.bind("<ButtonRelease-1>", lambda e: clic())
        self.win.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
        self.key: tuple | None = None
        self.bocas: list[Image.Image] = []  # one per mouth opening
        self.poses: dict[str, Image.Image] = {}  # its other pictures, by moment
        self.pose = self.pide = ""  # the moment that shows, and the one asked for
        self.pose_t = self.pide_t = 0.0
        self.fuera = 0.0  # 0 hidden below the edge .. 1 all the way out
        self.o = 0.0
        self.pensando = 0.0
        self.last = time.perf_counter()
        self.shown = False

    def _cargar(self, key: tuple) -> None:
        """Draw every mouth opening at its size, off the UI thread."""
        self.key, self.bocas, self.poses = key, [], {}
        _imagen, boca, tam, poses = key
        x0, y0, x1, y1 = _zona()

        def go():
            try:
                def abre(p):  # noqa: ANN001, ANN202
                    img = Image.open(p).convert("RGBA")
                    k = min((y1 - y0) * tam / img.height, (x1 - x0) * 0.45 / img.width)
                    return img.resize((max(8, round(img.width * k)), max(8, round(img.height * k))), Image.LANCZOS)

                img = abre(cacharro_imagen.ruta())
                otras = {}
                for m, ident, _ver in poses:
                    try:
                        otras[m] = abre(cacharro_imagen.archivo(ident))
                    except (OSError, ValueError):
                        log.warning("The picture for %r is missing", m)
                n = cacharro_imagen.LEVELS
                out = [cacharro_imagen.abrir_boca(img, list(boca), i / (n - 1)) for i in range(n)]
                if self.key == key:
                    self.poses, self.bocas = otras, out
            except Exception:
                log.exception("The character couldn't be drawn")

        threading.Thread(target=go, daemon=True, name="cacharro-personaje").start()

    def _ver(self, si: bool) -> None:
        if si == self.shown:
            return
        self.shown = si
        (self.win.deiconify if si else self.win.withdraw)()
        if si:
            self.win.attributes("-topmost", True)
            capa(self.win)

    def frame(self, key: tuple | None, lado: str, visible: bool, state: str, nivel: float | None, color: str,
              ojos: list | None = None, gesto: tuple | None = None, pose: str = "", caras: dict | None = None) -> None:
        """One tick. key = (picture, mouth, size, ((moment, id, version)…)), or None when the character isn't used;
        nivel = how loud the voice is (None = not speaking); gesto = (reaction, seconds since it began);
        pose = the moment whose picture shows; caras = {moment: {boca, ojos}}."""
        now = time.perf_counter()
        dt, self.last = min(0.1, now - self.last), now
        if key is None:
            self.fuera = 0.0
            self._ver(False)
            return
        if key != self.key:
            self._cargar(key)
        if not self.bocas:
            self._ver(False)
            return
        paso = dt / (0.45 if visible else 0.35)
        self.fuera = min(1.0, self.fuera + paso) if visible else max(0.0, self.fuera - paso)
        if self.fuera <= 0:
            self._ver(False)
            return
        self.o += ((nivel or 0.0) - self.o) * min(1.0, dt * 25)
        self.pensando += ((state == "thinking") - self.pensando) * min(1.0, dt * 8)
        self._ver(True)
        if pose != self.pide:
            self.pide, self.pide_t = pose, now
        if self.pide != self.pose and now - self.pide_t > 0.12:  # not for a blink between two sentences
            self.pose, self.pose_t = self.pide, now
        otra = self.poses.get(self.pose)  # one of its other pictures: whole, its mouth isn't moved
        img = otra or self.bocas[round(self.o * (len(self.bocas) - 1))]
        boca = list(key[1])
        if otra:
            c = (caras or {}).get(self.pose) or {}
            boca, ojos = c.get("boca") or [], c.get("ojos")
        w, h = img.size
        que, gt = gesto or ("", 0.0)
        g = cacharro_gestos.fuerza(gt) if que else 0.0
        dibuja = g and not (otra and self.pose == que)  # with its own picture for the reaction, nothing on top
        if dibuja:
            img = cacharro_gestos.cara(img, cacharro_gestos.puntos(w, h, boca, ojos or []), que, g, gt)
        u = self.fuera - 1
        # comes out with a little bounce, goes in smoothly
        e = 1 + 2.2 * u**3 + 1.2 * u**2 if visible else self.fuera**2 * (3 - 2 * self.fuera)
        sin_boca = bool(otra) or not key[1]
        salto = 0.03 * math.sin(math.pi * min(1.0, (now - self.pose_t) / 0.22))  # a hop when the picture changes
        sube = h * (0.006 * math.sin(now * 1.6) + salto + (0.05 if sin_boca else 0.008) * self.o + (cacharro_gestos.sube(que, g, gt) if g else 0.0))
        aire = round(h * 0.16)  # room above for the bounce and the dots
        fr = Image.new("RGBA", (w, h + aire), (0, 0, 0, 0))
        dx = round((1 - min(1.0, e)) * w * 0.35) * (1 if lado == "derecha" else -1)
        dy = aire + round(h * OVER + (1 - e) * h - sube)
        fr.paste(img, (dx, dy))
        if self.pensando > 0.05:  # three dots over its head while it thinks
            d = ImageDraw.Draw(fr)
            r = max(3, round(h * 0.016))
            rgb = tuple(int(color[i : i + 2], 16) for i in (1, 3, 5))
            for i in range(3):
                cy = max(r * 2, dy - r * 3 - abs(math.sin(now * 4 - i * 0.7)) * r * 1.6)
                cx = dx + w / 2 + (i - 1) * r * 3.4
                d.ellipse((cx - r - 1, cy - r - 1, cx + r + 1, cy + r + 1), fill=(0, 0, 0, int(150 * self.pensando)))
                d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=rgb + (int(255 * self.pensando),))
        if dibuja:
            cacharro_gestos.aire(fr, que, g, gt, dx + w / 2, dy, w, h)
        x0, _y0, x1, y1 = _zona()
        pintar(_user.GetParent(self.win.winfo_id()), fr, x1 - w if lado == "derecha" else x0, y1 - fr.height)
