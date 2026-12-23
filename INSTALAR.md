# Cómo instalar Cacharro

Para **Windows 10 u 11**. Solo tienes que seguir los pasos en orden; no hace falta saber de informática.

**Necesitas:** conexión a internet, micrófono, altavoces y unos 2 GB libres (3 GB si tienes tarjeta gráfica NVIDIA).

## 1. Instala Python

1. Descarga **Python 3.13** desde https://www.python.org/downloads/ (la 3.14 no sirve).
2. Ábrelo y, antes de nada, marca la casilla **Add python.exe to PATH**.
3. Pulsa **Install Now**.

## 2. Consigue tu clave de Gemini (gratis)

1. Entra en https://aistudio.google.com/apikey con tu cuenta de Google.
2. Crea una clave y cópiala. **Es solo tuya: no se la pases a nadie.**

## 3. Descarga Cacharro

1. Descarga [`Cacharro-instalacion.zip`](descargas/Cacharro-instalacion.zip) (botón **Download raw file**, la flecha hacia abajo).
2. Haz clic derecho en el archivo → **Extraer todo**.
3. Elige una carpeta fija, por ejemplo Documentos. **No la muevas ni la borres después**: Cacharro funciona desde ahí.

## 4. Instálalo

1. Abre la carpeta **`cacharro-pc`** y haz doble clic en **`instalar_cacharro.bat`**.
2. Si Windows avisa de que no conoce el programa: **Más información** → **Ejecutar de todas formas**.
3. Espera a que descargue todo. La primera vez tarda bastante.
4. Cuando pregunte, escribe **1** (Gemini) y pega tu clave.
5. Di que **sí** al permiso del cortafuegos (sirve para usarlo con el móvil).

## 5. Pruébalo

Espera un par de minutos y di: **«Oye cacharro, ¿qué hora es?»**

Para abrir su ventana, usa el icono **Cacharro** del escritorio. Desde ahí cambias la voz, el color, tu personaje y las cuentas.

> El instalador hace que Cacharro **arranque con Windows** y que el PC **no se duerma mientras está enchufado**, ni al cerrar la tapa.

## En el móvil (opcional, solo Android 8 o posterior)

1. Pasa **`Cacharro.apk`** al móvil (viene en el ZIP) y ábrelo. Permite **instalar apps desconocidas** si lo pide.
2. En el PC, clic derecho en el icono de Cacharro junto al reloj → **Conectar el móvil**.
3. Escribe en la app la **dirección** y la **clave** que salen.

El móvil y el PC tienen que estar en la misma wifi. Para usarlo fuera de casa, instala [Tailscale](https://tailscale.com/download) en los dos con la misma cuenta.

## Correo y calendario (opcional)

Se conectan desde la ventana de Cacharro, en **Ajustes**. Los pasos están en la [guía completa](cacharro-pc/CACHARRO.md).

## Si algo falla

| Qué pasa | Qué hacer |
|---|---|
| «No encuentro Python 3.11-3.13» | Instala Python 3.13 marcando **Add python.exe to PATH** y repite el paso 4. |
| «Falló la instalación de dependencias» | Mira que tengas internet y espacio, y vuelve a abrir `instalar_cacharro.bat`. Puedes repetirlo sin problema. |
| No contesta al decir «cacharro» | Espera unos minutos la primera vez. Comprueba el micrófono en Windows: Configuración → Privacidad y seguridad → Micrófono. |
| Dice que falta la clave | Ábrelo y pega tu clave de Gemini en **Ajustes**. |
| El móvil no conecta | Comprueba que los dos están en la misma wifi y que la dirección acaba en `:8765`. |

**¿Un portátil muy viejo?** Prueba la [versión ligera](cacharro-ligero/README.md): ocupa unos 200 MB.
