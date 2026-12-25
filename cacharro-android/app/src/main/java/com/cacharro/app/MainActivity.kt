package com.cacharro.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.ColorStateList
import android.graphics.Bitmap
import android.graphics.BitmapFactory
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
    private var gestoAt = -1.0
    private var prov = "gemini"
    private var voces = listOf<String>()
    private var lastAt = 0.0

    private companion object {
        const val REQ_PERMS = 1
        const val REQ_DICTATE = 2
        const val REQ_IMAGEN = 3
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
        mapOf(R.id.tabEsfera to "esfera", R.id.tabChat to "chat", R.id.tabListas to "listas", R.id.tabColor to "color", R.id.tabAjustes to "ajustes")
            .forEach { (id, name) -> findViewById<TextView>(id).setOnClickListener { showTab(name) } }

        // esfera: tocarla = hablar
        sphere.setOnClickListener { dictate() }
        findViewById<Button>(R.id.micBtn).setOnClickListener { dictate() }
        findViewById<Button>(R.id.callarBtn).setOnClickListener { Voz.callar() }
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
        prepararImagen()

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
        findViewById<Button>(R.id.addGmail).setOnClickListener { addGmail() }
        findViewById<Button>(R.id.loginG).setOnClickListener { login("google") }
        findViewById<Button>(R.id.loginM).setOnClickListener { login("outlook") }
        findViewById<TextView>(R.id.otraGmail).setOnClickListener {
            val box = findViewById<View>(R.id.gmailBox)
            val open = box.visibility != View.VISIBLE
            box.visibility = if (open) View.VISIBLE else View.GONE
            (it as TextView).text = (if (open) "▾" else "▸") + " Otra forma para Gmail: contraseña de aplicación (solo correo)"
        }

        applyColors(Cacharro.color(this), Cacharro.acento(this))
        for ((boton, campo, cual) in listOf(Triple(R.id.compraBtn, R.id.compraIn, "compra"), Triple(R.id.notaBtn, R.id.notaIn, "notas"))) {
            val e = findViewById<EditText>(campo)
            val pon = {
                val t = e.text.toString().trim()
                if (t.isNotEmpty()) listas({ e.setText("") }) {
                    Cacharro.cambiarLista(this, JSONObject().put("accion", "anadir").put("lista", cual).put("texto", t))
                }
            }
            findViewById<Button>(boton).setOnClickListener { pon() }
            e.setOnEditorActionListener { _, id, _ -> if (id == EditorInfo.IME_ACTION_DONE) { pon(); true } else false }
        }
        findViewById<Button>(R.id.compraLimpia).setOnClickListener {
            listas { Cacharro.cambiarLista(this, JSONObject().put("accion", "limpiar").put("lista", "compra")) }
        }
        findViewById<Button>(R.id.nombreBtn).setOnClickListener { guardarNombre() }
        pintaNombre()
        if (Cacharro.listenEnabled(this) && Cacharro.status == "apagado") startListening()
        showTab(if (Cacharro.server(this).isEmpty()) "ajustes" else "esfera")
        handleAssist(intent)
        handleConfig(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleAssist(intent)
        handleConfig(intent)
    }

    /** Set up from the PC over the USB cable (adb): the PC's address and key come as extras.
     *  Any app could send them too, so nothing is saved until the user says yes here. */
    private fun handleConfig(i: Intent?) {
        val srv = i?.getStringExtra("servidor")?.trim().orEmpty()
        val key = i?.getStringExtra("clave")?.trim().orEmpty()
        if (srv.isEmpty() || key.isEmpty()) return
        i?.removeExtra("servidor"); i?.removeExtra("clave")
        android.app.AlertDialog.Builder(this)
            .setTitle("Conectar con el PC")
            .setMessage("¿Conectar Cacharro con el ordenador en $srv?\n\nSolo di que sí si lo has pedido tú desde tu PC.")
            .setPositiveButton("Sí, conectar") { _, _ ->
                Cacharro.save(this, srv, key)
                findViewById<EditText>(R.id.server).setText(Cacharro.server(this).removePrefix("http://"))
                findViewById<EditText>(R.id.token).setText(Cacharro.token(this))
                showTab("ajustes")
                findViewById<Button>(R.id.saveBtn).performClick()  // tests the connection
            }
            .setNegativeButton("No", null)
            .show()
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
        val pages = mapOf("esfera" to R.id.pageEsfera, "chat" to R.id.pageChat, "listas" to R.id.pageListas, "color" to R.id.pageColor, "ajustes" to R.id.pageAjustes)
        val tabs = mapOf("esfera" to R.id.tabEsfera, "chat" to R.id.tabChat, "listas" to R.id.tabListas, "color" to R.id.tabColor, "ajustes" to R.id.tabAjustes)
        val c = Color.parseColor(Cacharro.color(this))
        pages.forEach { (n, id) -> findViewById<View>(id).visibility = if (n == name) View.VISIBLE else View.GONE }
        tabs.forEach { (n, id) ->
            val t = findViewById<TextView>(id)
            t.setTextColor(if (n == name) c else getColor(R.color.dim))
            t.setTypeface(null, if (n == name) android.graphics.Typeface.BOLD else android.graphics.Typeface.NORMAL)
        }
        if (name == "ajustes") loadAjustes()
        if (name == "listas") listas { Cacharro.listas(this) }
        if (name == "color") cargarHistorial()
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
        sphere.pregunta = Voz.pregunta
        status.text = when {
            dictating -> "Te escucho…"
            asking -> "Pensando…"
            talking -> "Hablando"
            st == "apagado" -> "Toca la esfera para hablar"
            st == "escuchando" -> "Di «oye ${Cacharro.nombre(this)}»"
            else -> st.replaceFirstChar { it.uppercase() } + "…"
        }
        findViewById<View>(R.id.callarBtn).visibility = if (sphere.state == "speaking") View.VISIBLE else View.GONE
        listenSw.isChecked = st != "apagado" && st != "error"
        log.text = Cacharro.lines.joinToString("\n")
        if (tab == "chat") scroll.post { scroll.fullScroll(View.FOCUS_DOWN) }
    }

    /** Cada 2 s: el color elegido en el PC y lo último que se ha hablado (también por voz en el PC). */
    private val poller = object : Runnable {
        override fun run() {
            if (Cacharro.server(this@MainActivity).isNotEmpty() && (tab == "esfera" || tab == "color")) thread {
                try {
                    val d = Cacharro.estado(this@MainActivity)
                    val c = d.optString("color"); val a = d.optString("acento")
                    val u = d.optJSONObject("ultimo")
                    runOnUiThread {
                        if (c.startsWith("#") && (c != Cacharro.color(this@MainActivity) || a != Cacharro.acento(this@MainActivity))) {
                            Cacharro.setColors(this@MainActivity, c, a); applyColors(c, a)
                        }
                        aplicarImagen(d)
                        reacciona(d)
                        d.optString("nombre").let { if (it.isNotBlank() && it != Cacharro.nombre(this@MainActivity)) { Cacharro.setNombre(this@MainActivity, it); pintaNombre() } }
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

    /** Lo que siente por lo último que le has dicho (se lo dice el PC). Al abrir la app no repite uno viejo. */
    private fun reacciona(d: JSONObject) {
        val o = d.optJSONArray("ojos")
        val ojos = if (o != null && o.length() == 4) FloatArray(4) { o.getDouble(it).toFloat() } else floatArrayOf()
        sphere.ojos = ojos; mini.ojos = ojos
        val g = d.optJSONObject("gesto") ?: return
        val at = g.optDouble("at", 0.0)
        if (gestoAt >= 0 && at > gestoAt) { sphere.reacciona(g.optString("que")); mini.reacciona(g.optString("que")) }
        gestoAt = at
    }

    /** Sin esperar a la próxima consulta: acaba de contestar. */
    private fun miraGesto() = thread {
        try { val d = Cacharro.estado(this); runOnUiThread { reacciona(d) } } catch (_: Exception) { }
    }

    private fun pintaNombre() {
        val n = Cacharro.nombre(this)
        findViewById<TextView>(R.id.nombre).text = n.uppercase()
        listenSw.text = "Escucha «oye $n» siempre"
        findViewById<EditText>(R.id.nombreIn).let { if (!it.hasFocus()) it.setText(n) }
        render()
    }

    /** El nombre se guarda en el PC: vale para los dos. */
    private fun guardarNombre() {
        val msg = findViewById<TextView>(R.id.nombreMsg)
        if (Cacharro.server(this).isEmpty()) { msg.text = "Primero conecta con el PC en Ajustes."; return }
        val n = findViewById<EditText>(R.id.nombreIn).text.toString()
        msg.text = "Guardando…"
        thread {
            val r = try {
                Cacharro.guardarAjustes(this, JSONObject().put("nombre", n))
                Cacharro.setNombre(this, Cacharro.estado(this).getString("nombre")); null
            } catch (e: Exception) { e.message ?: "Error" }
            runOnUiThread {
                if (r == null) { findViewById<EditText>(R.id.nombreIn).clearFocus(); pintaNombre(); msg.text = "✅ Ahora di «oye ${Cacharro.nombre(this)}»" } else msg.text = "❌ $r"
            }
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
        listOf(R.id.micBtn, R.id.callarBtn, R.id.sendBtn, R.id.saveBtn, R.id.saveServerBtn).forEach { findViewById<Button>(it).backgroundTintList = tint }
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

    // ---------- tu imagen en lugar de la esfera ----------
    private var imgVer = 0L
    private var bajando = false
    private var bocaPend = false  // colocando la boca: no pisarla con la del PC
    private var bocaJob: Runnable? = null

    @SuppressLint("ClickableViewAccessibility")
    private fun prepararImagen() {
        findViewById<Button>(R.id.imgElegir).setOnClickListener {
            if (Cacharro.server(this).isEmpty()) { toast("Primero conecta con el PC en Ajustes"); return@setOnClickListener }
            @Suppress("DEPRECATION")
            startActivityForResult(Intent.createChooser(Intent(Intent.ACTION_GET_CONTENT).setType("image/*").addCategory(Intent.CATEGORY_OPENABLE), "Elige una imagen"), REQ_IMAGEN)
        }
        findViewById<Button>(R.id.imgQuitar).setOnClickListener {
            orden("Has vuelto a la esfera. La imagen sigue en el historial", "imagen/quitar", JSONObject())
        }
        findViewById<Button>(R.id.bocaBuscar).setOnClickListener {
            imgMsg("Buscando la cara…"); orden("Cara encontrada. Arriba ves cómo habla", "imagen/boca", JSONObject().put("gemini", false))
        }
        findViewById<Button>(R.id.bocaGemini).setOnClickListener {
            imgMsg("Preguntando a Gemini…"); orden("Gemini ha encontrado la cara", "imagen/boca", JSONObject().put("gemini", true))
        }
        findViewById<Switch>(R.id.fondoSw).setOnClickListener {
            val q = (it as Switch).isChecked
            imgMsg("Un momento…"); orden(if (q) "Fondo quitado" else "La imagen lleva otra vez su fondo", "imagen/fondo", JSONObject().put("quitar", q))
        }
        findViewById<Button>(R.id.bocaQuitar).setOnClickListener { ponBoca(floatArrayOf()) }
        val bar = findViewById<android.widget.SeekBar>(R.id.bocaAncho)
        bar.setOnSeekBarChangeListener(object : android.widget.SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(b: android.widget.SeekBar, v: Int, user: Boolean) {
                if (user && sphere.boca.size == 3) ponBoca(floatArrayOf(sphere.boca[0], sphere.boca[1], (v + 4) / 100f))
            }
            override fun onStartTrackingTouch(b: android.widget.SeekBar) {}
            override fun onStopTrackingTouch(b: android.widget.SeekBar) {}
        })
        findViewById<android.widget.ImageView>(R.id.bocaImg).setOnTouchListener { v, ev ->
            val bmp = sphere.imagen
            if (ev.action == android.view.MotionEvent.ACTION_UP && bmp != null) {
                val k = minOf(v.width.toFloat() / bmp.width, v.height.toFloat() / bmp.height)
                val x = (ev.x - (v.width - bmp.width * k) / 2) / (bmp.width * k)
                val y = (ev.y - (v.height - bmp.height * k) / 2) / (bmp.height * k)
                if (x in 0f..1f && y in 0f..1f) ponBoca(floatArrayOf(x, y, (bar.progress + 4) / 100f))
            }
            true
        }
        // la última imagen, aunque el PC esté apagado
        val f = java.io.File(filesDir, "imagen.png")
        if (Cacharro.imagenVer(this) != 0L && f.exists()) BitmapFactory.decodeFile(f.path)?.let {
            imgVer = Cacharro.imagenVer(this); sphere.imagen = it; mini.imagen = it
        }
        leerBoca(org.json.JSONArray(Cacharro.imagenBoca(this)))
        pintaBoca()
    }

    private fun leerBoca(a: org.json.JSONArray?) {
        val b = if (a != null && a.length() == 3) FloatArray(3) { a.getDouble(it).toFloat() } else floatArrayOf()
        sphere.boca = b; mini.boca = b
    }

    /** Lo que dice el PC: qué imagen hay y dónde tiene la boca. La descarga solo si ha cambiado. */
    private fun aplicarImagen(d: JSONObject) {
        if (!d.has("imagen")) return
        aplicarPoses(d.optJSONObject("poses") ?: JSONObject())
        val ver = d.optLong("imagen")
        val boca = d.optJSONArray("boca") ?: org.json.JSONArray()
        if (ver == imgVer) {
            if (!bocaPend && boca.toString() != Cacharro.imagenBoca(this)) {
                Cacharro.setImagen(this, ver, boca.toString()); leerBoca(boca); pintaBoca()
            }
            return
        }
        if (ver == 0L) {
            imgVer = 0L; sphere.imagen = null; mini.imagen = null; leerBoca(null)
            Cacharro.setImagen(this, 0L, "[]"); java.io.File(filesDir, "imagen.png").delete(); pintaBoca()
            return
        }
        if (bajando) return
        bajando = true
        thread {
            val bytes = try { Cacharro.imagen(this) } catch (_: Exception) { null }
            val bmp = bytes?.let { BitmapFactory.decodeByteArray(it, 0, it.size) }
            if (bmp != null) java.io.File(filesDir, "imagen.png").writeBytes(bytes)
            runOnUiThread {
                bajando = false
                if (bmp != null) {
                    imgVer = ver; sphere.imagen = bmp; mini.imagen = bmp; leerBoca(boca)
                    Cacharro.setImagen(this, ver, boca.toString()); pintaBoca()
                }
            }
        }
    }

    // las imágenes para cada momento: se eligen en el PC; aquí se guardan para no bajarlas cada vez
    private var posesVer = ""
    private var posesBajando = false

    private fun aplicarPoses(p: JSONObject) {
        val ver = p.toString()
        if (ver == posesVer || posesBajando) return
        posesBajando = true
        thread {
            val dir = java.io.File(filesDir, "poses").apply { mkdirs() }
            val out = HashMap<String, SphereView.Pose>(); val usados = HashSet<String>(); val vistas = HashMap<String, Bitmap>(); var bien = true
            fun nums(a: org.json.JSONArray?) = FloatArray(a?.length() ?: 0) { a!!.getDouble(it).toFloat() }
            for (m in p.keys()) try {
                val q = p.getJSONObject(m); val id = q.getString("id"); val f = java.io.File(dir, "$id-${q.getLong("ver")}.png")
                usados += f.name
                if (!f.exists()) f.writeBytes(Cacharro.imagen(this, "imagenes/$id/entera"))
                val bmp = vistas[f.name] ?: BitmapFactory.decodeFile(f.path)
                if (bmp == null) { f.delete(); bien = false } else { vistas[f.name] = bmp; out[m] = SphereView.Pose(bmp, nums(q.optJSONArray("boca")), nums(q.optJSONArray("ojos"))) }
            } catch (_: Exception) { bien = false }  // se vuelve a intentar en la próxima consulta
            if (bien) dir.listFiles()?.filter { it.name !in usados }?.forEach { it.delete() }
            runOnUiThread { posesBajando = false; if (bien) posesVer = ver; sphere.poses = out; mini.poses = out }
        }
    }

    private fun pintaBoca() {
        val bmp = sphere.imagen
        findViewById<View>(R.id.bocaBox).visibility = if (bmp == null) View.GONE else View.VISIBLE
        if (bmp == null) return
        val m = bmp.copy(Bitmap.Config.ARGB_8888, true)
        val b = sphere.boca
        if (b.size == 3) {
            findViewById<android.widget.SeekBar>(R.id.bocaAncho).progress = Math.round(b[2] * 100) - 4
            val rx = b[2] * m.width / 2; val ry = maxOf(4f, rx * 0.4f)
            val box = android.graphics.RectF(b[0] * m.width - rx, b[1] * m.height - ry, b[0] * m.width + rx, b[1] * m.height + ry)
            val p = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply { style = android.graphics.Paint.Style.STROKE }
            val cv = android.graphics.Canvas(m); val u = maxOf(m.width, m.height) / 160f
            p.color = Color.BLACK; p.strokeWidth = u * 2; cv.drawOval(box, p)
            p.color = Color.parseColor(Cacharro.color(this)); p.strokeWidth = u; cv.drawOval(box, p)
        }
        findViewById<android.widget.ImageView>(R.id.bocaImg).setImageBitmap(m)
    }

    private fun imgMsg(t: String) { findViewById<TextView>(R.id.imgMsg).text = t }

    private fun ponBoca(b: FloatArray) {
        bocaPend = true
        sphere.boca = b; mini.boca = b; pintaBoca()
        bocaJob?.let { ui.removeCallbacks(it) }
        val job = Runnable {
            thread {
                val a = org.json.JSONArray(); b.forEach { a.put(Math.round(it * 10000) / 10000.0) }
                val err = try { Cacharro.guardarAjustes(this, JSONObject().put("boca", a)); null } catch (e: Exception) { e.message ?: "Error" }
                runOnUiThread {
                    if (sphere.boca === b) {
                        bocaPend = false
                        if (err == null) Cacharro.setImagen(this, imgVer, a.toString())
                    }
                    imgMsg(if (err != null) "❌ $err" else if (b.isEmpty()) "✅ Sin boca: la imagen se moverá al hablar" else "✅ Boca guardada. Arriba ves cómo queda al hablar")
                }
            }
        }
        bocaJob = job
        ui.postDelayed(job, 400)
    }

    private fun orden(ok: String, orden: String, datos: JSONObject) = imagenEnPc({ ok }) { Cacharro.imagenOrden(this, orden, datos) }

    private fun imagenEnPc(ok: (JSONObject) -> String, llamada: () -> JSONObject) {
        thread {
            try {
                val d = llamada()
                runOnUiThread {
                    bocaJob?.let { ui.removeCallbacks(it) }; bocaPend = false
                    aplicarImagen(d); pintaHistorial(d); imgMsg("✅ " + ok(d))
                }
            } catch (e: Exception) { runOnUiThread { imgMsg("❌ ${e.message}"); cargarHistorial() } }
        }
    }

    // el historial: las imágenes están en el PC; aquí solo sus miniaturas
    private val minis = HashMap<String, Bitmap>()

    private fun cargarHistorial() {
        if (Cacharro.server(this).isEmpty()) return
        thread {
            try { val d = Cacharro.imagenes(this); runOnUiThread { aplicarImagen(d); pintaHistorial(d) } } catch (_: Exception) { }
        }
    }

    private fun pintaHistorial(d: JSONObject) {
        val ids = d.optJSONArray("historial") ?: return
        val usada = d.optString("id")
        val sw = findViewById<Switch>(R.id.fondoSw)
        sw.isChecked = d.optBoolean("sin_fondo")
        sw.visibility = if (d.optBoolean("recortable")) View.VISIBLE else View.GONE
        findViewById<View>(R.id.histBox).visibility = if (ids.length() == 0) View.GONE else View.VISIBLE
        val fila = findViewById<android.widget.LinearLayout>(R.id.histList)
        fila.removeAllViews()
        for (i in 0 until ids.length()) {
            val id = ids.getString(i)
            val col = android.widget.LinearLayout(this).apply { orientation = android.widget.LinearLayout.VERTICAL; gravity = Gravity.CENTER_HORIZONTAL }
            val foto = android.widget.ImageView(this).apply {
                contentDescription = "Usar la imagen ${i + 1}" + if (id == usada) " (en uso)" else ""
                scaleType = android.widget.ImageView.ScaleType.FIT_CENTER
                setPadding(dp(6), dp(6), dp(6), dp(6))
                background = GradientDrawable().apply {
                    setColor(getColor(R.color.panel)); cornerRadius = dp(12).toFloat()
                    setStroke(dp(2), if (id == usada) Color.parseColor(Cacharro.color(this@MainActivity)) else getColor(R.color.line))
                }
                setOnClickListener { orden("Imagen cambiada", "imagenes/usar", JSONObject().put("id", id)) }
            }
            col.addView(foto, android.widget.LinearLayout.LayoutParams(dp(88), dp(88)))
            col.addView(Button(this, null, 0, R.style.Btn).apply {
                text = "Borrar"
                contentDescription = "Borrar la imagen ${i + 1}"
                setOnClickListener {
                    android.app.AlertDialog.Builder(this@MainActivity).setMessage("¿Borrar esta imagen del historial? No se puede deshacer.")
                        .setPositiveButton("Borrar") { _, _ -> orden("Imagen borrada", "imagenes/borrar", JSONObject().put("id", id)) }
                        .setNegativeButton("Cancelar", null).show()
                }
            })
            fila.addView(col, android.widget.LinearLayout.LayoutParams(-2, -2).apply { marginEnd = dp(8) })
            val clave = if (id == usada) "$id/${d.optLong("imagen")}" else id
            val ya = minis[clave]
            if (ya != null) foto.setImageBitmap(ya) else thread {
                try {
                    val b = Cacharro.imagen(this, "imagenes/$id/mini")
                    val bmp = BitmapFactory.decodeByteArray(b, 0, b.size)
                    // tras quitar o poner el fondo, la miniatura vieja ya no vale
                    if (bmp != null) runOnUiThread { minis[clave] = bmp; minis[id] = bmp; foto.setImageBitmap(bmp) }
                } catch (_: Exception) { }
            }
        }
    }

    private fun subirImagen(uri: Uri) {
        imgMsg("Quitando el fondo y buscando la cara…")
        imagenEnPc({ d ->
            "Imagen puesta" + (if (d.optBoolean("sin_fondo")) " y sin fondo. " else ". ") +
                if ((d.optJSONArray("boca")?.length() ?: 0) == 3) "He encontrado la boca" else "No encuentro la boca: tócala o prueba con Gemini"
        }) {
            val src = if (Build.VERSION.SDK_INT >= 28) android.graphics.ImageDecoder.decodeBitmap(android.graphics.ImageDecoder.createSource(contentResolver, uri)) { d, info, _ ->
                    d.allocator = android.graphics.ImageDecoder.ALLOCATOR_SOFTWARE
                    val k = 1000f / maxOf(info.size.width, info.size.height)
                    if (k < 1) d.setTargetSize(maxOf(1, (info.size.width * k).toInt()), maxOf(1, (info.size.height * k).toInt()))
                } else contentResolver.openInputStream(uri)!!.use { s -> BitmapFactory.decodeStream(s) } ?: throw IllegalStateException("No puedo abrir esa imagen")
            val out = java.io.ByteArrayOutputStream()
            src.compress(Bitmap.CompressFormat.PNG, 100, out)
            Cacharro.ponerImagen(this, android.util.Base64.encodeToString(out.toByteArray(), android.util.Base64.NO_WRAP))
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
        d.optJSONArray("cuentas")?.let { pintaCuentas(it) }
        d.optJSONArray("calendarios")?.let { pintaCals(it) }
        pintaIds(d.optBoolean("google_id"), d.optBoolean("outlook_id"))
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
        val sp = findViewById<Spinner>(R.id.voz)
        if (voces.isNotEmpty()) body.put("voz", voces[sp.selectedItemPosition.coerceIn(0, voces.size - 1)])
        ajustesMsg("Guardando…")
        thread {
            try {
                val d = Cacharro.guardarAjustes(this, body)
                runOnUiThread {
                    listOf(R.id.kGemini, R.id.kNvidia).forEach { findViewById<EditText>(it).setText("") }
                    fillAjustes(d); ajustesMsg("✅ Guardado en el PC")
                }
            } catch (e: Exception) { runOnUiThread { ajustesMsg("❌ ${e.message}") } }
        }
    }

    // ---------- correos ----------
    private fun correoMsg(t: String) { findViewById<TextView>(R.id.correoMsg).text = t }

    private fun pintaCuentas(cs: org.json.JSONArray) {
        val list = findViewById<android.widget.LinearLayout>(R.id.cuentasList)
        list.removeAllViews()
        if (cs.length() == 0) list.addView(TextView(this).apply { text = "Todavía no hay ningún correo."; setTextColor(getColor(R.color.dim)) })
        for (i in 0 until cs.length()) {
            val c = cs.getJSONObject(i)
            val correo = c.optString("correo")
            val outlook = c.optString("tipo") == "outlook"
            val row = android.widget.LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
            row.addView(TextView(this).apply {
                text = (if (outlook) "📨 " else "✉️ ") + correo + "\n" + (if (outlook) "Outlook" else "Gmail") + if (i == 0) " · principal" else ""
                setTextColor(getColor(R.color.text)); textSize = 14f
            }, android.widget.LinearLayout.LayoutParams(0, -2, 1f))
            row.addView(Button(this, null, 0, R.style.Btn).apply {
                text = "Quitar"
                setOnClickListener {
                    android.app.AlertDialog.Builder(this@MainActivity)
                        .setMessage("¿Quitar $correo de Cacharro?")
                        .setPositiveButton("Quitar") { _, _ -> quitarCorreo(correo) }
                        .setNegativeButton("Cancelar", null).show()
                }
            })
            list.addView(row)
        }
    }

    private fun quitarCorreo(correo: String) = thread {
        try { val d = Cacharro.quitarCorreo(this, correo); runOnUiThread { pintaCuentas(d.getJSONArray("cuentas")); correoMsg("Cuenta quitada") } }
        catch (e: Exception) { runOnUiThread { correoMsg("❌ ${e.message}") } }
    }

    private fun addGmail() {
        val g = findViewById<EditText>(R.id.gmail); val pw = findViewById<EditText>(R.id.gmailPw)
        val body = JSONObject().put("tipo", "gmail").put("correo", g.text.toString()).put("clave", pw.text.toString())
        correoMsg("Comprobando con Google…")
        thread {
            try {
                val d = Cacharro.anadirCorreo(this, body)
                runOnUiThread { g.setText(""); pw.setText(""); pintaCuentas(d.getJSONArray("cuentas")); correoMsg("✅ Cuenta añadida") }
            } catch (e: Exception) { runOnUiThread { correoMsg("❌ ${e.message}") } }
        }
    }

    /** One sign-in (opened in Chrome on the PC) connects the mail and the calendar of the account. */
    private fun login(tipo: String) {
        val t = findViewById<TextView>(R.id.msCode)
        t.text = "Abriendo ${if (tipo == "google") "Google" else "Microsoft"} en Chrome del PC…"
        thread {
            try {
                var d = Cacharro.anadirCorreo(this, JSONObject().put("tipo", tipo))
                runOnUiThread { pintaMs(d.getJSONObject("outlook")) }
                while (d.getJSONObject("outlook").optString("estado") == "esperando" && !isDestroyed) {
                    Thread.sleep(2500)
                    d = Cacharro.correos(this)
                    val o = d.getJSONObject("outlook")
                    runOnUiThread {
                        pintaMs(o)
                        if (o.optString("estado") != "esperando") { pintaCuentas(d.getJSONArray("cuentas")); pintaCals(d.getJSONArray("calendarios")) }
                    }
                }
            } catch (e: Exception) { runOnUiThread { t.text = "❌ ${e.message}" } }
        }
    }

    private fun pintaIds(g: Boolean, m: Boolean) {
        findViewById<TextView>(R.id.idsHint).text =
            "IDs de aplicación (se ponen una vez en el PC): Google " + (if (g) "✓" else "sin poner") + " · Microsoft " + (if (m) "✓" else "sin poner")
    }

    private fun pintaMs(o: JSONObject) {
        val t = findViewById<TextView>(R.id.msCode)
        when (o.optString("estado")) {
            "esperando" -> t.text = "Se ha abierto ${if (o.optString("tipo") == "google") "Google" else "Microsoft"} en Chrome del PC: entra en tu cuenta y acepta allí."
            "hecho" -> t.text = "✅ Conectada ${o.optString("cuenta")} (correo y calendario)"
            "error" -> t.text = "❌ ${o.optString("mensaje")}"
        }
    }

    // ---------- calendario ----------
    private fun pintaCals(cs: org.json.JSONArray) {
        val list = findViewById<android.widget.LinearLayout>(R.id.calsList)
        list.removeAllViews()
        if (cs.length() == 0) list.addView(TextView(this).apply { text = "Todavía no hay ningún calendario."; setTextColor(getColor(R.color.dim)) })
        for (i in 0 until cs.length()) {
            val c = cs.getJSONObject(i)
            val cuenta = c.optString("cuenta"); val tipo = c.optString("tipo")
            val row = android.widget.LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
            row.addView(TextView(this).apply {
                text = "📅 $cuenta\n" + if (tipo == "google") "Google Calendar" else "Outlook"
                setTextColor(getColor(R.color.text)); textSize = 14f
            }, android.widget.LinearLayout.LayoutParams(0, -2, 1f))
            row.addView(Button(this, null, 0, R.style.Btn).apply {
                text = "Quitar"
                setOnClickListener {
                    android.app.AlertDialog.Builder(this@MainActivity)
                        .setMessage("¿Desconectar el calendario de $cuenta?")
                        .setPositiveButton("Quitar") { _, _ ->
                            thread {
                                try { val d = Cacharro.quitarCalendario(this@MainActivity, tipo, cuenta); runOnUiThread { pintaCals(d.getJSONArray("calendarios")) } }
                                catch (e: Exception) { runOnUiThread { toast(e.message ?: "Error") } }
                            }
                        }
                        .setNegativeButton("Cancelar", null).show()
                }
            })
            list.addView(row)
        }
    }

    // ---------- listas (viven en el PC) ----------
    private fun listas(ok: () -> Unit = {}, llamada: () -> JSONObject) {
        val msg = findViewById<TextView>(R.id.listasMsg)
        thread {
            try { val d = llamada(); runOnUiThread { msg.text = ""; ok(); pintaListas(d) } }
            catch (e: java.io.IOException) { runOnUiThread { msg.text = "No llego al PC. ¿Está encendido y conectado?" } }
            catch (e: Exception) { runOnUiThread { msg.text = e.message ?: "Algo ha fallado." } }
        }
    }

    private fun pintaListas(d: JSONObject) {
        var hechas = false
        for ((id, cual) in listOf(R.id.compraList to "compra", R.id.notasList to "notas")) {
            val list = findViewById<android.widget.LinearLayout>(id)
            val xs = d.getJSONArray(cual)
            list.removeAllViews()
            if (xs.length() == 0) list.addView(TextView(this).apply { text = if (cual == "compra") "No hay nada apuntado." else "Todavía no hay notas."; setTextColor(getColor(R.color.dim)) })
            for (i in 0 until xs.length()) {
                val x = xs.getJSONObject(i)
                val hecho = x.optBoolean("hecho"); hechas = hechas || (hecho && cual == "compra")
                val orden = { a: String -> JSONObject().put("accion", a).put("id", x.getInt("id")) }
                val row = android.widget.LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
                val t: TextView = if (cual == "compra") android.widget.CheckBox(this).apply {
                    isChecked = hecho; buttonTintList = ColorStateList.valueOf(Color.parseColor(Cacharro.color(this@MainActivity)))
                    setOnClickListener { listas { Cacharro.cambiarLista(this@MainActivity, orden("marcar").put("hecho", isChecked)) } }
                } else TextView(this)
                t.text = x.optString("texto"); t.textSize = 16f
                t.setTextColor(getColor(if (hecho) R.color.dim else R.color.text))
                if (hecho) t.paintFlags = t.paintFlags or android.graphics.Paint.STRIKE_THRU_TEXT_FLAG
                row.addView(t, android.widget.LinearLayout.LayoutParams(0, -2, 1f))
                row.addView(Button(this, null, 0, R.style.Btn).apply {
                    text = "✕"; contentDescription = "Quitar ${x.optString("texto")}"
                    setOnClickListener { listas { Cacharro.cambiarLista(this@MainActivity, orden("quitar")) } }
                })
                list.addView(row)
            }
        }
        findViewById<View>(R.id.compraLimpia).visibility = if (hechas) View.VISIBLE else View.GONE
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
        if (requestCode == REQ_IMAGEN) { data?.data?.takeIf { resultCode == RESULT_OK }?.let { subirImagen(it) }; return }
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
            Cacharro.log("🤖 ${Cacharro.nombre(this)}: $reply")
            runOnUiThread { showExchange(text, reply) }
            miraGesto()
            if (speak) {
                talking = true
                runOnUiThread { render() }
                Voz.decir(this, reply, tts) { runOnUiThread { talking = false; render() } }
            } else runOnUiThread { render() }
        }
    }

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()
    private fun toast(t: String) = Toast.makeText(this, t, Toast.LENGTH_LONG).show()
}
