# Cómo instalar Cacharro

Para **Windows 10 u 11**. Solo tienes que seguir los pasos en orden; no hace falta saber de informática.

**Necesitas:** conexión a internet, micrófono, altavoces y 5 GB libres para instalarlo (después ocupa unos 2 GB, o 3 GB con tarjeta gráfica NVIDIA).

## 1. Descarga y abre el instalador (`.exe`)

1. Pulsa aquí: **[Descargar Instalar-Cacharro.exe](https://github.com/Tonyonoexiste/cacharro/raw/main/descargas/Instalar-Cacharro.exe)**. No hace falta tener cuenta de GitHub.
2. Si el navegador dice que el archivo no se descarga a menudo, elige **Conservar** (en Edge, los tres puntos `…` → **Conservar** → **Conservar de todos modos**).
3. Abre la carpeta **Descargas** y haz **doble clic** en `Instalar-Cacharro.exe`.
4. Si sale la ventana azul **Windows protegió su PC**: **Más información** → **Ejecutar de todas formas**. Sale porque el instalador no lleva una firma de pago.

No hay que ejecutarlo como administrador ni instalar nada antes.

### ¿Dice que es un virus?

Mira qué aviso sale, porque no todos significan lo mismo:

- **«Windows protegió su PC», «editor desconocido» o «no se descarga a menudo»:** no ha encontrado ningún virus. Es un programa nuevo y sin firma de pago. Sigue los pasos de arriba.
- **Un antivirus lo borra y da el nombre de un virus:** no lo desactives. Comprueba que lo has descargado de esta página y [abre un aviso](https://github.com/Tonyonoexiste/cacharro/issues) con el nombre del antivirus y del virus que dice. Suele ser una falsa alarma, pero es mejor mirarlo.

Para saber que tu archivo es el original, abre PowerShell en la carpeta Descargas, escribe `Get-FileHash Instalar-Cacharro.exe` y compara el resultado con [`Instalar-Cacharro.exe.sha256`](descargas/Instalar-Cacharro.exe.sha256). Todo el código está a la vista: el instalador es [`instalador/Instalador.cs`](instalador/Instalador.cs).

## 2. Pega tu clave de Gemini (gratis)

1. En la ventana del instalador, pulsa **Conseguir la mía gratis** y entra con tu cuenta de Google.
2. Crea una clave, cópiala y pégala en el instalador. **Es solo tuya: no se la pases a nadie.**

Si lo dejas vacío, puedes ponerla después en **Ajustes**.

## 3. Pulsa Instalar

Descarga todo lo que necesita, también Python; tarda más o menos según tu internet. Si marcaste usarlo desde el móvil, Windows pedirá permiso para el cortafuegos: di que **sí**.

Al acabar, pulsa **Abrir Cacharro**.

## 4. Pruébalo

Espera un par de minutos y di: **«Oye cacharro, ¿qué hora es?»**

## Abrir y cerrar Cacharro

- **Abrirlo:** doble clic en el icono **Cacharro** del escritorio (también está en el menú Inicio). `Instalar-Cacharro.exe` ya no hace falta: puedes borrarlo.
- **Su ventana:** con Cacharro encendido, el mismo icono abre la ventana. Desde ahí cambias la voz, el color, tu personaje y las cuentas.
- **Apagarlo:** botón **Apagar Cacharro** de su ventana, o clic derecho en su icono junto al reloj → **Cerrar Cacharro**. Se queda apagado hasta que lo abras tú (o enciendas el ordenador, si elegiste que se abriera solo).
- **Actualizarlo:** al encenderse mira si hay una versión nueva, te avisa y en su ventana sale el botón **Actualizar**: él se cierra, se actualiza y se vuelve a abrir. Tus ajustes, cuentas y recuerdos se quedan. Si tu versión es anterior a la 1.2 no tiene ese botón: descarga el instalador otra vez y ábrelo.

**Para quitarlo:** Configuración de Windows → Aplicaciones → Aplicaciones instaladas → Cacharro → Desinstalar.

## En el móvil (opcional, solo Android 8 o posterior)

1. Desde el móvil, descarga [`Cacharro.apk`](https://github.com/Tonyonoexiste/cacharro/raw/main/descargas/Cacharro.apk) y ábrelo. Permite **instalar apps desconocidas** si lo pide.
2. En el PC, clic derecho en el icono de Cacharro junto al reloj → **Conectar el móvil**.
3. Escribe en la app la **dirección** y la **clave** que salen.

El móvil y el PC tienen que estar en la misma wifi. Para usarlo fuera de casa, instala [Tailscale](https://tailscale.com/download) en los dos con la misma cuenta.

## Correo y calendario (opcional)

Se conectan desde la ventana de Cacharro, en **Ajustes**. Los pasos están en la [guía completa](cacharro-pc/CACHARRO.md).

## Si algo falla

| Qué pasa | Qué hacer |
|---|---|
| «No se ha podido instalar» | Mira que tengas internet y 5 GB libres, y pulsa **Volver a intentarlo**. **Ver qué ha pasado** abre los detalles. |
| No contesta al decir «cacharro» | Espera unos minutos la primera vez. Comprueba el micrófono en Windows: Configuración → Privacidad y seguridad → Micrófono. |
| Al hacer doble clic en el `.exe` no pasa nada | Clic derecho en el archivo → **Propiedades** → marca **Desbloquear** → **Aceptar**, y ábrelo otra vez. |
| Pone `No module named pip` o se quedó a medias | Descarga otra vez el instalador y ábrelo: la versión nueva lo repara sola. |
| Dice que falta la clave | Ábrelo y pega tu clave de Gemini en **Ajustes**. |
| El móvil no conecta | Comprueba que los dos están en la misma wifi y que la dirección acaba en `:8765`. |

**¿Un portátil muy viejo?** Prueba la [versión ligera](cacharro-ligero/README.md): ocupa unos 200 MB.
