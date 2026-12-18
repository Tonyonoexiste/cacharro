package com.cacharro.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.speech.RecognizerIntent
import android.speech.tts.TextToSpeech
import android.view.Gravity
import android.view.View
import android.view.inputmethod.EditorInfo
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.EditText
import android.widget.GridLayout
import android.widget.ScrollView
import android.widget.Spinner
import android.widget.Switch
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject
import java.util.Locale
import kotlin.concurrent.thread

class MainActivity : Activity() {

    private lateinit var status: TextView
    private lateinit var log: TextView
    private lateinit var scroll: ScrollView
    private lateinit var listenSw: Switch
    private lateinit var sphere: SphereView
    private lateinit var mini: SphereView
    private lateinit var dijiste: TextView
    private lateinit var respuesta: TextView
    private var tts: TextToSpeech? = null
    private val refresh: () -> Unit = { render() }
    private val ui = Handler(Looper.getMainLooper())
    private var dictating = false
    private var talking = false
    private var asking = false
    private var tab = "esfera"
    private var prov = "gemini"
    private var voces = listOf<String>()
    private var lastAt = 0.0

    private companion object {
        const val REQ_PERMS = 1
        const val REQ_DICTATE = 2
        val PALETAS = listOf(
            Triple("Cian", "#00e5ff", "#ff9a1e"), Triple("Rojo", "#ff2a1f", "#ff9a1e"), Triple("Azul", "#2f7bff", "#00e5ff"),
            Triple("Verde", "#1eff8c", "#ffd21e"), Triple("Morado", "#b44bff", "#ff4fd8"), Triple("Naranja", "#ff8a1e", "#ffd21e"),
            Triple("Dorado", "#ffc21e", "#ff6a1e"), Triple("Rosa", "#ff4fa3", "#8a5cff"), Triple("Blanco", "#dfe9f0", "#00e5ff"),
        )
    }

    @SuppressLint("BatteryLife")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        status = findViewById(R.id.status)
        log = findViewById(R.id.log)
        scroll = findViewById(R.id.scroll)
        listenSw = findViewById(R.id.listenSw)
        sphere = findViewById(R.id.sphere)
        mini = findViewById(R.id.miniSphere)
        dijiste = findViewById(R.id.dijiste)
        respuesta = findViewById(R.id.respuesta)
        mini.state = "speaking"
        tts = TextToSpeech(this) { if (it == TextToSpeech.SUCCESS) tts?.language = Locale("es", "ES") }

        // pestañas
        mapOf(R.id.tabEsfera to "esfera", R.id.tabChat to "chat", R.id.tabColor to "color", R.id.tabAjustes to "ajustes")
            .forEach { (id, name) -> findViewById<TextView>(id).setOnClickListener { showTab(name) } }

        // esfera: tocarla = hablar
        sphere.setOnClickListener { dictate() }
        findViewById<Button>(R.id.micBtn).setOnClickListener { dictate() }
        listenSw.setOnCheckedChangeListener { _, on ->
            if (on == (Cacharro.status != "apagado" && Cacharro.status != "error")) return@setOnCheckedChangeListener
            if (on) startListening() else ListenService.stop(this)
        }

        // chat
        val msg = findViewById<EditText>(R.id.msg)
        val send = {
            val text = msg.text.toString().trim()
            if (text.isNotEmpty()) { msg.setText(""); askServer(text, speak = false) }
        }
        findViewById<Button>(R.id.sendBtn).setOnClickListener { send() }
        msg.setOnEditorActionListener { _, id, _ -> if (id == EditorInfo.IME_ACTION_SEND) { send(); true } else false }

        // color
        buildSwatches()

