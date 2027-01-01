"""Cacharro: run the app in a child process and start it again if it crashes.

The audio and tray libraries are native code; a crash there (Windows heap corruption)
can't be caught in Python. Turning it off leaves the APAGADO mark first, so it stays off
even if that native code crashes while closing.
On its own and importing next to nothing, because it stays open all day just waiting.
"""

import logging
import subprocess
import sys
import time

log = logging.getLogger("ultron.desktop")
APAGADO = "apagado"  # file in the data folder: turned off on purpose


def vigila() -> None:
    from ultron.core.paths import get_config_dir

    home = get_config_dir()
    home.mkdir(exist_ok=True)
    logging.basicConfig(
        filename=home / "desktop.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = [a for a in sys.argv[1:] if a != "--child"]
    crashes: list[float] = []
    marca = home / APAGADO
    while True:
        marca.unlink(missing_ok=True)
        rc = subprocess.call([sys.executable, "-m", "ultron.ultron_desktop", "--child", *args])
        if rc == 0 or marca.exists():
            return
        now = time.time()
        crashes = [t for t in crashes if now - t < 300] + [now]
        log.error("Ultron desktop exited with code %#x; restarting", rc & 0xFFFFFFFF)
        if len(crashes) > 5:  # crashing over and over: stop instead of looping forever
            log.error("Ultron desktop keeps crashing; giving up")
            return
        time.sleep(3)
