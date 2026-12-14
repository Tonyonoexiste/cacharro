# Cacharro 🤖 — tu Jarvis personal

Di **"hey cacharro, ¿tengo correos nuevos?"** y te contesta en voz alta.
Se controla desde un panel web (http://localhost:8765) donde añades tus cuentas de Gmail y las apps a las que se conecta.

## Cómo funciona

```
micrófono ─► Vosk (offline, español) ─► detecta "hey cacharro"
                                          │
                                          ▼
                       Gemini (cerebro) + herramientas de las apps activas
                       ├─ Gmail (varias cuentas): buscar, leer, borradores, enviar*
                       ├─ Google Calendar: ver y crear eventos
                       ├─ Ordenador: hora, abrir webs y programas
                       ├─ Búsqueda web
                       ├─ Webhooks: Home Assistant, IFTTT, Zapier, n8n...
                       └─ Servidores MCP: Notion, GitHub, Slack... (cualquiera con MCP)
                                          │
                                          ▼
                              voz de Windows (Helena, español)
```
\* El envío de correos viene desactivado; se activa en el panel y Cacharro siempre pide confirmación antes de enviar.

## Puesta en marcha

1. **Python 3.12 o 3.13** instalado.
2. **API key de Gemini**: créala gratis en https://aistudio.google.com/apikey.
   Pégala en el panel (*Ajustes → API key de Gemini*) o ponla en la variable de entorno `GEMINI_API_KEY`.
   El modelo por defecto es `gemini-flash-latest` (siempre el Flash más nuevo); en Ajustes puedes elegir otro.
3. **Cliente OAuth de Google** (para Gmail y Calendar, se hace una sola vez):
   1. Entra en https://console.cloud.google.com y crea un proyecto ("Cacharro").
   2. *APIs y servicios → Biblioteca*: activa **Gmail API** y **Google Calendar API**.
   3. *Pantalla de consentimiento OAuth*: tipo **Externo**, y en *Usuarios de prueba* añade cada Gmail que quieras conectar.
   4. *Credenciales → Crear credenciales → ID de cliente OAuth → Aplicación de escritorio*.
   5. Descarga el JSON y guárdalo como `data/credentials.json`.
4. Doble clic en **`iniciar.bat`**. La primera vez instala todo y descarga el modelo de voz en español (~40 MB). Se abre el panel.
5. En el panel: **+ Añadir cuenta de Gmail** (repite por cada cuenta) y **Activar escucha**.

## Ejemplos

- "Hey cacharro, ¿tengo correos sin leer en la cuenta del trabajo?"
- "Oye cacharro, resúmeme el último correo de Amazon."
- "Hey cacharro, contesta a Ana que el jueves me va bien" (crea un borrador)
- "Hey cacharro, ¿qué tengo mañana en el calendario?"
- "Hey cacharro, abre Spotify." / "¿Qué tiempo hace en Madrid?"

## Añadir apps

- **Webhook** (sin programar): nombre, descripción de qué hace y URL. Cacharro le hace POST con `{"mensaje": "...", "datos": {...}}`.
  Ideal para Home Assistant (luces, enchufes), IFTTT, Zapier, Make, n8n o un script tuyo.
- **Servidor MCP**: URL https de un servidor MCP remoto (y token si lo pide). Cacharro descubre solo sus herramientas.
- **En código**: crea una clase en `integrations.py` con `tools()` y `run()` y añádela a `REGISTRY`.

## Archivos

| Archivo | Qué hace |
|---|---|
| `server.py` | Servidor y API del panel |
| `static/index.html` | El panel de control |
| `brain.py` | Conversación con Gemini y uso de herramientas |
| `mcp_bridge.py` | Conexión con servidores MCP |
| `integrations.py` | Apps: Ordenador, Gmail, Calendar, Web, webhooks |
| `google_accounts.py` | Varias cuentas de Google con OAuth |
| `voice.py` | Palabra de activación, escucha y voz |
| `data/` | Tu configuración, API key y tokens (privado: no lo compartas) |

## Portátil siempre encendido + app Android

1. **En el portátil viejo** (Windows 10/11): copia la carpeta `cacharro`, instala Python y haz doble clic en
   **`instalar_portatil.bat`**. Hace todo esto:
   - instala lo necesario y el modelo de voz,
   - activa el acceso desde el móvil (con clave),
   - hace que Cacharro arranque solo y oculto al encender el portátil,
   - evita que el portátil se duerma enchufado o al cerrar la tapa.
   Luego abre http://localhost:8765 en el portátil, pon tu API key de Gemini y conecta tus Gmail.
   En *App del móvil y acceso remoto* verás la **dirección** y la **clave** para el móvil.
2. **Fuera de casa**: instala [Tailscale](https://tailscale.com/download) en el portátil y en el móvil con la misma cuenta.
   El panel mostrará una dirección `http://100.x.x.x:8765` que funciona desde cualquier sitio, cifrada y sólo para tus aparatos.
   No abras el puerto 8765 en el router: Cacharro tiene acceso a tu correo.
3. **En el móvil Android**: pasa `Cacharro.apk` al móvil (está en la carpeta *Asistente Cacharro*), ábrelo y permite "instalar apps de origen desconocido", pon la dirección y la clave,
   pulsa *Que Android no la cierre (batería)* y activa *Escucha siempre activa*.
   - Di **"hey cacharro, …"** con la pantalla apagada: el móvil reconoce la frase sin internet y sólo manda la orden al portátil.
   - El botón 🎤 usa el dictado de Google (más preciso para órdenes largas).
   - Tras reiniciar el móvil, abre la app una vez para que vuelva a escuchar (Android no deja activar el micrófono solo al arrancar).

Para parar Cacharro en el portátil: Administrador de tareas → `pythonw.exe`. Para quitar el arranque automático: borra
`Cacharro` de la carpeta `shell:startup`. El registro está en `data/cacharro.log`.

## Ideas para seguir

- Voz más natural: cambiar `pyttsx3` por `edge-tts` o ElevenLabs.
- Palabra de activación más precisa: entrenar un modelo propio "hey cacharro" con openWakeWord.
- Respuestas que llegan solas al móvil ("te ha llegado un correo de…").