        // ajustes: conexión
        val server = findViewById<EditText>(R.id.server)
        val token = findViewById<EditText>(R.id.token)
        server.setText(Cacharro.server(this).removePrefix("http://"))
        token.setText(Cacharro.token(this))
        findViewById<Button>(R.id.saveBtn).setOnClickListener {
            Cacharro.save(this, server.text.toString(), token.text.toString())
            ajustesMsg("Probando conexión…")
            thread {
                val err = try { Cacharro.ping(this); null } catch (e: Exception) { e.message ?: e.javaClass.simpleName }
                runOnUiThread {
                    if (err == null) { ajustesMsg("✅ Conectado con el PC"); Cacharro.log("✅ Conectado con el PC"); loadAjustes() }
                    else ajustesMsg("❌ No conecta: $err")
                }
            }
        }
        findViewById<Button>(R.id.batteryBtn).setOnClickListener {
            val pm = getSystemService(POWER_SERVICE) as PowerManager
            if (pm.isIgnoringBatteryOptimizations(packageName)) toast("Ya está: Android no cerrará Cacharro")
            else startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
        }
        // ajustes del PC
        findViewById<Button>(R.id.provGemini).setOnClickListener { setProv("gemini") }
        findViewById<Button>(R.id.provNvidia).setOnClickListener { setProv("nvidia") }
        findViewById<Button>(R.id.saveServerBtn).setOnClickListener { saveAjustes() }

        applyColors(Cacharro.color(this), Cacharro.acento(this))
        if (Cacharro.listenEnabled(this) && Cacharro.status == "apagado") startListening()
        showTab(if (Cacharro.server(this).isEmpty()) "ajustes" else "esfera")
        handleAssist(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleAssist(intent)
    }

    /** Abierto con el gesto de asistente del móvil: empezar a dictar directamente. */
    private fun handleAssist(i: Intent?) {
        if (i?.action == Intent.ACTION_ASSIST) { showTab("esfera"); dictate() }
    }

    override fun onResume() {
        super.onResume()
        Cacharro.listen(refresh)
        render()
        ui.post(poller)
    }

    override fun onPause() {
        Cacharro.unlisten(refresh)
        ui.removeCallbacks(poller)
        super.onPause()
    }

    override fun onDestroy() {
        tts?.shutdown()
        super.onDestroy()
    }

    // ---------- pestañas ----------
    private fun showTab(name: String) {
        tab = name
        val pages = mapOf("esfera" to R.id.pageEsfera, "chat" to R.id.pageChat, "color" to R.id.pageColor, "ajustes" to R.id.pageAjustes)
        val tabs = mapOf("esfera" to R.id.tabEsfera, "chat" to R.id.tabChat, "color" to R.id.tabColor, "ajustes" to R.id.tabAjustes)
        val c = Color.parseColor(Cacharro.color(this))
        pages.forEach { (n, id) -> findViewById<View>(id).visibility = if (n == name) View.VISIBLE else View.GONE }
        tabs.forEach { (n, id) ->
            val t = findViewById<TextView>(id)
            t.setTextColor(if (n == name) c else getColor(R.color.dim))
            t.setTypeface(null, if (n == name) android.graphics.Typeface.BOLD else android.graphics.Typeface.NORMAL)
        }
        if (name == "ajustes") loadAjustes()
        if (name == "chat") scroll.post { scroll.fullScroll(View.FOCUS_DOWN) }
    }

    // ---------- estado y esfera ----------
    private fun render() {
        val st = Cacharro.status
        sphere.state = when {
            dictating -> "hearing"
            asking -> "thinking"
            talking -> "speaking"
            st == "pensando" -> "thinking"
            st == "hablando" -> "speaking"
            st == "apagado" -> "idle"
            st == "error" -> "error"
            st == "preparando" || st == "descargando voz" -> "starting"
            else -> "idle"
        }
        status.text = when {
            dictating -> "Te escucho…"
            asking -> "Pensando…"
            talking -> "Hablando"
            st == "apagado" -> "Toca la esfera para hablar"
            st == "escuchando" -> "Di «oye cacharro»"
            else -> st.replaceFirstChar { it.uppercase() } + "…"
        }
        listenSw.isChecked = st != "apagado" && st != "error"
        log.text = Cacharro.lines.joinToString("\n")
        if (tab == "chat") scroll.post { scroll.fullScroll(View.FOCUS_DOWN) }
    }

