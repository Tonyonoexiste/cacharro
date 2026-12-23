"""Cacharro: the HUD sphere for the floating desktop widget, drawn with Pillow.

Same design as the sphere in the Cacharro window (server/cacharro_app/index.html):
a ring of ticks, thick arcs turning the other way, a ring of dots, a geodesic
wire sphere turning in 3D and a white core that pulses with the voice state.
Each look is a seamless loop of FRAMES frames (p goes 0 -> 1).
"""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

FRAMES = 120  # at 25 fps: one calm 4.8 s loop
SS = 3  # drawn 3x larger, then shrunk: smooth lines

LOOKS = {  # energy, turns per loop of the wire sphere, pulse cycles per loop
    "idle": (0.30, 1, 2),
    "follow": (0.55, 1, 4),
    "hearing": (0.75, 2, 6),
    "thinking": (0.60, 3, 4),
    "speaking": (0.70, 2, 12),
    "paused": (0.12, 1, 1),
    "starting": (0.20, 1, 2),
    "error": (0.25, 1, 2),
}


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


@lru_cache(maxsize=1)
def geodesic() -> tuple[np.ndarray, list[tuple[int, int]]]:
    t = (1 + 5**0.5) / 2
    v = [[-1, t, 0], [1, t, 0], [-1, -t, 0], [1, -t, 0], [0, -1, t], [0, 1, t], [0, -1, -t],
         [0, 1, -t], [t, 0, -1], [t, 0, 1], [-t, 0, -1], [-t, 0, 1]]
    faces = [[0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11], [1, 5, 9], [5, 11, 4],
             [11, 10, 2], [10, 7, 6], [7, 1, 8], [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8],
             [3, 8, 9], [4, 9, 5], [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1]]
    verts = [np.array(p, float) / np.linalg.norm(p) for p in v]
    mids: dict[tuple[int, int], int] = {}
    edges: set[tuple[int, int]] = set()

    def mid(a: int, b: int) -> int:
        k = (min(a, b), max(a, b))
        if k not in mids:
            m = verts[a] + verts[b]
            verts.append(m / np.linalg.norm(m))
            mids[k] = len(verts) - 1
        return mids[k]

    for a, b, c in faces:
        ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
        for x, y, z in ((a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)):
            for e in ((x, y), (y, z), (z, x)):
                edges.add((min(e), max(e)))
    return np.array(verts), sorted(edges)


def _mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def _radial(size: int, cx: float, cy: float, r: float, stops: list[tuple[float, tuple, float]]) -> Image.Image:
    """An RGBA radial gradient: stops are (position 0-1, rgb, alpha)."""
    yy, xx = np.mgrid[0:size, 0:size]
    d = np.clip(np.hypot(xx - cx, yy - cy) / r, 0, 1)
    pos = np.array([s[0] for s in stops])
    out = np.zeros((size, size, 4), np.float32)
    for ch in range(3):
        out[..., ch] = np.interp(d, pos, [s[1][ch] for s in stops])
    out[..., 3] = np.interp(d, pos, [s[2] * 255 for s in stops])
    return Image.fromarray(out.astype(np.uint8), "RGBA")


@lru_cache(maxsize=2)
def _disco(S: int) -> Image.Image:
    """Dark glass behind the floating ball, with a soft edge: clean over any wallpaper."""
    n = (5, 9, 17)
    return _radial(S, S / 2, S / 2, S / 2, [(0, (12, 20, 36), 0.95), (0.94, n, 0.95), (0.965, n, 0.3), (1, n, 0)])


