package com.cacharro.app

import android.content.Context
import android.os.Handler
import android.os.Looper
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Ajustes guardados, conexión con el servidor del portátil y el registro de la conversación. */
object Cacharro {
    private const val PREFS = "cacharro"

    fun server(ctx: Context): String = prefs(ctx).getString("server", "")!!.trim().trimEnd('/')
    fun token(ctx: Context): String = prefs(ctx).getString("token", "")!!.trim()
    /** Cómo se llama: se elige en el PC (o aquí) y vale para los dos. */
    fun nombre(ctx: Context): String = prefs(ctx).getString("nombre", "Cacharro")!!
    fun setNombre(ctx: Context, n: String) = prefs(ctx).edit().putString("nombre", n).apply()
    fun wakeWords(ctx: Context): List<String> = nombre(ctx).let { listOf("oye $it", "hey $it", it) }
    fun listenEnabled(ctx: Context) = prefs(ctx).getBoolean("listen", false)

    fun save(ctx: Context, server: String, token: String) {
        var s = server.trim()
        if (s.isNotEmpty() && !s.startsWith("http")) s = "http://$s"
        if (s.isNotEmpty() && !Regex(":\\d+").containsMatchIn(s.substringAfter("://"))) s = "$s:8765"
        prefs(ctx).edit().putString("server", s).putString("token", token.trim()).apply()
    }

    fun setListen(ctx: Context, on: Boolean) = prefs(ctx).edit().putBoolean("listen", on).apply()

    // ---------- colores (los mismos que en el PC) ----------
    fun color(ctx: Context): String = prefs(ctx).getString("color", "#00e5ff")!!
    fun acento(ctx: Context): String = prefs(ctx).getString("acento", "#ff9a1e")!!
    fun setColors(ctx: Context, c: String, a: String) =
        prefs(ctx).edit().putString("color", c).putString("acento", a).apply()

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    // ---------- servidor ----------
    /** Llamada bloqueante: úsala fuera del hilo principal. */
    private fun request(ctx: Context, path: String, body: JSONObject?, timeoutMs: Int, method: String = "POST"): JSONObject {
        val base = server(ctx)
        require(base.isNotEmpty()) { "Configura primero la dirección del portátil" }
        val conn = URL(base + path).openConnection() as HttpURLConnection
        conn.connectTimeout = 8000
        conn.readTimeout = timeoutMs
        conn.setRequestProperty("X-Cacharro-Token", token(ctx))
        if (body != null) {
            conn.requestMethod = method
            conn.doOutput = true
            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
            conn.outputStream.use { it.write(body.toString().toByteArray()) }
        }
        val code = conn.responseCode
        val text = (if (code < 400) conn.inputStream else conn.errorStream)?.bufferedReader()?.readText() ?: ""
        if (code == 401) throw IllegalStateException("La clave no es correcta")
        if (code >= 400) throw IllegalStateException(
            runCatching { JSONObject(text).optString("detail") }.getOrNull()?.takeIf { it.isNotBlank() }
                ?: "El servidor respondió con error $code")
        return JSONObject(text)
    }

    fun ping(ctx: Context) = request(ctx, "/api/ping", null, 8000)
    fun estado(ctx: Context) = request(ctx, "/api/cacharro/estado", null, 5000)
    fun ajustes(ctx: Context) = request(ctx, "/api/cacharro/ajustes", null, 10000)
    fun guardarAjustes(ctx: Context, cambios: JSONObject) =
        request(ctx, "/api/cacharro/ajustes", cambios, 15000, "PUT")
    /** Ese texto dicho con la voz elegida en el PC (MP3). Bloqueante. */
    fun voz(ctx: Context, texto: String): ByteArray {
        val conn = URL(server(ctx) + "/api/cacharro/voz").openConnection() as HttpURLConnection
        conn.connectTimeout = 5000; conn.readTimeout = 15000
        conn.setRequestProperty("X-Cacharro-Token", token(ctx))
        conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
        conn.doOutput = true
        conn.outputStream.use { it.write(JSONObject().put("texto", texto.take(4000)).toString().toByteArray()) }
        if (conn.responseCode != 200) throw IllegalStateException("sin voz")
        return conn.inputStream.use { it.readBytes() }
    }