    /** Cada 2 s: el color elegido en el PC y lo último que se ha hablado (también por voz en el PC). */
    private val poller = object : Runnable {
        override fun run() {
            if (Cacharro.server(this@MainActivity).isNotEmpty() && tab == "esfera") thread {
                try {
                    val d = Cacharro.estado(this@MainActivity)
                    val c = d.optString("color"); val a = d.optString("acento")
                    val u = d.optJSONObject("ultimo")
                    runOnUiThread {
                        if (c.startsWith("#") && (c != Cacharro.color(this@MainActivity) || a != Cacharro.acento(this@MainActivity))) {
                            Cacharro.setColors(this@MainActivity, c, a); applyColors(c, a)
                        }
                        val at = u?.optDouble("at", 0.0) ?: 0.0
                        if (u != null && at != lastAt) {
                            lastAt = at
                            showExchange(u.optString("tu"), u.optString("cacharro"))
                        }
                    }
                } catch (_: Exception) { }
            }
            ui.postDelayed(this, 2000)
        }
    }

    private fun showExchange(tu: String, ca: String) {
        dijiste.text = if (tu.isNotBlank()) "«$tu»" else ""
        respuesta.text = ca
    }

    // ---------- color ----------
    private fun applyColors(c: String, a: String) {
        val ci = Color.parseColor(c); val ai = Color.parseColor(a)
        sphere.setColors(ci, ai); mini.setColors(ci, ai)
        findViewById<TextView>(R.id.nombre).setTextColor(ci)
        status.setTextColor(ci)
        findViewById<View>(R.id.tabLine).setBackgroundColor(Color.argb(90, Color.red(ci), Color.green(ci), Color.blue(ci)))
        val tint = ColorStateList.valueOf(ci)
        listOf(R.id.micBtn, R.id.sendBtn, R.id.saveBtn, R.id.saveServerBtn).forEach { findViewById<Button>(it).backgroundTintList = tint }
        val grid = findViewById<GridLayout>(R.id.swatches)
        for (i in 0 until grid.childCount) {
            val v = grid.getChildAt(i)
            (v.background as? GradientDrawable)?.setStroke(dp(2), if (v.tag == c) ci else getColor(R.color.line))
        }
        if (::status.isInitialized) showTab(tab)
    }

    private fun buildSwatches() {
        val grid = findViewById<GridLayout>(R.id.swatches)
        for ((name, c, a) in PALETAS) {
            val ci = Color.parseColor(c)
            val b = TextView(this).apply {
                text = "●\n$name"
                gravity = Gravity.CENTER
                textSize = 13f
                setTextColor(getColor(R.color.text))
                tag = c
                background = GradientDrawable().apply { setColor(getColor(R.color.panel)); cornerRadius = dp(12).toFloat(); setStroke(dp(2), getColor(R.color.line)) }
                setPadding(0, dp(14), 0, dp(14))
                setOnClickListener { pickColor(c, a) }
            }
            val sp = android.text.SpannableString(b.text)
            sp.setSpan(android.text.style.ForegroundColorSpan(ci), 0, 1, 0)
            sp.setSpan(android.text.style.RelativeSizeSpan(2.2f), 0, 1, 0)
            b.text = sp
            grid.addView(b, GridLayout.LayoutParams(GridLayout.spec(GridLayout.UNDEFINED, 1f), GridLayout.spec(GridLayout.UNDEFINED, 1f)).apply {
                width = 0; setMargins(dp(5), dp(5), dp(5), dp(5))
            })
        }
    }

    private fun pickColor(c: String, a: String) {
        Cacharro.setColors(this, c, a)
        applyColors(c, a)
        if (Cacharro.server(this).isNotEmpty()) thread {
            try { Cacharro.guardarAjustes(this, JSONObject().put("color", c).put("acento", a)) } catch (_: Exception) { }
        }
    }

    // ---------- ajustes del PC ----------
    private fun setProv(p: String) {
        prov = p
        val c = Color.parseColor(Cacharro.color(this))
        for ((id, name) in listOf(R.id.provGemini to "gemini", R.id.provNvidia to "nvidia")) {
            val b = findViewById<Button>(id)
            b.setTextColor(if (name == p) Color.parseColor("#04131C") else getColor(R.color.text))
            b.backgroundTintList = ColorStateList.valueOf(if (name == p) c else Color.TRANSPARENT)
        }
    }

    private fun ajustesMsg(t: String) { findViewById<TextView>(R.id.ajustesMsg).text = t }

