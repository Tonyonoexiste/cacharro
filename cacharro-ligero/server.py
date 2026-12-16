"""Cacharro: servidor local + panel de control en http://localhost:8765"""
import collections
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

# Arrancado sin consola (pythonw, en el portátil): la salida va a data/cacharro.log
if sys.stdout is None or sys.stderr is None:
    _logf = open(Path(__file__).parent / "data" / "cacharro.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = _logf

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

import store
from brain import Brain
from integrations import REGISTRY

LOG = collections.deque(maxlen=300)


def log(msg: str):
    LOG.append({"t": time.strftime("%H:%M:%S"), "msg": msg})
    print(msg)


brain = Brain(log)
voice = None


def get_voice():
    global voice
    if voice is None:
        from voice import Voice
        voice = Voice(brain, log, lambda: store.load()["settings"])
    return voice


app = FastAPI(title="Cacharro")
STATIC = Path(__file__).parent / "static"


# ---------- acceso remoto con clave ----------
LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}
LOGIN_HTML = """<!DOCTYPE html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Cacharro</title>
<body style="background:#0b0f14;color:#d8e3ee;font:16px system-ui;display:grid;place-items:center;height:100vh;margin:0">
<form action="/" style="display:grid;gap:12px;width:280px"><h2 style="color:#38c6f4;margin:0">Cacharro</h2>
<input name="t" placeholder="Clave de acceso" autocomplete="off" style="padding:10px;border-radius:6px;border:1px solid #1f2a36;background:#121922;color:#fff">
<button style="padding:10px;border:0;border-radius:6px;background:#38c6f4;font-weight:600">Entrar</button></form></body></html>"""


@app.middleware("http")
async def require_token(request: Request, call_next):
    """Desde el propio ordenador no pide nada; desde otro aparato exige la clave de la app."""
    if request.client and request.client.host in LOCAL_HOSTS:
        return await call_next(request)
    token = store.load()["settings"]["app_token"]
    from_url = request.query_params.get("t", "").strip().lower()
    given = request.headers.get("x-cacharro-token") or request.cookies.get("cacharro_token") or from_url
    if not given or not secrets.compare_digest(given.strip().lower(), token):
        if request.url.path == "/":
            return HTMLResponse(LOGIN_HTML, status_code=401)
        return JSONResponse({"detail": "Clave de Cacharro incorrecta"}, status_code=401)
    if from_url:  # entró con ?t=CLAVE: guardarla en una cookie y limpiar la URL
        resp = RedirectResponse(request.url.path)
        resp.set_cookie("cacharro_token", token, max_age=3600 * 24 * 365, httponly=True, samesite="lax")
        return resp
    return await call_next(request)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/ping")
def ping():
    return {"ok": True, "name": "Cacharro"}


