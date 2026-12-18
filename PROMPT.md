# Prompt para reconstruir Cacharro desde cero

Copia todo lo que hay debajo de la línea en un chat nuevo con una IA que pueda escribir y ejecutar código (por ejemplo, Claude Code).

---

Quiero que construyas **Cacharro**, mi asistente personal por voz al estilo Jarvis de Iron Man, pero que funcione como el asistente de Google: yo digo **"hey cacharro, haz tal cosa"** y lo hace y me contesta en voz alta. Todo en **español de España**. Construye el proyecto completo, pruébalo y explícame cómo instalarlo. Si tienes que elegir entre opciones, recomiéndame una en vez de darme una lista.

## Lo que tiene que hacer

### 1. Cerebro con Gemini
- El "cerebro" es la API de **Google Gemini** con una **API key** (gratuita, de https://aistudio.google.com/apikey). Usa el SDK oficial `google-genai` de Python.
- La API key se pega en el panel de control (y también vale la variable `GEMINI_API_KEY`). Nunca se muestra entera en el panel, solo los 4 últimos caracteres; si dejo el campo vacío al guardar, se mantiene la que había.
- Modelo por defecto: el alias `gemini-flash-latest` (siempre el Flash más nuevo). En Ajustes debe haber un desplegable que además cargue los modelos reales disponibles con mi clave.
- Nivel de razonamiento ajustable (mínimo / bajo / medio / alto); por defecto bajo, para que responda rápido por voz.
- Usa llamadas a funciones (function calling) con un bucle manual: Gemini pide una herramienta, se ejecuta, se le devuelve el resultado, y así hasta que contesta. Guarda la respuesta del modelo tal cual en el historial (conserva las firmas de razonamiento que Gemini exige).
- Personalidad: se llama Cacharro, habla en español de España, con humor cercano y va al grano. Como las respuestas se leen en voz alta: frases cortas, sin markdown, sin listas largas, sin emojis. Nunca envía un correo ni hace nada irreversible sin pedirme confirmación.
- La conversación se reinicia sola tras 10 minutos sin hablar.
- Errores claros en español: sin clave, clave no válida, límite de uso, modelo inexistente, sin internet.

### 2. Gmail con varias cuentas (y Google Calendar)
- Puedo **añadir varias cuentas de Gmail** desde el panel con un botón: abre el navegador para autorizar (OAuth de Google, cliente de tipo "Aplicación de escritorio" guardado en `data/credentials.json`). Cada cuenta guarda su token aparte.
- Herramientas: listar cuentas, buscar correos con la sintaxis de Gmail (en una cuenta o en todas), leer un correo, crear borradores, marcar como leído y **enviar** (el envío viene desactivado y se activa con un interruptor en el panel; aun así siempre pide confirmación).
- Google Calendar con las mismas cuentas: ver próximos eventos y crear eventos.
- Explícame paso a paso cómo crear el cliente OAuth en Google Cloud Console (activar Gmail API y Calendar API, pantalla de consentimiento externa con mis Gmail como usuarios de prueba).

### 3. Más apps conectadas, añadibles desde el panel
- Integraciones incluidas, cada una con interruptor on/off: **Ordenador** (fecha y hora, abrir webs, abrir programas), **Gmail**, **Google Calendar** y **Búsqueda web** (con la Búsqueda de Google integrada en Gemini).
- Desde el panel puedo **añadir apps nuevas sin programar**:
  - **Webhook**: nombre, descripción y URL; Cacharro le hace POST con `{"mensaje", "datos"}` (sirve para Home Assistant, IFTTT, Zapier, n8n...).
  - **Servidor MCP remoto**: URL y token opcional; Cacharro descubre solo sus herramientas y las usa.
- Que sea fácil añadir integraciones nuevas en código (una clase con `tools()` y `run()` en un registro).

### 4. Voz en el ordenador
- Escucha continua **sin enviar audio a internet**, con **Vosk** y el modelo pequeño de español (`vosk-model-small-es`), descargado por un script.
- Detecta "hey cacharro", "oye cacharro" o "cacharro" (configurable en el panel), tolerando errores típicos de transcripción ("cacharo", "kacharro"). Funciona de dos formas: todo seguido ("hey cacharro, abre Spotify") o en dos pasos ("oye cacharro" → "¿Sí?" → la orden en los 8 segundos siguientes).
- Contesta en voz alta con la voz española de Windows (pyttsx3, voz Helena) y no se escucha a sí mismo mientras habla.

### 5. Panel de control (aplicación web local)
- Servidor **FastAPI** en `http://localhost:8765` con un panel en una sola página HTML, estilo HUD oscuro de Iron Man (cian y naranja), con un "orbe" que muestra el estado (apagado, escuchando, pensando, hablando).
- Secciones: conversación (registro en vivo + escribirle órdenes + botón "Nueva conversación"), cuentas de Google, apps conectadas, añadir app, app del móvil y acceso remoto, ajustes (nombre, palabras de activación, API key, modelo, razonamiento, responder en voz alta).
- Botón para activar o desactivar la escucha.
- Un `iniciar.bat` que la primera vez crea el entorno, instala dependencias y descarga el modelo de voz, y luego abre el panel. Un acceso directo **Cacharro** en mi escritorio que lo arranque.

### 6. Portátil viejo siempre encendido (Windows 10/11)
- Cacharro vivirá en un **portátil antiguo con Windows** que estará siempre encendido y hará de servidor.
- Un instalador `instalar_portatil.bat` (que llama a un `.ps1` guardado en UTF-8 con BOM para que se vean bien las tildes) que: instala todo, activa el acceso remoto, crea el **arranque automático oculto** al encender (acceso directo en la carpeta de Inicio que lanza `pythonw` con un `.vbs`, sin ventana), configura energía para que **no se duerma enchufado ni al cerrar la tapa**, crea la regla del cortafuegos para el puerto 8765 y deja Cacharro funcionando. Sin consola, el registro va a `data/cacharro.log`.

### 7. Acceso desde otros aparatos, de forma segura
- El servidor solo escucha en la red si activo "acceso remoto" en el panel (y hay un botón para reiniciarlo y aplicar el cambio).
- Desde el propio ordenador no pide nada; **desde cualquier otro aparato exige una clave** de 12 caracteres generada sola (sin letras confusas como l/1 u o/0), que se puede regenerar desde el panel y que no se puede cambiar desde fuera. Se manda en la cabecera `X-Cacharro-Token`, en una cookie o con `?t=CLAVE` en la URL (página de entrada sencilla si no hay clave).
- El panel muestra la dirección para el móvil: la de **Tailscale** (para usarlo fuera de casa, privado y cifrado) y las de la wifi de casa. Nunca abrir el puerto en el router, porque Cacharro tiene acceso a mi correo.

### 8. App Android que escucha como el asistente de Google
- Mi móvil es **Android**. Quiero una app nativa (Kotlin, sin AndroidX, solo Vosk como dependencia) que **escuche "hey cacharro" siempre, también con la pantalla apagada**, en un servicio en primer plano con notificación fija y botón "Dejar de escuchar".
- Reconoce la frase en el propio móvil con Vosk (descarga el modelo en español de unos 40 MB la primera vez); solo cuando oye "cacharro" manda la orden al portátil, pita para confirmar, y lee la respuesta en voz alta con la voz de Android. Pausa el micrófono mientras piensa y habla.
- Pantalla principal con el mismo estilo que el panel: estado, interruptor "Escucha siempre activa", conversación, cuadro para escribir, botón 🎤 que usa el dictado de Google (más preciso) y ajustes de conexión (dirección del portátil y clave, con "Guardar y probar conexión") y botón para que Android no la cierre por batería.
- También se puede abrir con el gesto de asistente del móvil.
- **Compila el APK** (JDK 17, Android SDK 35, Gradle con wrapper), firmado con la clave de depuración para instalarlo sin Play Store, y déjamelo como `Cacharro.apk`.
- Limitación a explicarme: tras reiniciar el móvil hay que abrir la app una vez (Android no deja activar el micrófono solo al arrancar).

### 9. Entregables
- Código completo en dos carpetas: `cacharro-ligero` (servidor, panel, voz) y `cacharro-android` (app).
- `Cacharro.apk` compilado y un ZIP de instalación (carpeta `cacharro` + APK + instrucciones), sin incluir nunca `data/` (API key, tokens de Gmail).
- Un README en español con: cómo funciona, puesta en marcha paso a paso (API key de Gemini, cliente OAuth de Google, iniciar.bat), instalación en el portátil, Tailscale, instalación del APK, ejemplos de órdenes y cómo añadir apps.
- Prueba todo lo que puedas sin mis credenciales (que el servidor arranque, que rechace sin clave, la detección de "hey cacharro", el bucle de herramientas con una respuesta simulada de Gemini, que el APK compila) y dime claramente qué no has podido probar.

### 10. Versión completa basada en OpenUltron (carpeta `cacharro-pc`)
Además, combina el proyecto https://github.com/codeWithNitish01/OpenUltron (Apache-2.0) con Cacharro, **usando OpenUltron como base** pero haciendo que funcione y se comporte como Cacharro:
- Copia OpenUltron en `cacharro-pc/` (sin su carpeta `.git`, sin `.github` y sin el binario de Ollama para Mac de 77 MB). Conserva `LICENSE` y `NOTICE` y dale créditos en el README. El paquete interno puede seguir llamándose `ultron`.
- **Palabra de activación "cacharro"** en lugar de "Ultron": cambia los modelos Whisper `tiny.en`/`base.en` por los multilingües `tiny`/`base`, con `language="es"`, `hotwords="Cacharro"` y una expresión regular con las formas en que Whisper escribe "cacharro" (cacharo, kacharro, cachorro...) y los saludos "oye", "hey", "hoy", "ey". Frases de parar ("para", "cállate", "basta") y alucinaciones típicas de Whisper en español ("Gracias.", "Subtítulos...") traducidas.
- **Gemini como cerebro por defecto** usando el proveedor `gemini` que ya trae OpenUltron (endpoint compatible con OpenAI de Google, modelo `gemini-flash-lite-latest` sin razonamiento para responder en ~1 s, con `gemini-3.5-flash-lite` de reserva si da 503/429; hay que devolver la `thought_signature` de cada llamada a herramienta), sin necesitar OmniRoute ni Ollama; si Gemini falla y no hay Ollama, mensaje claro en español (sin clave / clave mala o sin internet).
- **Todo en español**: personalidad de Cacharro en el prompt del sistema (responder siempre en español de España, frases cortas para voz), voz `es-ES-AlvaroNeural` con efecto robótico suave, menú de la bandeja y avisos en español, y **órdenes instantáneas en español** sin gastar Gemini: hora, fecha, volumen (subir, bajar, poner al N), silencio, pausa, siguiente/anterior, brillo, bloquear el PC, qué hay en pantalla, aprender/olvidar mi voz y abrir apps (con nombres de apps de Windows en español: calculadora, bloc de notas...). Confirmaciones de borradores con "sí", "vale", "envíalo" / "no", "cancela".
- **App Android de Cacharro compatible**: añade `/api/ping` y `/api/chat` (`{"text"}` → `{"reply"}`) al servidor de OpenUltron, en el puerto 8765, usando como clave la "phone key" de OpenUltron (cabecera `X-Cacharro-Token`). El servidor escucha en la red para el móvil, así que el guardián debe mirar **la IP real del cliente** además de la cabecera Host (si no, cualquiera de la wifi entraría con `Host: localhost`). Sin clave desde la red: 401. Desde el propio PC, rechaza webs de otros orígenes y exige JSON. En la bandeja, opción "Conectar el móvil (dirección y clave)".
- **Siempre encendido**: instalador `instalar_cacharro.bat` + `.ps1` (UTF-8 con BOM) que busca Python 3.11–3.13, crea el entorno de Python en `%USERPROFILE%\.openjarvis\venv` (fuera de OneDrive), instala `.[server,desktop,ultron-desktop,browser]` más comtypes, scipy y onnxruntime, pide la clave de Gemini y la guarda en `%USERPROFILE%\.openjarvis\cloud-keys.env`, lo arranca con Windows, evita que el portátil se duerma, abre el puerto 8765 solo en redes privadas, crea un acceso directo en el escritorio y muestra la clave del móvil. La ventana del orbe (HUD) solo si hay Node.js.
- Pruébalo con Whisper de verdad: genera "Oye cacharro, ¿qué hora es?" con una voz española de edge-tts y comprueba que se activa, y que una frase normal no lo activa.

### Ideas para más adelante (no hace falta hacerlas ya)
- Voz más natural (edge-tts o ElevenLabs).
- Palabra de activación entrenada a medida con openWakeWord.
- Avisos que llegan solos al móvil ("te ha llegado un correo de...").
