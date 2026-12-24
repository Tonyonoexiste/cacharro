"""Cacharro: is a game in front? (so it can step aside: game mode).

It only looks at which window is in front and the name of its program. It never opens,
reads or touches the game, so an anti-cheat has nothing to object to.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from pathlib import Path

# Full screen, but not games.
_NO = set(
    "explorer chrome msedge firefox opera opera_gx brave vivaldi vlc mpv mpc-hc64 potplayermini64 wmplayer spotify powerpnt "
    "winword excel acrord32 acrobat obs64 mstsc discord steam steamwebhelper epicgameslauncher riotclientservices "
    "riotclientux battle.net code windowsterminal applicationframehost lockapp searchhost shellexperiencehost "
    "startmenuexperiencehost screenclippinghost snippingtool photos python pythonw robloxstudiobeta blender zoom teams ms-teams "
    "stremio kodi netflix".split()
)
_DUDOSOS = {"java", "javaw"}  # Minecraft, but also any other Java program: only in full screen
_CARPETAS = ("\\steamapps\\", "\\riot games\\", "\\epic games\\", "\\xboxgames\\", "\\gog galaxy\\games\\", "\\ubisoft game launcher\\games\\", "\\ea games\\")


def _conocidos() -> set[str]:
    """The programs Windows' own Game Bar has recognised as games on this PC."""
    import winreg

    out: set[str] = set()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"System\GameConfigStore\Children") as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    with winreg.OpenKey(k, winreg.EnumKey(k, i)) as h:
                        out.add(Path(winreg.QueryValueEx(h, "MatchedExeFullPath")[0]).stem.lower())
                except OSError:
                    continue
    except OSError:
        pass
    return out


def es_juego(ruta: str, completa: bool, conocidos: set[str], exclusiva: bool = False) -> bool:
    nombre = Path(ruta).stem.lower()
    if not nombre or nombre in _NO:
        return False
    if nombre in conocidos and nombre not in _DUDOSOS:
        return True
    return completa and (nombre in conocidos or exclusiva or any(c in ruta.lower() for c in _CARPETAS))


def _bonito(ruta: str) -> str:
    n = Path(ruta).stem
    for cola in ("-Win64-Shipping", "Client-Win64-Shipping", "_x64_rtl", "PlayerBeta"):
        n = n.removesuffix(cola)
    return n.capitalize() if n.isupper() or n.islower() else n


def delante() -> tuple[int, str] | None:
    """(process id, name) of the game in front, or None."""
    if sys.platform != "win32":
        return None
    import psutil

    u = ctypes.WinDLL("user32")
    u.GetForegroundWindow.restype = u.MonitorFromWindow.restype = ctypes.c_void_p
    for f, a in ((u.GetWindowThreadProcessId, 1), (u.GetWindowRect, 1), (u.IsIconic, 0), (u.GetWindowLongW, 1), (u.MonitorFromWindow, 1), (u.GetMonitorInfoW, 1)):
        f.argtypes = [ctypes.c_void_p] + ([ctypes.c_void_p if f in (u.GetWindowThreadProcessId, u.GetWindowRect, u.GetMonitorInfoW) else ctypes.c_int] if a else [])
    h = u.GetForegroundWindow()
    if not h or u.IsIconic(h):
        return None
    pid = wintypes.DWORD()
    u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    try:
        p = psutil.Process(pid.value)
        try:
            ruta = p.exe()
        except psutil.AccessDenied:  # a protected game still shows its name
            ruta = p.name()
    except psutil.Error:
        return None

    class Info(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("mon", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

    r, i = wintypes.RECT(), Info(cb=ctypes.sizeof(Info))
    u.GetWindowRect(h, ctypes.byref(r))
    u.GetMonitorInfoW(u.MonitorFromWindow(h, 2), ctypes.byref(i))
    m = i.mon
    con_marco = u.GetWindowLongW(h, -16) & 0xC00000 == 0xC00000  # a title bar: just maximised
    completa = not con_marco and r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom
    estado = ctypes.c_int()
    ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(estado))
    return (pid.value, _bonito(ruta)) if es_juego(ruta, completa, _conocidos(), completa and estado.value == 3) else None


def abierto(pid: int) -> bool:
    import psutil

    return psutil.pid_exists(pid)


class Vigia:
    """Decides when game mode goes on and off. mira() is called every few seconds."""

    def __init__(self) -> None:
        self.activo = False
        self.nombre = ""
        self.pid = 0  # 0 = put on by hand with no game in front: it stays until they take it off
        self._visto = 0
        self._ignora = 0  # they took it off during this game: leave that game alone

    def pon(self, on: bool, delante=delante) -> None:
        j = delante()
        if on:
            self.activo, self._ignora = True, 0
            self.pid, self.nombre = j or (0, "")  # with a game in front, until it is closed
        else:
            self._ignora = self.pid or (j[0] if j else 0)
            self.activo, self.pid, self.nombre = False, 0, ""

    def mira(self, auto: bool, delante=delante, abierto=abierto) -> None:
        if self.activo:
            if self.pid and not abierto(self.pid):
                self.activo, self.pid, self.nombre = False, 0, ""
            return
        j = delante() if auto else None
        if not j or j[0] == self._ignora:
            self._visto = 0
        elif j[0] == self._visto:  # twice in a row: not a window passing by
            self.activo, (self.pid, self.nombre), self._visto = True, j, 0
        else:
            self._visto = j[0]