    private fun loadAjustes() {
        if (Cacharro.server(this).isEmpty()) { ajustesMsg("Primero pon la dirección y la clave del PC."); return }
        thread {
            try {
                val d = Cacharro.ajustes(this)
                runOnUiThread { fillAjustes(d) }
            } catch (e: Exception) { runOnUiThread { ajustesMsg("No puedo leer los ajustes del PC: ${e.message}") } }
        }
    }

    private fun fillAjustes(d: JSONObject) {
        setProv(d.optString("proveedor", "gemini"))
        val claves = d.optJSONObject("claves")
        findViewById<TextView>(R.id.hintGemini).text = "Clave de Gemini " + (claves?.optString("gemini")?.takeIf { it.isNotEmpty() }?.let { "(guardada $it)" } ?: "(sin clave)")
        findViewById<TextView>(R.id.hintNvidia).text = "Clave de NVIDIA " + (claves?.optString("nvidia")?.takeIf { it.isNotEmpty() }?.let { "(guardada $it)" } ?: "(sin clave)")
        findViewById<EditText>(R.id.gmail).setText(d.optString("gmail"))
        findViewById<TextView>(R.id.hintGmail).text = "Contraseña de aplicación" + if (d.optBoolean("gmail_clave")) " (guardada)" else " (myaccount.google.com/apppasswords)"
        val v = d.optJSONObject("voces")
        if (v != null) {
            voces = v.keys().asSequence().toList()
            val sp = findViewById<Spinner>(R.id.voz)
            sp.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, voces.map { v.optString(it) })
            sp.setSelection(voces.indexOf(d.optString("voz")).coerceAtLeast(0))
        }
        ajustesMsg("")
    }

    private fun saveAjustes() {
        val body = JSONObject()
            .put("proveedor", prov)
            .put("clave_gemini", findViewById<EditText>(R.id.kGemini).text.toString())
            .put("clave_nvidia", findViewById<EditText>(R.id.kNvidia).text.toString())
            .put("gmail", findViewById<EditText>(R.id.gmail).text.toString())
            .put("gmail_clave", findViewById<EditText>(R.id.gmailPw).text.toString())
        val sp = findViewById<Spinner>(R.id.voz)
        if (voces.isNotEmpty()) body.put("voz", voces[sp.selectedItemPosition.coerceIn(0, voces.size - 1)])
        ajustesMsg("Guardando…")
        thread {
            try {
                val d = Cacharro.guardarAjustes(this, body)
                runOnUiThread {
                    listOf(R.id.kGemini, R.id.kNvidia, R.id.gmailPw).forEach { findViewById<EditText>(it).setText("") }
                    fillAjustes(d); ajustesMsg("✅ Guardado en el PC")
                }
            } catch (e: Exception) { runOnUiThread { ajustesMsg("❌ ${e.message}") } }
        }
    }

    // ---------- escucha ----------
    private fun startListening() {
        if (Cacharro.server(this).isEmpty()) {
            toast("Primero pon la dirección y la clave del PC")
            showTab("ajustes")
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

    // ---------- hablar: dictado de Google ----------
    private fun dictate() {
        val i = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "es-ES")
            .putExtra(RecognizerIntent.EXTRA_PROMPT, "¿Qué necesitas?")
        try { dictating = true; render(); startActivityForResult(i, REQ_DICTATE) }
        catch (e: Exception) { dictating = false; render(); toast("Este móvil no tiene dictado por voz") }
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != REQ_DICTATE) return
        dictating = false
        render()
        if (resultCode == RESULT_OK) {
            val text = data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull()
            if (!text.isNullOrBlank()) askServer(text, speak = true)
        }
    }

    private fun askServer(text: String, speak: Boolean) {
        Cacharro.log("🗣️ Tú: $text")
        showExchange(text, "…")
        asking = true
        render()
        thread {
            val reply = Cacharro.ask(this, text)
            asking = false
            Cacharro.log("🤖 Cacharro: $reply")
            runOnUiThread { showExchange(text, reply) }
            if (speak) {
                talking = true
                runOnUiThread { render() }
                tts?.speak(reply, TextToSpeech.QUEUE_FLUSH, null, "r")
                ui.postDelayed({ talking = false; render() }, (1500 + reply.length * 65L).coerceAtMost(20000))
            } else runOnUiThread { render() }
        }
    }

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()
    private fun toast(t: String) = Toast.makeText(this, t, Toast.LENGTH_LONG).show()
}
