"""Integraciones ("apps") de Cacharro.

Cada integración aporta herramientas que Gemini puede usar. Para añadir una nueva
app en código: crea una clase con id/name/description, tools() y run(), y añádela a REGISTRY.
Sin tocar código, el usuario puede añadir apps desde el panel como Webhook o Servidor MCP.
"""
import base64
import datetime as dt
import json
import os
import re
import subprocess
import sys
import urllib.request
import webbrowser
from email.mime.text import MIMEText


def _tool(name, description, props=None, required=None):
    return {
        "name": name,
        "description": description,
        "input_schema": {"type": "object", "properties": props or {}, "required": required or []},
    }


ACCOUNT_PROP = {"type": "string", "description": "Email (o parte) de la cuenta. 'todas' para todas las cuentas."}


class Sistema:
    id, name = "sistema", "Ordenador"
    description = "Hora y fecha, abrir webs y abrir programas del PC."

    def tools(self, cfg):
        return [
            _tool("fecha_hora", "Devuelve la fecha y hora actuales del PC."),
            _tool("abrir_url", "Abre una web en el navegador.", {"url": {"type": "string"}}, ["url"]),
            _tool("abrir_programa", "Abre un programa del PC por su nombre (ej. 'notepad', 'spotify', 'calc').",
                  {"nombre": {"type": "string"}}, ["nombre"]),
        ]

    def run(self, name, args, cfg):
        if name == "fecha_hora":
            d = dt.datetime.now()
            dias = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
            return f"{dias[d.weekday()]} {d:%d/%m/%Y %H:%M}"
        if name == "abrir_url":
            url = args["url"]
            if not re.match(r"^https?://", url):
                url = "https://" + url
            webbrowser.open(url)
            return f"Abierto {url}"
        if name == "abrir_programa":
            prog = args["nombre"]
            if sys.platform == "win32":
                subprocess.Popen(["cmd", "/c", "start", "", prog], shell=False)
            else:
                subprocess.Popen([prog])
            return f"Intentando abrir {prog}"


class Gmail:
    id, name = "gmail", "Gmail"
    description = "Leer, buscar y redactar correos en todas tus cuentas de Gmail."

    def tools(self, cfg):
        t = [
            _tool("gmail_cuentas", "Lista las cuentas de Gmail conectadas."),
            _tool("gmail_buscar",
                  "Busca correos con la sintaxis de búsqueda de Gmail (ej. 'is:unread', 'from:ana newer_than:2d'). "
                  "Devuelve id, remitente, asunto, fecha y extracto.",
                  {"query": {"type": "string"}, "cuenta": ACCOUNT_PROP,
                   "max": {"type": "integer", "description": "Máximo por cuenta (por defecto 10)"}},
                  ["query"]),
            _tool("gmail_leer", "Lee el texto completo de un correo.",
                  {"cuenta": {"type": "string"}, "id": {"type": "string"}}, ["cuenta", "id"]),
            _tool("gmail_borrador", "Crea un borrador (no lo envía).",
                  {"cuenta": {"type": "string"}, "para": {"type": "string"},
                   "asunto": {"type": "string"}, "cuerpo": {"type": "string"}},
                  ["cuenta", "para", "asunto", "cuerpo"]),
            _tool("gmail_marcar_leido", "Marca un correo como leído.",
                  {"cuenta": {"type": "string"}, "id": {"type": "string"}}, ["cuenta", "id"]),
        ]
        if cfg.get("allow_send"):
            t.append(_tool("gmail_enviar",
                           "Envía un correo. Antes de usarla, lee al usuario destinatario, asunto y cuerpo "
                           "y pide confirmación explícita.",
                           {"cuenta": {"type": "string"}, "para": {"type": "string"},
                            "asunto": {"type": "string"}, "cuerpo": {"type": "string"}},
                           ["cuenta", "para", "asunto", "cuerpo"]))
        return t

    def run(self, name, args, cfg):
        import google_accounts as ga
        if name == "gmail_cuentas":
            return ga.list_accounts()
        if name == "gmail_buscar":
            out = []
            for acc in ga.resolve(args.get("cuenta")):
                svc = ga.service("gmail", "v1", acc)
                res = svc.users().messages().list(userId="me", q=args["query"],
                                                  maxResults=args.get("max") or 10).execute()
                for m in res.get("messages", []):
                    msg = svc.users().messages().get(userId="me", id=m["id"], format="metadata",
                                                     metadataHeaders=["From", "Subject", "Date"]).execute()
                    h = {x["name"]: x["value"] for x in msg["payload"].get("headers", [])}
                    out.append({"cuenta": acc, "id": m["id"], "de": h.get("From"), "asunto": h.get("Subject"),
                                "fecha": h.get("Date"), "extracto": msg.get("snippet")})
            return out or "No hay correos que coincidan."
        if name == "gmail_leer":
            acc = ga.resolve(args["cuenta"])[0]
            msg = ga.service("gmail", "v1", acc).users().messages().get(userId="me", id=args["id"],
                                                                         format="full").execute()
            h = {x["name"]: x["value"] for x in msg["payload"].get("headers", [])}
            return {"de": h.get("From"), "asunto": h.get("Subject"), "fecha": h.get("Date"),
                    "texto": _body(msg["payload"])[:8000]}
        if name in ("gmail_borrador", "gmail_enviar"):
            acc = ga.resolve(args["cuenta"])[0]
            mime = MIMEText(args["cuerpo"], "plain", "utf-8")
            mime["to"], mime["subject"] = args["para"], args["asunto"]
            raw = base64.urlsafe_b64encode(mime.as_bytes()).decode()
            users = ga.service("gmail", "v1", acc).users()
            if name == "gmail_borrador":
                users.drafts().create(userId="me", body={"message": {"raw": raw}}).execute()
                return f"Borrador creado en {acc}"
            if not cfg.get("allow_send"):
                return "El envío está desactivado en el panel."
            users.messages().send(userId="me", body={"raw": raw}).execute()
            return f"Correo enviado desde {acc} a {args['para']}"
        if name == "gmail_marcar_leido":
            acc = ga.resolve(args["cuenta"])[0]
            ga.service("gmail", "v1", acc).users().messages().modify(
                userId="me", id=args["id"], body={"removeLabelIds": ["UNREAD"]}).execute()
            return "Marcado como leído"