    /** La imagen que sustituye a la esfera (PNG). Bloqueante. */
    fun imagen(ctx: Context, path: String = "imagen"): ByteArray {
        val conn = URL(server(ctx) + "/api/cacharro/" + path).openConnection() as HttpURLConnection
        conn.connectTimeout = 8000; conn.readTimeout = 20000
        conn.setRequestProperty("X-Cacharro-Token", token(ctx))
        if (conn.responseCode != 200) throw IllegalStateException("No hay imagen")
        return conn.inputStream.use { it.readBytes() }
    }
    fun ponerImagen(ctx: Context, base64: String) =
        request(ctx, "/api/cacharro/imagen", JSONObject().put("datos", base64), 40000)
    fun listas(ctx: Context) = request(ctx, "/api/cacharro/listas", null, 8000)
    fun cambiarLista(ctx: Context, datos: JSONObject) = request(ctx, "/api/cacharro/listas", datos, 10000)
    fun imagenes(ctx: Context) = request(ctx, "/api/cacharro/imagenes", null, 10000)
    /** imagen/quitar, imagen/fondo, imagen/boca, imagenes/usar, imagenes/borrar: todas devuelven el estado y el historial. */
    fun imagenOrden(ctx: Context, orden: String, datos: JSONObject) = request(ctx, "/api/cacharro/$orden", datos, 40000)
    fun imagenVer(ctx: Context) = prefs(ctx).getLong("imagen", 0L)
    fun imagenBoca(ctx: Context) = prefs(ctx).getString("boca", "[]")!!
    fun setImagen(ctx: Context, ver: Long, boca: String) =
        prefs(ctx).edit().putLong("imagen", ver).putString("boca", boca).apply()
    fun correos(ctx: Context) = request(ctx, "/api/cacharro/correos", null, 10000)
    fun anadirCorreo(ctx: Context, datos: JSONObject) = request(ctx, "/api/cacharro/correos", datos, 30000)
    fun calendarios(ctx: Context) = request(ctx, "/api/cacharro/calendarios", null, 10000)
    fun conectarCalendario(ctx: Context, tipo: String) =
        request(ctx, "/api/cacharro/calendarios", JSONObject().put("tipo", tipo), 20000)
    fun quitarCalendario(ctx: Context, tipo: String, cuenta: String) =
        request(ctx, "/api/cacharro/calendarios/quitar", JSONObject().put("tipo", tipo).put("cuenta", cuenta), 10000)
    fun quitarCorreo(ctx: Context, correo: String) =
        request(ctx, "/api/cacharro/correos/quitar", JSONObject().put("correo", correo), 10000)

    fun ask(ctx: Context, text: String): String = try {
        request(ctx, "/api/chat", JSONObject().put("text", text), 90000).optString("reply", "Hecho.")
    } catch (e: java.net.SocketTimeoutException) {
        "El portátil está tardando demasiado en contestar."
    } catch (e: java.io.IOException) {
        "No llego al portátil. ¿Está encendido y conectado?"
    } catch (e: Exception) {
        e.message ?: "Algo ha fallado."
    }

    /** null = no han dicho su nombre; "" = sólo lo han llamado; otro texto = la orden. */
    fun extractCommand(ctx: Context, heard: String): String? = Nombre.orden(nombre(ctx), heard)

    // ---------- registro de la conversación (lo ve la pantalla principal) ----------
    private val main = Handler(Looper.getMainLooper())
    val lines = ArrayDeque<String>()
    var status = "apagado"
        private set
    private val listeners = mutableSetOf<() -> Unit>()

    fun log(msg: String) = main.post {
        lines.addLast("${SimpleDateFormat("HH:mm", Locale.getDefault()).format(Date())}  $msg")
        while (lines.size > 100) lines.removeFirst()
        listeners.forEach { it() }
    }

    fun setStatus(s: String) = main.post { status = s; listeners.forEach { it() } }
    fun listen(l: () -> Unit) { listeners += l }
    fun unlisten(l: () -> Unit) { listeners -= l }
}
