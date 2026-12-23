package com.cacharro.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import org.json.JSONObject
import org.vosk.Model
import org.vosk.Recognizer
import org.vosk.android.RecognitionListener
import org.vosk.android.SpeechService
import java.io.File
import java.net.URL
import java.util.Locale
import java.util.zip.ZipInputStream
import kotlin.concurrent.thread

/**
 * Servicio en primer plano que escucha siempre (también con la pantalla apagada).
 * Reconoce la voz en el propio móvil con Vosk; sólo cuando oye "hey cacharro" manda la orden al portátil.
 */
class ListenService : Service(), RecognitionListener {

    companion object {
        const val ACTION_STOP = "com.cacharro.app.STOP"
        private const val CHANNEL = "escucha"
        private const val MODEL_URL = "https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip"
        private const val RATE = 16000f

        fun start(ctx: Context) {
            Cacharro.setListen(ctx, true)
            Cacharro.setStatus("preparando")
            ctx.startForegroundService(Intent(ctx, ListenService::class.java))
        }

        fun stop(ctx: Context) {
            Cacharro.setListen(ctx, false)
            ctx.startService(Intent(ctx, ListenService::class.java).setAction(ACTION_STOP))
        }
    }

    private var speech: SpeechService? = null
    private var model: Model? = null
    private var tts: TextToSpeech? = null
    private var wakeLock: PowerManager.WakeLock? = null
    private val beep by lazy { ToneGenerator(AudioManager.STREAM_NOTIFICATION, 80) }
    @Volatile private var awaitingUntil = 0L
    @Volatile private var busy = false

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopSelf()
            return START_NOT_STICKY
        }
        goForeground("Preparando…")
        if (speech == null && model == null) boot()
        return START_STICKY
    }

    private fun boot() {
        wakeLock = (getSystemService(POWER_SERVICE) as PowerManager)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "cacharro:escucha").apply { acquire() }
        tts = TextToSpeech(this) { ok ->
            if (ok == TextToSpeech.SUCCESS) tts?.language = Locale("es", "ES")
        }
        thread {
            try {
                val dir = ensureModel()
                model = Model(dir.absolutePath)
                startRecognizer()
            } catch (e: Exception) {
                Cacharro.log("⚠️ No puedo escuchar: ${e.message}")
                Cacharro.setStatus("error")
                stopSelf()
            }
        }
    }

    /** La primera vez descarga el modelo de voz en español (~40 MB) y lo guarda en el móvil. */
    private fun ensureModel(): File {
        val dest = File(filesDir, "vosk-model-es")
        if (File(dest, "am").exists() || File(dest, "conf").exists()) return dest
        Cacharro.setStatus("descargando voz")
        Cacharro.log("⬇️ Descargando el modelo de voz en español (unos 40 MB, sólo la primera vez)…")
        goForeground("Descargando modelo de voz…")
        val tmp = File(filesDir, "vosk-tmp").apply { deleteRecursively(); mkdirs() }
        ZipInputStream(URL(MODEL_URL).openStream().buffered()).use { zip ->
            while (true) {
                val e = zip.nextEntry ?: break
                val out = File(tmp, e.name).canonicalFile
                require(out.path.startsWith(tmp.canonicalPath)) { "zip no válido" }
                if (e.isDirectory) out.mkdirs() else { out.parentFile?.mkdirs(); out.outputStream().use { zip.copyTo(it) } }
            }
        }
        val inner = tmp.listFiles()?.singleOrNull { it.isDirectory } ?: tmp
        dest.deleteRecursively()
        inner.renameTo(dest)
        tmp.deleteRecursively()
        Cacharro.log("✅ Modelo de voz listo")
        return dest
    }

    private fun startRecognizer() {
        // el nombre puede haber cambiado en el PC desde la última vez
        if (Cacharro.server(this).isNotEmpty()) thread {
            try { Cacharro.estado(this).optString("nombre").takeIf { it.isNotBlank() }?.let { Cacharro.setNombre(this, it) } } catch (_: Exception) { }
        }
        speech = SpeechService(Recognizer(model, RATE), RATE).also { it.startListening(this) }
        Cacharro.setStatus("escuchando")
        Cacharro.log("🎙️ Escuchando. Di «${Cacharro.wakeWords(this).first()}»")
        goForeground("Escuchando · di «${Cacharro.wakeWords(this).first()}»")
    }

    // ---------- RecognitionListener (Vosk) ----------
    override fun onResult(hypothesis: String) {
        if (busy) return
        val heard = JSONObject(hypothesis).optString("text").trim()
        if (heard.isEmpty()) return
        val cmd = Cacharro.extractCommand(this, heard)
        when {
            cmd == null && System.currentTimeMillis() < awaitingUntil -> handle(heard)
            cmd == null -> Unit
            cmd.isEmpty() -> {
                awaitingUntil = System.currentTimeMillis() + 8000
                beep.startTone(ToneGenerator.TONE_PROP_BEEP, 150)
                Cacharro.log("👂 ¿Sí?")
            }
            else -> handle(cmd)
        }
    }

    override fun onFinalResult(hypothesis: String) = onResult(hypothesis)
    override fun onPartialResult(hypothesis: String) {}
    override fun onError(e: Exception) { Cacharro.log("⚠️ Micrófono: ${e.message}") }
    override fun onTimeout() {}

    private fun handle(command: String) {
        awaitingUntil = 0
        busy = true
        speech?.setPause(true)
        beep.startTone(ToneGenerator.TONE_PROP_ACK, 120)
        Cacharro.log("🗣️ Tú: $command")
        Cacharro.setStatus("pensando")
        goForeground("Pensando…")
        thread {
            val reply = Cacharro.ask(this, command)
            Cacharro.log("🤖 ${Cacharro.nombre(this)}: $reply")
            say(reply)
        }
    }

    private fun say(text: String) {
        Cacharro.setStatus("hablando")
        val t = tts
        if (t == null) { resume(); return }
        t.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(id: String?) {}
            override fun onDone(id: String?) = resume()
            @Deprecated("Deprecated in Java") override fun onError(id: String?) = resume()
        })
        if (t.speak(text, TextToSpeech.QUEUE_FLUSH, null, "r") != TextToSpeech.SUCCESS) resume()
    }

    private fun resume() {
        Thread.sleep(300)  // que no se oiga a sí mismo
        busy = false
        speech?.setPause(false)
        Cacharro.setStatus("escuchando")
        goForeground("Escuchando · di «${Cacharro.wakeWords(this).first()}»")
    }

    // ---------- notificación fija (obligatoria para escuchar en segundo plano) ----------
    private fun goForeground(text: String) {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "Escucha de Cacharro", NotificationManager.IMPORTANCE_LOW))
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val stop = PendingIntent.getService(this, 1, Intent(this, ListenService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_IMMUTABLE)
        val n = Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_mic)
            .setContentTitle(Cacharro.nombre(this))
            .setContentText(text)
            .setOngoing(true)
            .setContentIntent(open)
            .addAction(Notification.Action.Builder(null, "Dejar de escuchar", stop).build())
            .build()
        if (Build.VERSION.SDK_INT >= 29) startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
        else startForeground(1, n)
    }

    override fun onDestroy() {
        speech?.stop(); speech?.shutdown(); speech = null
        model?.close(); model = null
        tts?.shutdown(); tts = null
        wakeLock?.let { if (it.isHeld) it.release() }
        Cacharro.setStatus("apagado")
        Cacharro.log("⏹️ Escucha desactivada")
        super.onDestroy()
    }
}