def _body(payload):
    if payload.get("mimeType") == "text/plain" and payload.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8", "ignore")
    for part in payload.get("parts", []) or []:
        txt = _body(part)
        if txt:
            return txt
    if payload.get("body", {}).get("data"):  # sólo HTML: quitar etiquetas
        html = base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8", "ignore")
        return re.sub(r"<[^>]+>", " ", html)
    return ""


class Calendar:
    id, name = "calendar", "Google Calendar"
    description = "Ver y crear eventos en los calendarios de tus cuentas de Google."

    def tools(self, cfg):
        return [
            _tool("calendario_ver", "Lista los próximos eventos.",
                  {"cuenta": ACCOUNT_PROP, "dias": {"type": "integer", "description": "Días hacia delante (def. 1)"}}),
            _tool("calendario_crear", "Crea un evento. Fechas en ISO 8601 con zona horaria, ej. 2026-12-16T10:00:00+01:00.",
                  {"cuenta": {"type": "string"}, "titulo": {"type": "string"}, "inicio": {"type": "string"},
                   "fin": {"type": "string"}, "descripcion": {"type": "string"}},
                  ["cuenta", "titulo", "inicio", "fin"]),
        ]

    def run(self, name, args, cfg):
        import google_accounts as ga
        if name == "calendario_ver":
            now = dt.datetime.now(dt.timezone.utc)
            end = now + dt.timedelta(days=args.get("dias") or 1)
            out = []
            for acc in ga.resolve(args.get("cuenta")):
                items = ga.service("calendar", "v3", acc).events().list(
                    calendarId="primary", timeMin=now.isoformat(), timeMax=end.isoformat(),
                    singleEvents=True, orderBy="startTime").execute().get("items", [])
                for e in items:
                    out.append({"cuenta": acc, "titulo": e.get("summary"),
                                "inicio": e["start"].get("dateTime", e["start"].get("date"))})
            return out or "No hay eventos."
        if name == "calendario_crear":
            acc = ga.resolve(args["cuenta"])[0]
            ev = {"summary": args["titulo"], "description": args.get("descripcion", ""),
                  "start": {"dateTime": args["inicio"]}, "end": {"dateTime": args["fin"]}}
            ga.service("calendar", "v3", acc).events().insert(calendarId="primary", body=ev).execute()
            return f"Evento '{args['titulo']}' creado en {acc}"


class Web:
    id, name = "web", "Búsqueda web"
    description = "Busca información actual en internet (tiempo, noticias, resultados...)."

    def tools(self, cfg):
        # La ejecuta brain.py con la Búsqueda de Google integrada en Gemini
        return [_tool("buscar_en_internet", "Busca información actual en internet (tiempo, noticias, horarios, precios...).",
                      {"consulta": {"type": "string"}}, ["consulta"])]

    def run(self, name, args, cfg):
        raise NotImplementedError("La búsqueda la hace brain.py")


REGISTRY = {c.id: c() for c in (Sistema, Gmail, Calendar, Web)}


# ---------- Webhooks: apps añadidas por el usuario sin programar ----------

def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9_]", "_", text.lower())[:40].strip("_") or "app"


def webhook_tool(w):
    return _tool(f"app_{slug(w['name'])}",
                 f"App '{w['name']}': {w.get('description', '')}. Envía una petición a la app.",
                 {"mensaje": {"type": "string", "description": "Qué quieres pedirle o enviarle a la app"},
                  "datos": {"type": "object", "description": "Datos extra en JSON (opcional)"}},
                 ["mensaje"])


def run_webhook(w, args):
    body = json.dumps(args).encode()
    headers = {"Content-Type": "application/json", **(w.get("headers") or {})}
    req = urllib.request.Request(w["url"], data=body if w.get("method", "POST") != "GET" else None,
                                 headers=headers, method=w.get("method", "POST"))
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read(4000).decode("utf-8", "ignore") or f"OK ({r.status})"
