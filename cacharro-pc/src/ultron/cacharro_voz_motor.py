"""The natural voices' engine (VoxCPM2), in its own Python because of PyTorch.

cacharro_voz_local starts it by path: python cacharro_voz_motor.py PORT PARENT_PID. Only this PC:
GET /vivo {"listo": bool}; POST /decir {"texto","ref"} -> raw 16-bit mono PCM as it is made.
It ends with the program that started it, or after 10 minutes without being asked anything,
so the graphics card is free when a normal voice is chosen.
"""

import ctypes
import json
import os
import queue
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PASOS = int(os.environ.get("CACHARRO_VOZ_PASOS", "6"))
modelo = None
uso = time.time()
ritmo = 1.0  # seconds of work for each second of voice; over 1 when a game uses the card too
trabajos = queue.Queue()  # PyTorch works on one thread only: the main one


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def _cabecera(self, codigo, tipo="application/json", **mas):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        for k, v in mas.items():
            self.send_header(k.replace("_", "-"), str(v))
        self.end_headers()

    def _propio(self):  # a web page can't send this header here (no CORS)
        if self.headers.get("X-Cacharro") == "1":
            return True
        self._cabecera(403)
        return False

    def do_GET(self):
        global uso
        if self._propio():
            uso = time.time()
            self._cabecera(200)
            self.wfile.write(json.dumps({"listo": modelo is not None}).encode())

    def do_POST(self):
        if not self._propio():
            return
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        if modelo is None:
            return self._cabecera(503)
        sale, para = queue.Queue(), threading.Event()
        trabajos.put((d, sale, para))
        try:
            x = sale.get()
            if x is None:
                return self._cabecera(500)
            self._cabecera(200, "application/octet-stream", X_Rate=modelo.tts_model.sample_rate, X_Ritmo=round(ritmo, 2))
            while x is not None:
                self._manda(x)
                x = sale.get()
        except OSError:  # told to be quiet: whoever asked has hung up
            para.set()

    def _manda(self, x):
        self.wfile.write((x.clip(-1, 1) * 32767).astype("<i2").tobytes())
        self.wfile.flush()


def vigila(pid):
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    padre = k.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    while time.time() - uso < 600:
        if not padre or k.WaitForSingleObject(ctypes.c_void_p(padre), 3000) == 0:
            break
    os._exit(0)


def carga():
    global modelo, uso, ritmo
    from voxcpm import VoxCPM

    m = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False)
    ref = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voces", "hombre.flac")
    for _ in range(2):  # the first one is slow
        t, n = time.time(), 0
        for x in m.generate_streaming(text="Hola, ya estoy listo.", reference_wav_path=ref, inference_timesteps=PASOS):
            n += len(x)
        ritmo = (time.time() - t) / max(0.5, n / m.tts_model.sample_rate)
    modelo, uso = m, time.time()
    print("listo", flush=True)


if __name__ == "__main__":
    s = ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H)
    threading.Thread(target=vigila, args=(int(sys.argv[2]),), daemon=True).start()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        carga()
    except Exception as e:  # no memory left on the card, no model…
        print("fallo:", repr(e), flush=True)
        os._exit(1)
    while True:
        d, sale, para = trabajos.get()
        uso = time.time()
        try:
            gen = modelo.generate_streaming(
                text=d["texto"], reference_wav_path=d["ref"], inference_timesteps=PASOS, cfg_value=2.0,
                max_len=50 + int(1.3 * len(d["texto"])),  # it rarely forgets to stop: don't let it ramble
            )
            n = 0
            for x in gen:
                if para.is_set():
                    break
                sale.put(x)
                n += len(x)
            else:
                ritmo = (time.time() - uso) / max(0.5, n / modelo.tts_model.sample_rate)
            gen.close()
        except Exception as e:
            print("fallo:", repr(e), flush=True)
        sale.put(None)
        uso = time.time()
