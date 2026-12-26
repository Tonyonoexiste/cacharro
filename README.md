# Cacharro 🤖

Asistente personal por voz al estilo Jarvis: di **"oye cacharro, ¿tengo correos nuevos?"** y te contesta en voz alta.

## 👉 [Cómo instalarlo, paso a paso](INSTALAR.md)

Hay dos versiones del servidor para el PC. Las dos funcionan con la misma **app Android**.

| | [`cacharro-pc/`](cacharro-pc) **(recomendada)** | [`cacharro-ligero/`](cacharro-ligero) |
|---|---|---|
| Base | [OpenUltron](https://github.com/codeWithNitish01/OpenUltron) adaptado a Cacharro | escrita desde cero |
| Oído | Whisper (entiende mucho mejor) + reconoce solo tu voz | Vosk (muy ligero) |
| Voz | neuronal española (Edge) | voz de Windows |
| Extras | varias cuentas de Gmail y Outlook, calendario de Google y Outlook, modo piloto (maneja el PC), lee tu pantalla, órdenes instantáneas, Telegram | panel web, varias cuentas de Gmail, webhooks y MCP |
| Pide | Windows 10/11, ~2 GB, un PC normal | Python, ~200 MB, vale cualquier portátil viejo |
| Instalar | [`Instalar-Cacharro.exe`](descargas/Instalar-Cacharro.exe) | `cacharro-ligero/instalar_portatil.bat` |

Cerebro en las dos: **Google Gemini** con tu API key (gratis en https://aistudio.google.com/apikey).

## Descargar

En [`descargas/`](descargas):
- **`Instalar-Cacharro.exe`**: el instalador para Windows. Lo pone todo él solo, también Python.
- **`Cacharro-instalacion.zip`**: las dos versiones del servidor, la app `Cacharro.apk` y las instrucciones.
- **`Cacharro.apk`**: la app Android suelta. Escucha "oye cacharro" con la pantalla apagada y le manda la orden al PC.

## Instalación

Sigue la guía fácil: **[INSTALAR.md](INSTALAR.md)**.

Guía completa: [cacharro-pc/CACHARRO.md](cacharro-pc/CACHARRO.md). Versión ligera: [cacharro-ligero/README.md](cacharro-ligero/README.md).

## Estructura

| Carpeta | Qué es |
|---|---|
| [`cacharro-pc/`](cacharro-pc) | Cacharro completo, basado en OpenUltron (Apache-2.0, ver `LICENSE` y `NOTICE`) |
| [`cacharro-ligero/`](cacharro-ligero) | Cacharro ligero: Gemini, panel web, varias cuentas de Gmail, webhooks y MCP |
| [`cacharro-android/`](cacharro-android) | App Android (Kotlin + Vosk) |
| [`instalador/`](instalador) | El instalador con ventana (`crear.ps1` lo compila) |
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
