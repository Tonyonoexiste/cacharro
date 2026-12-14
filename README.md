# Cacharro 🤖

Asistente personal por voz al estilo Jarvis: di **"hey cacharro, ¿tengo correos nuevos?"** y te contesta en voz alta.

- Cerebro: **Google Gemini** (con tu API key).
- **Varias cuentas de Gmail** y Google Calendar.
- Más apps: webhooks (Home Assistant, IFTTT, Zapier, n8n…) y servidores MCP, añadibles desde el panel.
- **Panel de control** web para configurarlo todo.
- Vive en un **portátil siempre encendido** y le hablas desde una **app Android** que escucha "hey cacharro" aunque la pantalla esté apagada.

## Descargar

En la carpeta [`descargas/`](descargas) tienes:
- **`Cacharro-instalacion.zip`**: el servidor (carpeta `cacharro`), la app `Cacharro.apk` y las instrucciones.
- **`Cacharro.apk`**: la app Android suelta.

## Instalación rápida

1. Descomprime `Cacharro-instalacion.zip` en el portátil que estará siempre encendido (Windows 10/11, con Python 3.12 o 3.13).
2. Doble clic en `cacharro/instalar_portatil.bat`.
3. En el panel (http://localhost:8765): pega tu API key de Gemini y conecta tus Gmail.
4. Instala `Cacharro.apk` en el móvil y pon la dirección y la clave que salen en el panel.

Instrucciones completas: [cacharro/README.md](cacharro/README.md).

## Estructura

| Carpeta | Qué es |
|---|---|
| [`cacharro/`](cacharro) | Servidor en Python: cerebro (Gemini), integraciones, voz y panel |
| [`cacharro-android/`](cacharro-android) | App Android (Kotlin + Vosk) |
| [`PROMPT.md`](PROMPT.md) | Prompt para reconstruir el proyecto desde cero con una IA |

## Compilar la app Android

Con JDK 17 y el Android SDK 35:

```
cd cacharro-android
gradlew assembleRelease
```

El APK queda en `app/build/outputs/apk/release/app-release.apk`.
