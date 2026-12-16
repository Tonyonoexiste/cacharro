"""Cacharro: the small API the Cacharro Android app talks to.

GET  /api/ping           -> {"ok": true, "name": "Cacharro"}
POST /api/chat {"text"}  -> {"reply": "..."}

From another device the request needs the phone key (X-Cacharro-Token or
X-Ultron-Phone); phone_link.guard_middleware checks it before this runs, and
it also checks the caller's real IP, so a spoofed Host header is not enough.
On this PC, a browser page from another site can't drive it: a foreign Origin
is refused and the body must be JSON (which forces a CORS preflight).
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)
router = APIRouter()

IDLE_RESET_S = 600  # a new conversation after 10 minutes of silence
_HISTORY: list[dict[str, Any]] = []
_LAST = {"at": 0.0}
_LOCK = threading.Lock()


class _Chat(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)


def _guard(request: Request, json_body: bool = False) -> None:
    from ultron.server.ultron_brain import _ALLOWED_ORIGINS

    origin = request.headers.get("origin")
    if origin is not None and origin not in _ALLOWED_ORIGINS:
        raise HTTPException(status_code=403, detail="Origin not allowed")
    if json_body and not request.headers.get("content-type", "").lower().startswith(
        "application/json"
    ):
        raise HTTPException(status_code=415, detail="JSON required")


@router.get("/api/ping")
def ping(request: Request) -> dict[str, Any]:
    _guard(request)
    return {"ok": True, "name": "Cacharro"}


@router.post("/api/chat")
def chat(req: _Chat, request: Request) -> dict[str, str]:
    _guard(request, json_body=True)
    from ultron.server import assistant_tools
    from ultron.server.ultron_brain import reply

    with _LOCK:  # one phone request at a time keeps the history in order
        if time.time() - _LAST["at"] > IDLE_RESET_S:
            _HISTORY.clear()
        _HISTORY.append({"role": "user", "content": req.text.strip()})
        try:
            text, _pending = reply("movil", _HISTORY[-12:])
        except Exception:
            logger.exception("Cacharro phone request failed")
            _HISTORY.pop()
            return {"reply": "Perdona, ahora mismo no consigo pensar. Inténtalo otra vez."}
        text = (text or "").strip() or "Hecho."
        _HISTORY.append({"role": "assistant", "content": text})
        _LAST["at"] = time.time()
    assistant_tools.remember_said(text)
    logger.info("📱 %s -> %s", req.text[:80], text[:80])
    return {"reply": text}
