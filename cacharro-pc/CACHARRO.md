# Cacharro (versión completa) 🤖

Esta carpeta es **OpenUltron** convertido en **Cacharro**: le dices **"oye cacharro, ¿qué hora es?"** y te contesta en voz alta, en español.

Basado en [OpenUltron](https://github.com/codeWithNitish01/OpenUltron) (licencia Apache-2.0, ver `LICENSE` y `NOTICE`), que a su vez se basa en OpenJarvis de Stanford. El código interno sigue llamándose `ultron` para poder traer mejoras del proyecto original.

## Qué cambia respecto a OpenUltron

| | OpenUltron | Cacharro |
|---|---|---|
| Palabra de activación | "Ultron" | **"oye cacharro"**, "hey cacharro", "cacharro" |
| Idioma | inglés | **español** (Whisper multilingüe, respuestas en español) |
| Voz | inglesa con efecto metálico | **es-ES-AlvaroNeural** con un toque robótico suave |
| Cerebro | OmniRoute / NVIDIA / Ollama | **Google Gemini** con tu API key (`gemini-flash-lite-latest`, sin «pensar»: responde en ~1 s; si está ocupado, `gemini-3.5-flash-lite`) |
| Órdenes instantáneas | en inglés | también **en español**: hora, fecha, volumen, música, brillo, bloquear, abrir apps |
| Móvil | app Tauri por Tailscale | también la **app Android de Cacharro** (`../descargas/Cacharro.apk`) |
| Siempre encendido | a mano | **instalador** que lo arranca con Windows y no deja dormir el portátil |

Sigue teniendo todo lo de OpenUltron: reconoce solo **tu voz** (di "aprende mi voz"), **modo piloto** (maneja el PC por ti), "¿qué hay en mi pantalla?", Gmail, tiempo, búsqueda web, recordatorios, Telegram, protección de contraseñas y registro de acciones.

## La esfera y las apps

![Esfera de Cacharro](assets/cacharro-esfera.gif)

**En el PC**, al arrancar se abre la ventana de Cacharro con solo la esfera: anillo de marcas, arcos que giran, una esfera de alambre en 3D y un núcleo que late. Late cuando habla, se acelera y cambia al color de acento cuando piensa, y debajo salen lo que has dicho y lo que contesta.
- Clic en la esfera: te escucha sin decir «oye cacharro».
- Lleva el ratón al borde izquierdo (o pulsa ☰) para ver las pestañas: **Esfera, Chat** (escribirle), **Listas** (compra, notas y rutinas), **Personalización** (color, tu personaje y lo que sale en el escritorio), **Ajustes** (Gemini o NVIDIA y sus claves, correos, voz, Telegram) y **Móvil** (dirección y clave para la app).
- Además hay una bola flotante pequeña con la misma esfera, siempre encima de las ventanas (se oculta con clic derecho).

**En el móvil**, la app abre directamente en la esfera (tócala para hablar) y arriba tiene las pestañas **Esfera, Chat, Listas, Personalización y Ajustes**. Desde Ajustes puedes cambiar la IA, las claves, los correos y la voz del PC.

El color se comparte: lo cambias en el PC, en la bandeja o en el móvil y cambia en todos.

**Que se calle:** botón **🤫 Callar** en la ventana (pestaña Esfera), en el móvil mientras habla, o clic derecho en la bola › **Cállate**. También diciendo «calla» o «para».

**Voz:** en **Ajustes › Voz**, **▶ Probar esta voz** deja oír cada una antes de guardarla. No lee emojis, asteriscos ni enlaces. El móvil habla con la misma voz que el PC (o con la suya si no llega).

**Voces naturales y archivos de voz:** en **Ajustes › Voces naturales**. Se hacen en el propio PC con VoxCPM2 (tarjeta NVIDIA de 8 GB o más, unos 10 GB de descarga). **➕ Añadir archivo de voz** hace que hable con la voz de un audio de 10 a 20 segundos; se guarda en `%USERPROFILE%\.openjarvis\voces` y no sale del ordenador. Úsalo con tu voz o con permiso. Si el motor aún está cargando o la tarjeta no puede, habla con una voz normal.

**Palabras censuradas:** en **Ajustes**. No las dice, no las escribe, no obedece órdenes que las lleven y no valen como nombre. Los insultos racistas y homófobos lo están siempre.

**Cambiarle el nombre:** en **Personalización › Nombre** (en el PC o en el móvil), o diciéndole «a partir de ahora te llamas Albert». Vale para los dos y deja de responder a «Cacharro»; déjalo vacío para volver. Van mejor los nombres de dos o más sílabas que no se digan al hablar.

**Ver tu pantalla:** di «Cacharro, mira mi pantalla y dime qué error sale», «léeme lo que pone en la pantalla» o «tradúceme lo que hay en la pantalla». Hace una captura del monitor en el que estás (o «la otra pantalla», «mis dos pantallas»), la manda a Gemini (Google) y te contesta. Solo mira cuando se lo pides y no guarda la captura. Necesita la clave de Gemini.

**Su personalidad:** en **Personalización › Personalidad** le dices cómo es, qué le gusta y qué no. También por voz: «quiero que seas más gracioso», «a partir de ahora te gusta el fútbol», «a partir de ahora no te gustan los lunes», «quita tu personalidad». Solo cambia su forma de hablar: hace lo mismo que siempre.

**Tu imagen en lugar de la esfera:** en la pestaña **Personalización**, pega una imagen con Ctrl + V (o arrástrala, o elígela). Cacharro le quita el fondo, la guarda en PNG y busca la boca; al hablar, la abre y la cierra. Sale en la ventana del PC, en la bola flotante y en el móvil (desde el móvil también se puede elegir).
- Si la boca no queda bien, haz clic donde esté, o pulsa **«Buscar la cara con Gemini»**, que va mejor con dibujos y animales. Solo ese botón envía la imagen a Google; lo demás se hace en este PC.
- Con **«Quitar el fondo»** puedes volver a ponerle su fondo.
- **En el escritorio, el personaje sale de una esquina** al decir «Cacharro», contesta desde ahí y se esconde al acabar (con «Solo al hablar»; si no, se queda asomado). Elige la esquina y el tamaño, o déjalo dentro de la bola. Si apagas la bola flotante, tampoco sale.
- **Historial:** está arriba, en «Historial de imágenes»; pulsa una para usarla o ✕ para borrarla. Están en `%USERPROFILE%\.openjarvis\cacharro-imagenes`.
- En el escritorio la boca sigue el volumen real de la voz; en la ventana y en el móvil el movimiento es simulado.

**Una imagen para cada momento.** En **Personalización → Una imagen para cada momento** le pones otra imagen para cuando habla, pregunta, escucha o piensa, y para cada reacción (se sonroja, triste…). Cacharro cambia solo de una a otra.

- Los momentos vacíos usan la imagen normal. Si solo pones la de «Hablando», también sale al preguntar. Mientras se ve una de estas imágenes, no se le mueve la boca.
- Cada personaje guarda las suyas: al volver a él desde el historial, vuelven con él. Borrar una imagen del historial la quita también de sus momentos.
- Se ponen desde la ventana del PC y salen también en la bola, en la esquina y en el móvil (desde la app 1.5).

**Reacciona a lo que le dices.** «Muy buen trabajo» → se sonroja; «te quiero» → corazones; un insulto o algo triste → lágrimas; un chiste → «ja, ja»; una noticia bomba → «!». Dura unos 6 segundos.

- Las frases claras las reconoce el propio ordenador al momento (`cacharro_gestos.py`); el resto lo decide Gemini al contestar, sin ninguna petición de más. Con las órdenes normales no reacciona.
- Con un personaje, los mofletes y las lágrimas salen en su cara: busca los ojos y la boca al poner la imagen. Si solo sabe la boca, calcula el resto; en dibujos y animales, lo afina el botón **«Buscar la cara con Gemini»**. La esfera no reacciona: solo los personajes.
- Se prueba y se apaga en **Personalización → Reacciones**.

## Cuentas: correo y calendario (Google y Microsoft)

**Lo más sencillo (solo correo):** en **Ajustes › Cuentas** escribe tu **correo** y tu **contraseña** y pulsa **Añadir correo**. Cacharro busca el servidor y comprueba que funciona. Según el correo:
- **Gmail:** Google no admite la contraseña normal. Pide una de 16 letras, que se crea en [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) con la verificación en dos pasos activada.
- **Yahoo, iCloud y AOL:** también piden una contraseña de aplicación.
- **Outlook y Hotmail:** Microsoft ya no admite contraseñas; hay que usar «Iniciar sesión con Microsoft».
- **Otros** (tu operador, tu empresa…): la contraseña de siempre, si el correo admite IMAP.

La contraseña se guarda solo en este PC, en `%USERPROFILE%\.openjarvis\cuentas-correo.json`.

**Con el calendario también:** en **Ajustes › Cuentas** pulsas **«Iniciar sesión con Google»** o **«Iniciar sesión con Microsoft (Outlook / Hotmail)»**: se abre **Chrome**, entras en tu cuenta como siempre y aceptas. Con eso Cacharro tiene **a la vez el correo y el calendario** de esa cuenta. Así tu contraseña no pasa por Cacharro: solo se guarda un permiso (token), en este PC, en `%USERPROFILE%\.openjarvis\cuentas-correo.json` y `cuentas-calendario.json` (nunca en GitHub). Puedes añadir varias cuentas; la primera de correo es la principal.

Cacharro lee los no leídos de todas las cuentas y prepara borradores; ve todos los calendarios juntos y puede **poner, cambiar, mover y borrar** eventos. Antes de enviar o de tocar el calendario siempre te dice qué va a hacer y espera tu «sí». Prueba: «¿tengo correos nuevos en el Outlook?», «¿qué tengo mañana?», «ponme dentista el jueves a las 5».

Google y Microsoft piden que cada programa tenga **su propio ID de aplicación**. Se crea gratis, **una sola vez**, y se pega en Ajustes › Cuentas › «Configuración de una sola vez»:

**Google (Gmail + Google Calendar)**
1. Entra en [console.cloud.google.com](https://console.cloud.google.com) y crea un proyecto (por ejemplo `Cacharro`).
2. **APIs y servicios › Biblioteca**: habilita **Google Calendar API** (y, si quieres, Gmail API).
3. **Pantalla de consentimiento de OAuth** (o «Google Auth Platform»): tipo **Externo**, pon tu correo. En **Acceso a datos / Permisos** añade `…/auth/calendar.events` y `https://mail.google.com/`. En **Usuarios de prueba** añade tus cuentas de Google.
4. **Credenciales › Crear credenciales › ID de cliente de OAuth**, tipo **Aplicación de escritorio**. Copia el **ID de cliente** (termina en `.apps.googleusercontent.com`) y el **secreto**.
5. Al iniciar sesión Google avisa de que la app no está verificada: es la tuya, pulsa **Continuar**.
6. Mientras el proyecto esté «en pruebas» Google pide volver a entrar cada 7 días; para evitarlo, en la pantalla de consentimiento pulsa **Publicar la aplicación**.

**Microsoft (Outlook / Hotmail / Live: correo + calendario)**
1. Entra en [entra.microsoft.com](https://entra.microsoft.com) › Aplicaciones › **Registros de aplicaciones** › **Nuevo registro** (con una cuenta personal puede que Microsoft te pida crear antes una cuenta gratuita de Azure).
2. Nombre: `Cacharro`. Tipos de cuenta: **solo cuentas personales de Microsoft** (o «cualquier directorio y cuentas personales»).
3. **URI de redirección**: plataforma **Cliente público/nativo (móvil y escritorio)** con `http://localhost`. Registrar.
4. Copia el **Id. de aplicación (cliente)** (xxxxxxxx-xxxx-…). Los permisos (leer y enviar correo, calendario) se aceptan al iniciar sesión.

Desde el móvil también puedes pulsar «Iniciar sesión»: se abre Chrome **en el PC**, que es donde se guarda la cuenta.

Si no conectas ningún calendario, Cacharro sigue pudiendo leer un Google Calendar con su dirección secreta iCal (`GOOGLE_CALENDAR_ICS`) y, para poner eventos, abre Google Calendar con el evento rellenado.

## Pedirle cosas a Claude

Para algo complicado, di **«Cacharro, pregúntale a Claude …»** (o «que lo haga Claude»). Cacharro se lo pasa a
Claude Code en este PC, con tu propia cuenta de Claude, sin claves nuevas, y sigue atendiéndote mientras tanto.
Cuando Claude termina, Cacharro te lee el resumen y deja la respuesta completa en el **Chat** (y en
`%USERPROFILE%\.openjarvis\claude\`). Solo se usa si dices «Claude»; Claude puede buscar en internet y leer, pero no
cambia archivos ni ejecuta programas. Hace falta tener Claude Code instalado y con la sesión iniciada.

## Instalar (Windows 10/11)

1. Descarga **`Instalar-Cacharro.exe`** (carpeta `descargas/`) y haz doble clic. Instala también su propio Python, dentro de `%USERPROFILE%\.openjarvis`, sin tocar el que tengas.
2. Pega tu **clave de Gemini** (gratis en https://aistudio.google.com/apikey). Elige si arranca con Windows, si se usa desde el móvil (abre el puerto 8765 solo en redes privadas) y si el PC no se duerme enchufado.
3. Pulsa **Instalar**. El programa queda en `%LOCALAPPDATA%\Programs\Cacharro` y se quita desde *Aplicaciones instaladas*. Con el código descargado también vale `instalar_cacharro.bat`.
4. La primera vez descarga el modelo de voz (Whisper): espera un par de minutos y di **"Oye cacharro, ¿qué hora es?"**.

Para abrirlo otra vez: acceso **Cacharro** del escritorio o `Iniciar Cacharro.cmd`.

## Actualizaciones

Al encenderse, y cada 6 horas, compara `src/ultron/cacharro_version.json` con el de GitHub. Si el de allí es mayor, lo dice
y sale el botón **Actualizar** (también en Ajustes › Actualizaciones). No instala nada sin pulsarlo, y solo desde el propio PC.

- Instalado con el `.exe` o el ZIP: descarga `Instalar-Cacharro.exe`, comprueba su SHA-256 y lo abre con `/actualizar`.
- Carpeta de git: `git pull --ff-only` y se reinicia. Si hay cambios sin guardar, no toca nada.

**Al publicar una versión:** sube el número y cambia `novedades` en `cacharro_version.json` *antes* de `instalador/crear.ps1`,
y sube a la vez el `.exe` y su `.sha256`. Sin subir el número, nadie recibe el aviso.

## Hablarle desde el móvil

1. Instala `Cacharro.apk` (en la carpeta `descargas` del repositorio).
2. En la bandeja del PC: clic derecho en el icono → **Conectar el móvil (dirección y clave)**.
3. En la app escribe esa dirección (por ejemplo `192.168.1.50:8765`) y la clave.
4. Fuera de casa: instala **Tailscale** en el PC y en el móvil con la misma cuenta y usa la dirección de Tailscale.

Sin la clave, nadie de tu red puede usarlo: el servidor comprueba la IP real de quien llama, no solo la cabecera.

## Que casi no se note

Medido en reposo en un PC con tarjeta NVIDIA: unos 160 MB de RAM y un 0,4 % del procesador, más 0,9 GB de la tarjeta gráfica para entender la voz (`CACHARRO_GPU=0` lo quita, a cambio de entender peor).

- Un minuto después de arrancar (y luego cada 5 minutos) devuelve a Windows la memoria que solo hizo falta al empezar (`cacharro_ligero.py`).
- Si arranca solo con Windows no abre la ventana: ábrela con la bola o el acceso directo. Minimizada no gasta casi nada.
- Las voces naturales (✨) usan unos 6 GB de la gráfica y 10 GB de disco; las normales, nada.

## Modo juego

Al abrir un juego, Cacharro suelta la tarjeta gráfica (unos 0,9 GB), cierra las voces naturales y esconde la bola; al cerrarlo, vuelve solo. Mientras tanto te sigue oyendo con el procesador, aunque entiende algo peor.

- **Por voz:** «modo juego» y «quita el modo juego». También en **Ajustes › Modo juego** y con clic derecho en el icono de la bandeja.
- Si lo quitas durante una partida, no vuelve a ponerse hasta que abras otro juego. El modo automático se apaga en Ajustes.
- Sabe qué es un juego por la lista de la barra de juegos de Windows. Solo mira qué programa está delante; no toca el juego.

## Música, listas y rutinas

- **Canciones:** «ponme La Flaca de Jarabe de Palo», «pon Despacito en YouTube». Usa la app de Spotify si está instalada (con Premium suena la canción exacta) y, si no puede, YouTube. «Para la música» la pausa.
- **Programas:** «abre WhatsApp», «abre Spotify y Discord», «cierra la calculadora» (pregunta antes). Encuentra todo lo instalado, también lo de la Tienda de Windows y los juegos; si no lo está y es una web conocida («abre Netflix»), abre la web.
- **Lo sencillo, al momento y sin IA:** «¿qué hora es?» (también «en Japón»), «¿qué día es mañana?», «¿cuánto es 25 por 4?», «¿cuánta batería queda?», «ponme un temporizador de 10 minutos». Da igual cómo lo pidas: «¿me puedes decir la hora, porfa?». No gasta Gemini. La primera vez que dice algo, la voz sí viene de internet.
- **Ventanas:** «pon Roblox en la segunda pantalla», «pasa esto a la otra pantalla», «abre Netflix en la segunda pantalla», «en Chrome, abre YouTube», «minimiza Discord», «minimiza todo», «maximiza esto», «pon Spotify a la derecha», «cambia a Discord». Si el programa no está abierto, lo abre. También sin IA.
- **Mensajes de Discord:** «manda un mensaje a Ana en Discord que diga llego tarde», «dile a Ana por Discord que hola», «manda un mensaje en el canal general del servidor X por Discord que diga hola». Usa tu Discord del PC, comprueba en el título quién está abierto antes de escribir y vuelve a lo que estabas haciendo. Si no está seguro de quién es, pregunta; cuando dices que sí, se acuerda para la próxima.
- **Memoria:** «acuérdate de que me llamo Ana», «¿cómo me llamo?», «¿qué recuerdas de mí?», «olvida que me gusta el café». No se borra al cerrarlo; se ve y se cambia en la pestaña **Memoria**.
- **Lista de la compra:** «apunta leche, huevos y pan», «¿qué hay en la lista de la compra?», «cambia leche por avena en la lista», «quita el pan de la lista», «vacía la lista de la compra». También se ve y se cambia (✎) en las pestañas **Listas** y **Memoria**, igual que las notas.
- **Notas:** «apunta una nota: el fontanero viene el martes», «léeme mis notas».
- **Rutinas:** «cuando te diga me voy a dormir, para la música y apaga el ordenador», o en la pestaña **Listas**. Apagar el ordenador siempre lo pregunta antes.

Las listas se guardan en este PC y se ven también en la pestaña **Listas** del móvil.

## Luces Legrand

Las luces conectadas de Legrand («with Netatmo», las que salen en la app Home + Control) se
manejan por voz, desde la pestaña **Luces**, en las rutinas y con horarios (a una hora, al
anochecer o al amanecer; el PC tiene que estar encendido).

Conectarlas, una sola vez: crear una app gratis en <https://dev.netatmo.com/apps/createanapp> con
la misma cuenta de Home + Control, poner `http://localhost:8767/` en «redirect URI», copiar el
client ID y el client secret en la pestaña Luces y pulsar **Conectar**. El permiso se acepta en
Chrome y se guarda solo en este PC (`cuentas-luces.json`). Cacharro solo toca luces: ni enchufes,
ni persianas, ni calefacción. Código: `server/cacharro_luces.py`.

## Ajustes

Todo está en `%USERPROFILE%\.openjarvis\cloud-keys.env` (nunca se sube a GitHub):

| Variable | Para qué |
|---|---|
| `GEMINI_API_KEY` | tu clave de Gemini |
| `ULTRON_PROVIDER` | `gemini` (por defecto) o `nvidia` (con `NVIDIA_API_KEY`, gratis en build.nvidia.com) |
| `AZURE_SPEECH_KEY` / `AZURE_SPEECH_REGION` | más voces de España (Azure Speech, plan gratis F0); también desde Ajustes › Más voces |
| `CACHARRO_GPU` | `0` para no usar la tarjeta NVIDIA al entender la voz (por defecto la usa si hay: modelo `large-v3-turbo`, más preciso) |
| `CACHARRO_PITIDO` | `0` para quitar el pitido al oír «Cacharro» |
| `ULTRON_BRAIN_MODEL` | otro modelo de Gemini (por defecto `gemini-flash-lite-latest`; `ULTRON_BRAIN_BACKUP` = el de reserva) |
| `ULTRON_API_PORT` | puerto (8765, el que usa la app Android) |
| `CACHARRO_REMOTO` | `0` para que solo funcione en este PC, sin móvil |
| `CACHARRO_HUD` | `1` para tener encendido el panel antiguo de OpenUltron (unos 190 MB; necesita Node.js 22) |
| `CACHARRO_VENTANA` | `0` para que el acceso directo no abra la ventana, solo la bola |
| `ULTRON_DESKTOP_STT` | `small` para entender mejor (más lento) en lugar de `base` |
| `ULTRON_VOICE` | otra voz, p. ej. `es-ES-ElviraNeural` o `es-MX-JorgeNeural` |
| `ULTRON_FX` | efecto robótico: `0` limpio, `0.5` por defecto, `1` como Ultron |
| `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` | (antiguo) una Gmail; ahora las cuentas se guardan en `cuentas-correo.json` |
| `OUTLOOK_CLIENT_ID` | ID de aplicación de Microsoft para el correo y el calendario de Outlook |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | ID de cliente de Google para Google Calendar |

Si no te entiende "cacharro", añade cómo lo escribe en `_ULTRON` de `src/ultron/ultron_desktop.py` (lo ves en `%USERPROFILE%\.openjarvis\desktop.log`, líneas `Burst:`).

## Qué se ha probado

- La palabra "cacharro" con Whisper real y voz sintética española: se activa con "oye cacharro", "hey cacharro" y "cacharro", y no con una frase cualquiera.
- Las órdenes rápidas en español y que lo demás va a Gemini.
- El servidor arrancado de verdad: la app del móvil conecta con la clave; sin clave, desde la red recibe 401, también con una cabecera Host falsa.
- Mensajes claros si falta la clave de Gemini o no es válida.

Sin probar todavía: una clave real de Gemini, el instalador completo en el portátil y la app en un móvil.