def render(p: float, look: str, size: int, color: str, accent: str, bola: bool = False) -> Image.Image:
    """bola = the small floating ball: on dark glass and without the finest ticks."""
    energy, turns, pulses = LOOKS.get(look, LOOKS["idle"])
    tau = 2 * math.pi
    if look == "speaking":
        e = 0.5 + 0.45 * abs(math.sin(tau * p * pulses) * math.sin(tau * p * 5 + 1))
    else:
        e = energy + 0.08 * math.sin(tau * p * pulses)
    C = hex_rgb(color)
    A = hex_rgb(accent)
    if look == "thinking":
        C, A = A, C
    elif look in ("paused", "starting"):
        C = (120, 130, 140)
    elif look == "error":
        C = (190, 60, 220)

    S = size * SS
    cx = cy = S / 2
    R = S * (0.45 if bola else 0.47)
    img = _disco(S).copy() if bola else Image.new("RGBA", (S, S), (0, 0, 0, 0))
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d, gd = ImageDraw.Draw(img), ImageDraw.Draw(glow)
    lw = max(1, round(S / 220))

    # core glow behind everything
    gr = R * (0.55 + 0.25 * e)
    img.alpha_composite(_radial(S, cx, cy, gr * 1.3, [(0, C, 0.55 * e + 0.15), (0.5, C, 0.12 * e), (1, C, 0)]))

    # 1. ticks (symmetric every 3 degrees, 30 with only the big ones: a loop turns one step)
    rot = tau / (12 if bola else 120) * p
    for i in range(0, 120, 10 if bola else 1):
        a = rot + i * tau / 120
        big = i % 10 == 0
        l = R * (0.075 if big else 0.035)
        al = int(255 * (0.75 if big else 0.32))
        d.line([(cx + math.cos(a) * R, cy + math.sin(a) * R),
                (cx + math.cos(a) * (R - l), cy + math.sin(a) * (R - l))],
               fill=C + (al,), width=lw * (2 if big else 1))

    # 2. thick arcs turning the other way (symmetric every 60 degrees), drawn on the glow layer too
    r2 = R * 0.87
    w2 = max(2, round(R * 0.05))
    rot2 = -60 * p
    box = [cx - r2, cy - r2, cx + r2, cy + r2]
    for i in range(6):
        a0 = rot2 + i * 60
        for layer in (d, gd):
            layer.arc(box, a0, a0 + 41, fill=C + (int(255 * (0.55 + 0.4 * e)),), width=w2)
    r = R * 0.81
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=C + (64,), width=lw)
    ra = 360 * p * turns
    r = R * 0.93
    d.arc([cx - r, cy - r, cx + r, cy + r], ra, ra + 52, fill=A + (int(255 * (0.3 + 0.4 * e)),), width=max(1, round(R * 0.012)))

    # 3. dots (symmetric every 5 degrees)
    r3 = R * 0.75
    rot3 = tau / 72 * p
    for i in range(72):
        a = rot3 + i * tau / 72
        rr = R * (0.008 if i % 3 == 0 else 0.005)
        x, y = cx + math.cos(a) * r3, cy + math.sin(a) * r3
        d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=C + (int(255 * (0.65 if i % 3 == 0 else 0.25)),))

    # 4. geodesic wire sphere turning in 3D
    V, E = geodesic()
    rs = R * 0.62 * (1 + 0.03 * e)
    ay = tau * p * turns
    ax = 0.42 + 0.12 * math.sin(tau * p)
    sy, cyy, sx, cxx = math.sin(ay), math.cos(ay), math.sin(ax), math.cos(ax)
    x1 = V[:, 0] * cyy + V[:, 2] * sy
    z1 = -V[:, 0] * sy + V[:, 2] * cyy
    y2 = V[:, 1] * cxx - z1 * sx
    z2 = V[:, 1] * sx + z1 * cxx
    P = np.stack([cx + x1 * rs, cy + y2 * rs, z2], 1)
    for a, b in sorted(E, key=lambda ab: P[ab[0], 2] + P[ab[1], 2]):
        dd = ((P[a, 2] + P[b, 2]) / 2 + 1) / 2
        d.line([(P[a, 0], P[a, 1]), (P[b, 0], P[b, 1])], fill=C + (int(255 * (0.07 + 0.5 * dd * dd)),), width=lw)
    for i in np.argsort(P[:, 2]):
        x, y, z = P[i]
        dd = (z + 1) / 2
        tw = 0.5 + 0.5 * math.sin(tau * p * 3 + i * 1.7)
        rr = R * (0.006 + 0.01 * dd)
        col = _mix(C, (255, 255, 255), 0.5 * dd)
        d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=col + (int(255 * (0.15 + 0.85 * dd * (0.6 + 0.4 * tw))),))

    # glow of the arcs
    img = Image.alpha_composite(glow.filter(ImageFilter.GaussianBlur(R * 0.04)), img)

    # 5. white core
    rc = R * (0.09 + 0.13 * e)
    img.alpha_composite(_radial(S, cx, cy, rc * 2.4, [
        (0, (255, 255, 255), 1), (0.25, _mix(C, (255, 255, 255), 0.6), 0.9), (0.6, C, 0.35), (1, C, 0)]))
    return img.resize((size, size), Image.LANCZOS)


def frames(look: str, size: int, color: str, accent: str, bola: bool = False) -> list[Image.Image]:
    return [render(i / FRAMES, look, size, color, accent, bola) for i in range(FRAMES)]


if __name__ == "__main__":
    import sys
    import time

    t = time.time()
    fr = frames("speaking", 160, "#00e5ff", "#ff9a1e")
    print(f"{len(fr)} frames in {time.time() - t:.1f}s")
    if len(sys.argv) > 1:
        bg = [Image.alpha_composite(Image.new("RGBA", f.size, (5, 8, 11, 255)), f).convert("P", palette=Image.ADAPTIVE) for f in fr]
        bg[0].save(sys.argv[1], save_all=True, append_images=bg[1:], duration=60, loop=0)
