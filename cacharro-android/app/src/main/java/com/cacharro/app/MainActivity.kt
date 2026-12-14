package com.cacharro.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.speech.RecognizerIntent
import android.speech.tts.TextToSpeech
import android.view.View
import android.view.inputmethod.EditorInfo
import android.widget.Button
import android.widget.EditText
import android.widget.ScrollView
import android.widget.Switch
import android.widget.TextView
import android.widget.Toast
import java.util.Locale
import kotlin.concurrent.thread

class MainActivity : Activity() {

    private lateinit var status: TextView
    private lateinit var log: TextView
    private lateinit var scroll: ScrollView
    private lateinit var listenSw: Switch
    private lateinit var settings: View
    private lateinit var orb: View
    private var tts: TextToSpeech? = null
    private val refresh: () -> Unit = { render() }

    private companion object {
        const val REQ_PERMS = 1
        const val REQ_DICTATE = 2
    }

    @SuppressLint("BatteryLife")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        status = findViewById(R.id.status)
        log = findViewById(R.id.log)
        scroll = findViewById(R.id.scroll)
        listenSw = findViewById(R.id.listenSw)
        settings = findViewById(R.id.settings)
        orb = findViewById(R.id.orb)
        val server = findViewById<EditText>(R.id.server)
        val token = findViewById<EditText>(R.id.token)
        val msg = findViewById<EditText>(R.id.msg)

        server.setText(Cacharro.server(this).removePrefix("http://"))
        token.setText(Cacharro.token(this))
        settings.visibility = if (Cacharro.server(this).isEmpty()) View.VISIBLE else View.GONE
        tts = TextToSpeech(this) { if (it == TextToSpeech.SUCCESS) tts?.language = Locale("es", "ES") }

        findViewById<Button>(R.id.settingsBtn).setOnClickListener {
            settings.visibility = if (settings.visibility == View.VISIBLE) View.GONE else View.VISIBLE
        }
        findViewById<Button>(R.id.saveBtn).setOnClickListener {
            Cacharro.save(this, server.text.toString(), token.text.toString())
            Cacharro.log("🔌 Probando conexión con ${Cacharro.server(this)}…")
            thread {
                val ok = try { Cacharro.ping(this); null } catch (e: Exception) { e.message ?: e.javaClass.simpleName }
                runOnUiThread {
                    if (ok == null) {
                        Cacharro.log("✅ Conectado con el portátil")
                        settings.visibility = View.GONE
                    } else Cacharro.log("❌ No conecta: $ok")
                }
            }
        }
        findViewById<Button>(R.id.batteryBtn).setOnClickListener {
            val pm = getSystemService(POWER_SERVICE) as PowerManager
            if (pm.isIgnoringBatteryOptimizations(packageName)) toast("Ya está: Android no cerrará Cacharro")
            else startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
        }

        listenSw.setOnCheckedChangeListener { _, on ->
            if (on == (Cacharro.status != "apagado" && Cacharro.status != "error")) return@setOnCheckedChangeListener
            if (on) startListening() else ListenService.stop(this)
        }

        val send = {
            val text = msg.text.toString().trim()
            if (text.isNotEmpty()) { msg.setText(""); askServer(text, speak = false) }
        }
        findViewById<Button>(R.id.sendBtn).setOnClickListener { send() }
        msg.setOnEditorActionListener { _, id, _ -> if (id == EditorInfo.IME_ACTION_SEND) { send(); true } else false }
        findViewById<Button>(R.id.micBtn).setOnClickListener { dictate() }

        // Volver a activar la escucha si estaba activada (p. ej. tras reiniciar el móvil)
        if (Cacharro.listenEnabled(this) && Cacharro.status == "apagado") startListening()
        handleAssist(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleAssist(intent)
    }

    /** Abierto con el gesto de asistente del móvil: empezar a dictar directamente. */
    private fun handleAssist(i: Intent?) {
        if (i?.action == Intent.ACTION_ASSIST) dictate()
    }

    override fun onResume() {
        super.onResume()
        Cacharro.listen(refresh)
        render()
    }

    override fun onPause() {
        Cacharro.unlisten(refresh)
        super.onPause()
    }

    override fun onDestroy() {
        tts?.shutdown()
        super.onDestroy()
    }

    private fun render() {
        val st = Cacharro.status
        status.text = when (st) {
            "apagado" -> "Escucha desactivada · usa 🎤 o escribe"
            "escuchando" -> "Escuchando · di «${Cacharro.wakeWords(this).first()}»"
            else -> st.replaceFirstChar { it.uppercase() } + "…"
        }
        orb.alpha = if (st == "apagado" || st == "error") 0.35f else 1f
        listenSw.isChecked = st != "apagado" && st != "error"
        log.text = Cacharro.lines.joinToString("\n")
        scroll.post { scroll.fullScroll(View.FOCUS_DOWN) }
    }

    private fun startListening() {
        if (Cacharro.server(this).isEmpty()) {
            toast("Primero pon la dirección y la clave del portátil")
            settings.visibility = View.VISIBLE
            listenSw.isChecked = false
            return
        }
        val needed = mutableListOf(Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= 33) needed += Manifest.permission.POST_NOTIFICATIONS
        val missing = needed.filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
        if (missing.isNotEmpty()) requestPermissions(missing.toTypedArray(), REQ_PERMS)
        else ListenService.start(this)
    }

    override fun onRequestPermissionsResult(code: Int, perms: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(code, perms, results)
        if (code != REQ_PERMS) return
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) ListenService.start(this)
        else { toast("Sin permiso de micrófono no puedo escucharte"); listenSw.isChecked = false }
    }

    // ---------- botón 🎤: dictado de Google (más preciso para órdenes largas) ----------
    private fun dictate() {
        val i = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "es-ES")
            .putExtra(RecognizerIntent.EXTRA_PROMPT, "¿Qué necesitas?")
        try { startActivityForResult(i, REQ_DICTATE) } catch (e: Exception) { toast("Este móvil no tiene dictado por voz") }
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == REQ_DICTATE && resultCode == RESULT_OK) {
            val text = data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull()
            if (!text.isNullOrBlank()) askServer(text, speak = true)
        }
    }

    private fun askServer(text: String, speak: Boolean) {
        Cacharro.log("🗣️ Tú: $text")
        thread {
            val reply = Cacharro.ask(this, text)
            Cacharro.log("🤖 Cacharro: $reply")
            if (speak) tts?.speak(reply, TextToSpeech.QUEUE_FLUSH, null, "r")
        }
    }

    private fun toast(t: String) = Toast.makeText(this, t, Toast.LENGTH_LONG).show()
}
