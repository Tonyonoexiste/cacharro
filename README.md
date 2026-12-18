# Cacharro 🤖

Asistente personal por voz al estilo Jarvis: di **"oye cacharro, ¿tengo correos nuevos?"** y te contesta en voz alta.

Hay dos versiones del servidor para el PC. Las dos funcionan con la misma **app Android**.

| | [`cacharro-pc/`](cacharro-pc) **(recomendada)** | [`cacharro-ligero/`](cacharro-ligero) |
|---|---|---|
| Base | [OpenUltron](https://github.com/codeWithNitish01/OpenUltron) adaptado a Cacharro | escrita desde cero |
| Oído | Whisper (entiende mucho mejor) + reconoce solo tu voz | Vosk (muy ligero) |
| Voz | neuronal española (Edge) | voz de Windows |
| Extras | varias cuentas de Gmail y Outlook, calendario de Google y Outlook, modo piloto (maneja el PC), lee tu pantalla, órdenes instantáneas, Telegram | panel web, varias cuentas de Gmail, webhooks y MCP |
| Pide | Python 3.11–3.13, ~2 GB, un PC normal | Python, ~200 MB, vale cualquier portátil viejo |
| Instalar | `cacharro-pc/instalar_cacharro.bat` | `cacharro-ligero/instalar_portatil.bat` |

Cerebro en las dos: **Google Gemini** con tu API key (gratis en https://aistudio.google.com/apikey).

## Descargar

En [`descargas/`](descargas):
- **`Cacharro-instalacion.zip`**: las dos versiones del servidor, la app `Cacharro.apk` y las instrucciones.
- **`Cacharro.apk`**: la app Android suelta. Escucha "oye cacharro" con la pantalla apagada y le manda la orden al PC.

## Instalación rápida (versión completa)

1. Descomprime el ZIP en el PC o portátil que estará siempre encendido (Windows 10/11, Python 3.13).
2. Doble clic en `cacharro-pc/instalar_cacharro.bat` y pega tu clave de Gemini.
3. Instala `Cacharro.apk` en el móvil. Pon la dirección y la clave que salen en el icono de la bandeja → **Conectar el móvil**.

Guía completa: [cacharro-pc/CACHARRO.md](cacharro-pc/CACHARRO.md). Versión ligera: [cacharro-ligero/README.md](cacharro-ligero/README.md).

## Estructura

| Carpeta | Qué es |
|---|---|
| [`cacharro-pc/`](cacharro-pc) | Cacharro completo, basado en OpenUltron (Apache-2.0, ver `LICENSE` y `NOTICE`) |
| [`cacharro-ligero/`](cacharro-ligero) | Cacharro ligero: Gemini, panel web, varias cuentas de Gmail, webhooks y MCP |
| [`cacharro-android/`](cacharro-android) | App Android (Kotlin + Vosk) |
| [`PROMPT.md`](PROMPT.md) | Prompt para reconstruir el proyecto desde cero con una IA |

## Compilar la app Android

Con JDK 17 y el Android SDK 35:

```
cd cacharro-android
gradlew assembleRelease
```

El APK queda en `app/build/outputs/apk/release/app-release.apk`.

## Créditos

`cacharro-pc` parte de [OpenUltron](https://github.com/codeWithNitish01/OpenUltron) de Nitish, que se basa en OpenJarvis (Stanford). Ambos con licencia Apache-2.0.
