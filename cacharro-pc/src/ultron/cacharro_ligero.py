"""Cacharro: use as little memory as possible while it waits.

Loading the speech models and libraries leaves ~1 GB in RAM that is hardly touched again
(measured: 1020 MB -> 80 MB, still recognising speech). Windows takes back what isn't used;
anything needed again comes back by itself.
"""

import ctypes
import sys
import threading
import time

MB_DE_SOBRA = 150


def suelta() -> None:
    import psutil

    if sys.platform != "win32" or psutil.Process().memory_info().rss < MB_DE_SOBRA << 20:
        return
    k = ctypes.WinDLL("kernel32")
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.SetProcessWorkingSetSize.argtypes = (ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t)
    k.SetProcessWorkingSetSize(k.GetCurrentProcess(), ctypes.c_size_t(-1).value, ctypes.c_size_t(-1).value)


def vigila() -> None:
    """Once it has finished starting, and every 5 minutes if it has grown again."""

    def bucle() -> None:
        time.sleep(60)
        while True:
            try:
                suelta()
            except Exception:
                return
            time.sleep(300)

    threading.Thread(target=bucle, daemon=True, name="cacharro-ligero").start()