def _addresses():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    tailscale = None
    exe = shutil.which("tailscale") or r"C:\Program Files\Tailscale\tailscale.exe"
    try:
        out = subprocess.run([exe, "ip", "-4"], capture_output=True, text=True, timeout=3,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        tailscale = out.stdout.strip().splitlines()[0] if out.returncode == 0 and out.stdout.strip() else None
    except Exception:
        pass
    ips.discard("127.0.0.1")
    return tailscale, sorted(ip for ip in ips if ip != tailscale)


@app.get("/api/remote")
def remote_info():
    s = store.load()["settings"]
    tailscale, lan = _addresses()
    return {"enabled": s["remote_access"], "active": BOUND_HOST == "0.0.0.0", "token": s["app_token"],
            "tailscale": f"http://{tailscale}:8765" if tailscale else None,
            "lan": [f"http://{ip}:8765" for ip in lan]}


@app.post("/api/restart")
def restart():
    log("🔄 Reiniciando Cacharro...")
    args = [a for a in sys.argv if a != "--no-browser"] + ["--no-browser", "--wait"]
    subprocess.Popen([sys.executable] + args, cwd=str(Path(__file__).parent))
    threading.Timer(0.5, lambda: os._exit(0)).start()
    return {"ok": True}


# ---------- estado ----------
@app.get("/api/state")
def state():
    cfg = store.load()
    try:
        import google_accounts as ga
        accounts, has_client = ga.list_accounts(), ga.has_client()
    except Exception as e:
        accounts, has_client = [], False
        log(f"⚠️ Google: {e}")
    integrations = [{"id": i.id, "name": i.name, "description": i.description,
                     **cfg["integrations"].get(i.id, {"enabled": False, "config": {}})}
                    for i in REGISTRY.values()]
    settings = dict(cfg["settings"])
    key = settings.pop("gemini_api_key", "") or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    settings["gemini_key_hint"] = ("…" + key[-4:]) if key else ""   # nunca se envía la clave entera al navegador
    return {"settings": settings, "integrations": integrations, "webhooks": cfg["webhooks"],
            "mcp_servers": cfg["mcp_servers"], "accounts": accounts, "google_client": has_client,
            "voice_status": voice.status if voice else "apagado"}


@app.get("/api/log")
def get_log():
    return list(LOG)


# ---------- chat por texto ----------
class Chat(BaseModel):
    text: str
    speak: bool = False


@app.post("/api/chat")
def chat(c: Chat, request: Request):
    local = request.client and request.client.host in LOCAL_HOSTS
    log(f"{'⌨️' if local else '📱'} Tú: {c.text}")
    reply = brain.ask(c.text)
    log(f"🤖 Cacharro: {reply}")
    if c.speak:
        threading.Thread(target=get_voice().say, args=(reply,), daemon=True).start()
    return {"reply": reply}


@app.post("/api/reset")
def reset():
    brain.reset()
    log("🧹 Conversación nueva")
    return {"ok": True}


# ---------- ajustes ----------
@app.put("/api/settings")
def put_settings(s: dict):
    cfg = store.load()
    if not s.get("gemini_api_key"):
        s.pop("gemini_api_key", None)   # vacío = mantener la clave guardada
    s.pop("gemini_key_hint", None)
    s.pop("app_token", None)            # la clave sólo se cambia con /api/remote/new-token
    cfg["settings"].update(s)
    store.save(cfg)
    return {"ok": True}


@app.post("/api/remote/new-token")
def new_token():
    cfg = store.load()
    cfg["settings"]["app_token"] = ""
    store.save(cfg)
    return {"token": store.load()["settings"]["app_token"]}


@app.get("/api/models")
def models():
    """Modelos de Gemini disponibles con tu API key (para el desplegable de Ajustes)."""
    try:
        client = brain.client(store.load()["settings"])
        out = [m.name.removeprefix("models/") for m in client.models.list()
               if "generateContent" in (m.supported_actions or []) and "gemini" in m.name
               and not any(x in m.name for x in ("embedding", "image", "tts", "audio", "live"))]
        return sorted(set(out), reverse=True)
    except Exception:
        return []


@app.put("/api/integrations/{iid}")
def put_integration(iid: str, body: dict):
    if iid not in REGISTRY:
        raise HTTPException(404)
    cfg = store.load()
    entry = cfg["integrations"].setdefault(iid, {"enabled": False, "config": {}})
    if "enabled" in body:
        entry["enabled"] = bool(body["enabled"])
    if "config" in body:
        entry["config"].update(body["config"])
    store.save(cfg)
    return entry


# ---------- cuentas de Google ----------
@app.post("/api/accounts")
def add_account():
    import google_accounts as ga
    if not ga.has_client():
        raise HTTPException(400, "Falta data/credentials.json. Sigue los pasos del README.")

    def run():
        try:
            log(f"✅ Cuenta conectada: {ga.add_account()}")
        except Exception as e:
            log(f"❌ No se pudo conectar la cuenta: {e}")
    threading.Thread(target=run, daemon=True).start()
    return {"ok": True, "msg": "Se ha abierto el navegador para autorizar la cuenta."}


@app.delete("/api/accounts/{email}")
def del_account(email: str):
    import google_accounts as ga
    ga.remove_account(email)
    log(f"🗑️ Cuenta quitada: {email}")
    return {"ok": True}


# ---------- apps personalizadas (webhooks y MCP) ----------
@app.post("/api/{kind}")
def add_custom(kind: str, item: dict):
    if kind not in ("webhooks", "mcp_servers"):
        raise HTTPException(404)
    if not item.get("name") or not item.get("url"):
        raise HTTPException(400, "Nombre y URL son obligatorios")
    cfg = store.load()
    cfg[kind] = [x for x in cfg[kind] if x["name"] != item["name"]] + [{**item, "enabled": True}]
    store.save(cfg)
    log(f"➕ App añadida: {item['name']}")
    return {"ok": True}


@app.delete("/api/{kind}/{name}")
def del_custom(kind: str, name: str):
    if kind not in ("webhooks", "mcp_servers"):
        raise HTTPException(404)
    cfg = store.load()
    cfg[kind] = [x for x in cfg[kind] if x["name"] != name]
    store.save(cfg)
    return {"ok": True}


# ---------- voz ----------
@app.post("/api/voice/{action}")
def voice_ctl(action: str):
    cfg = store.load()
    try:
        if action == "start":
            get_voice().start()
        else:
            get_voice().stop()
    except Exception as e:
        raise HTTPException(400, str(e))
    cfg["settings"]["voice_enabled"] = action == "start"
    store.save(cfg)
    return {"status": get_voice().status}


@app.on_event("startup")
def on_start():
    log("Cacharro arrancado en http://localhost:8765")
    if store.load()["settings"].get("voice_enabled"):
        try:
            get_voice().start()
        except Exception as e:
            log(f"⚠️ Voz no disponible: {e}")


BOUND_HOST = "127.0.0.1"

if __name__ == "__main__":
    if "--wait" in sys.argv:          # reinicio: esperar a que el proceso anterior suelte el puerto
        time.sleep(2)
    if "--no-browser" not in sys.argv:
        threading.Timer(1.5, lambda: webbrowser.open("http://localhost:8765")).start()
    BOUND_HOST = "0.0.0.0" if store.load()["settings"].get("remote_access") else "127.0.0.1"
    if BOUND_HOST == "0.0.0.0":
        log("🌐 Acceso remoto activado: otros aparatos pueden conectarse con la clave de la app")
    uvicorn.run(app, host=BOUND_HOST, port=8765, log_level="warning")
