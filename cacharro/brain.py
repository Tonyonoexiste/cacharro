"""El cerebro de Cacharro: Gemini + herramientas de las integraciones activas."""
import json
import os
import re
import threading
import time
import traceback

from google import genai
from google.genai import errors, types

import mcp_bridge
import store
from integrations import REGISTRY, run_webhook, webhook_tool

SYSTEM = """Eres Cacharro, un asistente personal estilo Jarvis que vive en el ordenador de {user}.
Hablas en español de España, con un toque de humor cercano, y vas al grano.
Tus respuestas se leen en voz alta: frases cortas, sin markdown, sin listas largas, sin emojis
y sin URLs salvo que te las pidan. Resume en lugar de leer correos enteros.
Usa las herramientas para actuar; no inventes datos de correos, eventos o apps.
Nunca envíes un correo ni hagas algo irreversible sin que el usuario lo confirme antes.
Cuentas de Google conectadas: {accounts}.
Apps activas: {apps}."""

IDLE_RESET_S = 600  # tras 10 min sin hablar, conversación nueva
MAX_STEPS = 12      # tope de vueltas herramienta -> modelo


def _fn_name(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]", "_", text)[:60]


class Brain:
    def __init__(self, log):
        self.log = log
        self.history: list[types.Content] = []
        self.last = 0.0
        self.lock = threading.Lock()
        self._client = None
        self._client_key = None

    def reset(self):
        self.history = []

    def client(self, settings) -> genai.Client:
        key = settings.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not key:
            raise PermissionError("missing key")
        if key != self._client_key:
            self._client, self._client_key = genai.Client(api_key=key), key
        return self._client

    # ---------- herramientas ----------
    def _build(self, cfg):
        decls, handlers = [], {}

        def add(tool, handler):
            name = _fn_name(tool["name"])
            schema = tool.get("input_schema") or {}
            d = types.FunctionDeclaration(name=name, description=tool.get("description", "")[:1000])
            if schema.get("properties"):
                d.parameters_json_schema = schema
            decls.append(d)
            handlers[name] = handler

        for iid, entry in cfg["integrations"].items():
            integ = REGISTRY.get(iid)
            if not integ or not entry.get("enabled"):
                continue
            conf = entry.get("config", {})
            for t in integ.tools(conf):
                if iid == "web":
                    add(t, ("websearch", None, None))
                else:
                    add(t, ("integration", integ, conf))
        for w in cfg["webhooks"]:
            if w.get("enabled", True):
                add(webhook_tool(w), ("webhook", w, None))
        for s in cfg["mcp_servers"]:
            if not s.get("enabled", True):
                continue
            try:
                for t in mcp_bridge.list_tools(s):
                    add({**t, "name": f"mcp_{s['name']}_{t['name']}",
                         "description": f"[{s['name']}] {t['description']}"}, ("mcp", s, t["name"]))
            except Exception as e:
                self.log(f"⚠️ No pude conectar con el servidor MCP '{s['name']}': {e}")
        return decls, handlers

    def _web_search(self, query, settings):
        resp = self.client(settings).models.generate_content(
            model=settings["gemini_model"], contents=query,
            config=types.GenerateContentConfig(
                tools=[types.Tool(google_search=types.GoogleSearch())],
                system_instruction="Responde en español con los datos clave, en pocas frases."))
        return resp.text or "Sin resultados."

    # ---------- conversación ----------
    def ask(self, text: str) -> str:
        with self.lock:
            try:
                return self._ask(text)
            except PermissionError:
                self.reset()
                return "No tengo API key de Gemini. Pégala en Ajustes del panel o define GEMINI_API_KEY."
            except errors.ClientError as e:
                self.reset()
                if e.code in (400, 401, 403) and "key" in str(e).lower():
                    return "La API key de Gemini no es válida. Revísala en Ajustes."
                if e.code == 429:
                    return "He superado el límite de uso de Gemini. Espera un poco y repítemelo."
                if e.code == 404:
                    return "Ese modelo de Gemini no existe. Elige otro en Ajustes."
                return f"Error de Gemini: {e.code} {e.message}"
            except errors.ServerError:
                self.reset()
                return "Los servidores de Gemini fallan ahora mismo. Inténtalo en un momento."
            except Exception as e:
                traceback.print_exc()
                self.reset()
                return f"Algo ha fallado: {type(e).__name__}. Mira la consola para más detalle."

    def _ask(self, text):
        cfg = store.load()
        s = cfg["settings"]
        client = self.client(s)
        if time.time() - self.last > IDLE_RESET_S:
            self.reset()
        self.last = time.time()

        try:
            import google_accounts as ga
            accounts = ", ".join(ga.list_accounts()) or "ninguna"
        except Exception:
            accounts = "ninguna"
        decls, handlers = self._build(cfg)
        apps = [REGISTRY[i].name for i, e in cfg["integrations"].items() if e.get("enabled") and i in REGISTRY]
        apps += [w["name"] for w in cfg["webhooks"]] + [m["name"] for m in cfg["mcp_servers"]]

        config = types.GenerateContentConfig(
            system_instruction=SYSTEM.format(user=s.get("user_name") or "su dueño", accounts=accounts,
                                             apps=", ".join(apps)),
            tools=[types.Tool(function_declarations=decls)] if decls else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            thinking_config=types.ThinkingConfig(thinking_level=s.get("effort", "low")),
        )

        start_len = len(self.history)
        self.history.append(types.Content(role="user", parts=[types.Part(text=text)]))
        try:
            for _ in range(MAX_STEPS):
                try:
                    resp = client.models.generate_content(model=s["gemini_model"], contents=self.history, config=config)
                except errors.ClientError as e:
                    # Modelos antiguos no aceptan thinking_level: reintentar sin él
                    if e.code == 400 and "think" in str(e).lower() and config.thinking_config:
                        config.thinking_config = None
                        continue
                    raise

                cand = resp.candidates[0] if resp.candidates else None
                if not cand or not cand.content or not cand.content.parts:
                    reason = cand.finish_reason if cand else getattr(resp.prompt_feedback, "block_reason", "")
                    self.history = self.history[:start_len]
                    return "Eso no puedo hacerlo." if "SAFETY" in str(reason) or "BLOCK" in str(reason) else "No tengo respuesta para eso."

                # Guardar la respuesta tal cual (conserva las firmas de razonamiento que Gemini exige)
                self.history.append(cand.content)
                calls = [p.function_call for p in cand.content.parts if p.function_call]
                if not calls:
                    return " ".join(p.text for p in cand.content.parts if p.text and not p.thought).strip() or "Hecho."

                parts = []
                for fc in calls:
                    args = dict(fc.args or {})
                    self.log(f"🔧 {fc.name} {json.dumps(args, ensure_ascii=False)[:200]}")
                    try:
                        kind, a, b = handlers[fc.name]
                        if kind == "integration":
                            out = a.run(fc.name, args, b)
                        elif kind == "webhook":
                            out = run_webhook(a, args)
                        elif kind == "mcp":
                            out = mcp_bridge.call_tool(a, b, args)
                        else:
                            out = self._web_search(args.get("consulta", ""), s)
                        result = {"result": out}
                    except Exception as e:
                        traceback.print_exc()
                        result = {"error": f"{type(e).__name__}: {e}"}
                    parts.append(types.Part(function_response=types.FunctionResponse(
                        id=fc.id, name=fc.name, response=json.loads(json.dumps(result, default=str)))))
                self.history.append(types.Content(role="user", parts=parts))
            return "Me he liado con demasiados pasos. ¿Me lo pides de otra forma?"
        except Exception:
            self.history = self.history[:start_len]
            raise
