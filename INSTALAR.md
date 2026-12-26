# Cómo instalar Cacharro

Para **Windows 10 u 11**. Solo tienes que seguir los pasos en orden; no hace falta saber de informática.

**Necesitas:** conexión a internet, micrófono, altavoces y 5 GB libres para instalarlo (después ocupa unos 2 GB, o 3 GB con tarjeta gráfica NVIDIA).

## 1. Descarga el instalador

Descarga [`Instalar-Cacharro.exe`](descargas/Instalar-Cacharro.exe) (botón **Download raw file**, la flecha hacia abajo) y haz doble clic.

Si Windows avisa de que no conoce el programa: **Más información** → **Ejecutar de todas formas**. Sale porque el instalador no lleva una firma de pago.

## 2. Pega tu clave de Gemini (gratis)

1. En la ventana del instalador, pulsa **Conseguir la mía gratis** y entra con tu cuenta de Google.
2. Crea una clave, cópiala y pégala en el instalador. **Es solo tuya: no se la pases a nadie.**

Si lo dejas vacío, puedes ponerla después en **Ajustes**.

## 3. Pulsa Instalar

Descarga todo lo que necesita, también Python; tarda más o menos según tu internet. Si marcaste usarlo desde el móvil, Windows pedirá permiso para el cortafuegos: di que **sí**.

Al acabar, pulsa **Abrir Cacharro**.

## 4. Pruébalo

Espera un par de minutos y di: **«Oye cacharro, ¿qué hora es?»**

Para abrir su ventana, usa el icono **Cacharro** del escritorio. Desde ahí cambias la voz, el color, tu personaje y las cuentas.

**Para quitarlo:** Configuración de Windows → Aplicaciones → Aplicaciones instaladas → Cacharro → Desinstalar.

## En el móvil (opcional, solo Android 8 o posterior)

1. Pasa [`Cacharro.apk`](descargas/Cacharro.apk) al móvil y ábrelo. Permite **instalar apps desconocidas** si lo pide.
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
| Dice que falta la clave | Ábrelo y pega tu clave de Gemini en **Ajustes**. |
| El móvil no conecta | Comprueba que los dos están en la misma wifi y que la dirección acaba en `:8765`. |

**¿Un portátil muy viejo?** Prueba la [versión ligera](cacharro-ligero/README.md): ocupa unos 200 MB.
