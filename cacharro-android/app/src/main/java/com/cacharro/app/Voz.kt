package com.cacharro.app

import android.content.Context
import android.media.MediaPlayer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import java.io.File
import kotlin.concurrent.thread

/** Habla con la misma voz que el PC; si no llega, con la del propio móvil. */
object Voz {
    private var turno = 0
    private var player: MediaPlayer? = null
    private var tts: TextToSpeech? = null
    private var fin: (() -> Unit)? = null
    /** Lo que está diciendo acaba en pregunta. */
    @Volatile var pregunta = false

    /** Bloquea mientras trae la voz: úsala fuera del hilo principal. alAcabar se llama una sola vez. */
    fun decir(ctx: Context, texto: String, reserva: TextToSpeech?, alAcabar: () -> Unit) {
        callar()
        val limpio = hablable(texto)
        pregunta = limpio.trimEnd().endsWith("?")
        val t = synchronized(this) { fin = alAcabar; ++turno }
        if (limpio.isEmpty()) { acaba(t); return }
        val f = File(ctx.cacheDir, "voz$t.mp3")
        val ok = try { f.writeBytes(Cacharro.voz(ctx, limpio)); true } catch (_: Exception) { false }
        try {
            synchronized(this) {
                if (t != turno) return  // lo han callado mientras llegaba
                if (ok) {
                    player = MediaPlayer().apply {
                        setDataSource(f.path)
                        setOnCompletionListener { acaba(t) }
                        setOnErrorListener { _, _, _ -> acaba(t); true }
                        prepare(); start()
                    }
                    return
                }
            }
        } catch (_: Exception) {
        } finally { f.delete() }
        conReserva(limpio, reserva, t)
    }

    private fun conReserva(texto: String, r: TextToSpeech?, t: Int) {
        if (r == null) { acaba(t); return }
        synchronized(this) { tts = r }
        r.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(id: String?) {}
            override fun onDone(id: String?) = acaba(t)
            @Deprecated("Deprecated in Java") override fun onError(id: String?) = acaba(t)
        })
        if (r.speak(texto, TextToSpeech.QUEUE_FLUSH, null, "r$t") != TextToSpeech.SUCCESS) acaba(t)
    }

    /** Deja de hablar ahora mismo. */
    fun callar() = acaba(synchronized(this) { turno })

    private fun acaba(t: Int) {
        val f = synchronized(this) {
            if (t != turno) return
            turno++
            try { player?.release() } catch (_: Exception) { }
            player = null
            try { tts?.stop() } catch (_: Exception) { }
            tts = null
            fin.also { fin = null }
        }
        if (f != null) thread { f() }
    }

    /** Sin emojis, asteriscos ni enlaces (para la voz de reserva; el PC también lo limpia). */
    fun hablable(t: String): String {
        val s = t.replace(Regex("!?\\[([^\\]]*)\\]\\([^)]*\\)"), "$1")
            .replace(Regex("https?://\\S+"), "un enlace")
            .replace(Regex("(?m)^[ \\t]*(?:[-*•–—]|\\d{1,2}[.)])[ \\t]+"), "")
            .replace(Regex("[*_`~#|<>\\\\{}\\[\\]^•]"), " ")
            .replace(Regex("(?!°)[\\p{So}\\p{Sk}\\p{Cf}\\p{Cs}\\p{Co}\\p{Me}\\x{FE00}-\\x{FE0F}]"), "")
            .replace(Regex("(?<=[^\\s.,;:!?…])[ \\t]*\\n\\s*"), ". ")
        return s.replace(Regex("\\s+"), " ").replace(Regex(" ([.,;:!?…])"), "$1").trim()
    }
}
