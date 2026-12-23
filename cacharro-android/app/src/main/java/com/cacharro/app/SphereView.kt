package com.cacharro.app

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RadialGradient
import android.graphics.Rect
import android.graphics.RectF
import android.graphics.Shader
import android.util.AttributeSet
import android.view.View
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.min
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * La esfera HUD de Cacharro (la misma que en el PC): anillo de marcas, arcos que giran,
 * anillo de puntos, esfera geodésica de alambre girando en 3D y un núcleo que late.
 */
class SphereView @JvmOverloads constructor(ctx: Context, attrs: AttributeSet? = null) : View(ctx, attrs) {

    /** idle, hearing, thinking, speaking, paused, starting, error */
    var state = "idle"
    private var col = intArrayOf(0x00, 0xe5, 0xff)
    private var acc = intArrayOf(0xff, 0x9a, 0x1e)
    private var cur = col.copyOf()
    private var e = 0.3f
    private var k = 1f
    private var ph = 0f
    private var last = 0L
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val stars = Array(36) { floatArrayOf((Math.random() * 6.283).toFloat(), 0.45f + (Math.random() * 0.5).toFloat(), 0.2f + Math.random().toFloat(), Math.random().toFloat()) }

    /** La imagen del usuario en lugar de la esfera (null = la esfera) y su boca: [x, y, ancho], 0..1. */
    var imagen: Bitmap? = null
    var boca = floatArrayOf()
    private var open = 0f
    private val bmpPaint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
    private var patch: Bitmap? = null

    /** Las mismas cuentas que cacharro_imagen.py: el labio de abajo baja y queda un hueco oscuro. */
    private fun drawBoca(canvas: Canvas, bmp: Bitmap, o: Float) {
        val w = bmp.width; val h = bmp.height
        val half = maxOf(1f, boca[2] * w / 2)
        val mx = boca[0] * w
        val my = min(h - 2, (boca[1] * h).toInt())
        val lip = min(h - my, maxOf(2, Math.round(half * 2.2f)))
        val x0 = maxOf(0, kotlin.math.ceil(mx - half).toInt())
        val x1 = min(w, (mx + half).toInt() + 1)
        if (x1 <= x0) return
        var p = patch
        if (p == null || p.width != x1 - x0 || p.height != lip) {
            p = Bitmap.createBitmap(x1 - x0, lip, Bitmap.Config.ARGB_8888); patch = p
        }
        p.eraseColor(Color.TRANSPARENT)
        val pc = Canvas(p)
        val dark = Paint().apply { color = Color.rgb(38, 8, 12) }
        val src = Rect(); val dst = RectF()
        for (x in x0 until x1) {
            val u = (x - mx) / half
            val gap = min(lip * 0.6f, half * 0.9f * o * (1 - u * u)).coerceAtLeast(0f)
            val px = (x - x0).toFloat()
            if (gap >= 0.5f) pc.drawRect(px, 0f, px + 1, gap + 1, dark)
            src.set(x, my, x + 1, my + lip); dst.set(px, gap, px + 1, lip.toFloat())
            pc.drawBitmap(bmp, src, dst, null)
        }
        canvas.drawBitmap(p, x0.toFloat(), my.toFloat(), bmpPaint)
    }

    private fun drawImagen(canvas: Canvas, bmp: Bitmap, c: IntArray, t: Float, dt: Float) {
        val cx = width / 2f; val cy = height / 2f; val r = min(width, height) * 0.46f
        val habla = state == "speaking"
        val want = if (habla) (sin(t * 13) * 0.6f + sin(t * 7.3f + 1) * 0.35f + sin(t * 3.1f) * 0.25f).coerceIn(0f, 1f) else 0f
        open += (want - open) * min(1f, dt * 22)
        paint.style = Paint.Style.FILL
        paint.shader = RadialGradient(cx, cy, r * 1.08f, argb(c, 0.10f + 0.45f * e), argb(c, 0f), Shader.TileMode.CLAMP)
        canvas.drawCircle(cx, cy, r * 1.08f, paint)
        paint.shader = null
        paint.style = Paint.Style.STROKE
        paint.strokeWidth = r * 0.014f
        val rr = r * 1.04f
        if (state == "thinking") {
            paint.color = argb(c, 0.9f)
            val a = ph * 0.9f * 57.3f
            for (i in 0..1) canvas.drawArc(RectF(cx - rr, cy - rr, cx + rr, cy + rr), a + i * 180, 86f, false, paint)
        } else if (state != "idle") {
            paint.color = argb(c, 0.3f + 0.6f * e)
            canvas.drawCircle(cx, cy, rr, paint)
        }
        val conBoca = boca.size == 3
        val s = r * 1.72f / maxOf(bmp.width, bmp.height) * (1 + 0.012f * sin(t * 1.5f) + (if (conBoca) 0.01f else 0.08f) * open)
        canvas.save()
        canvas.translate(cx, cy + r * 0.012f * sin(t * 1.1f) - r * (if (conBoca) 0.01f else 0.03f) * open)
        canvas.rotate((if (habla) 1f else 0.35f) * sin(t * 1.9f))
        canvas.scale(s, s)
        canvas.translate(-bmp.width / 2f, -bmp.height / 2f)
        canvas.drawBitmap(bmp, 0f, 0f, bmpPaint)
        if (conBoca && open > 0.01f) drawBoca(canvas, bmp, open)
        canvas.restore()
    }

    fun setColors(c: Int, a: Int) {
        col = intArrayOf(Color.red(c), Color.green(c), Color.blue(c))
        acc = intArrayOf(Color.red(a), Color.green(a), Color.blue(a))
    }

    private fun argb(c: IntArray, a: Float) = Color.argb((255 * a.coerceIn(0f, 1f)).toInt(), c[0], c[1], c[2])
    private fun mix(a: IntArray, b: IntArray, t: Float) = IntArray(3) { (a[it] + (b[it] - a[it]) * t).toInt() }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val now = System.nanoTime()
        val dt = if (last == 0L) 0.016f else min(0.05f, (now - last) / 1e9f)
        last = now
        val t = (now / 1_000_000 % 10_000_000) / 1000f  // en segundos, sin perder precisión tras días encendido
        val (sk, se) = when (state) {
            "hearing" -> 1.6f to 0.75f
            "thinking" -> 3.2f to 0.6f
            "speaking" -> 1.8f to 0.7f
            "paused" -> 0.4f to 0.12f
            "starting" -> 0.6f to 0.2f
            "error" -> 0.5f to 0.25f
            else -> 1f to (0.28f + 0.08f * sin(t * 1.3f))
        }
        k += (sk - k) * dt * 2
        ph += dt * k
        val target = if (state == "speaking") 0.55f + 0.45f * abs(sin(t * 9) * sin(t * 3.7f + 1)) else se
        e += (target - e) * min(1f, dt * 8)
        val want = when (state) {
            "thinking" -> acc
            "paused", "starting" -> intArrayOf(120, 130, 140)
            "error" -> intArrayOf(190, 60, 220)
            else -> col
        }
        cur = mix(cur, want, min(1f, dt * 4))
        val c = cur
        val a = if (state == "thinking") col else acc
        imagen?.let {
            drawImagen(canvas, it, c, t, dt)
            if (isShown) postInvalidateOnAnimation()
            return
        }

        val w = width.toFloat()
        val h = height.toFloat()
        val cx = w / 2
        val cy = h / 2
        val r = min(w, h) * 0.46f
        val pi = Math.PI.toFloat()
        paint.shader = null
        paint.style = Paint.Style.STROKE
        paint.strokeCap = Paint.Cap.ROUND

        // 1. anillo de marcas
        val rot1 = ph * 0.05f
        for (i in 0 until 120) {
            val an = rot1 + i * pi / 60
            val big = i % 10 == 0
            val l = r * if (big) 0.075f else 0.035f
            paint.color = argb(c, if (big) 0.75f else 0.32f)
            paint.strokeWidth = if (big) r * 0.008f else r * 0.004f
            canvas.drawLine(cx + cos(an) * r, cy + sin(an) * r, cx + cos(an) * (r - l), cy + sin(an) * (r - l), paint)
        }

        // 2. arcos gruesos que giran al revés, con un halo debajo
        val r2 = r * 0.87f
        val box = RectF(cx - r2, cy - r2, cx + r2, cy + r2)
        val rot2 = -ph * 0.16f * 180 / pi
        paint.strokeCap = Paint.Cap.BUTT
        for (pass in 0..1) {
            paint.strokeWidth = r * if (pass == 0) 0.11f else 0.05f
            paint.color = argb(c, if (pass == 0) 0.10f + 0.12f * e else 0.55f + 0.4f * e)
            for (i in 0 until 6) canvas.drawArc(box, rot2 + i * 60, 41f, false, paint)
        }
        paint.strokeWidth = r * 0.004f
        paint.color = argb(c, 0.25f)
        canvas.drawCircle(cx, cy, r * 0.81f, paint)
        val ra = r * 0.93f
        paint.color = argb(a, if (state == "thinking") 0.75f else 0.25f + 0.2f * e)
        paint.strokeWidth = r * 0.012f
        canvas.drawArc(RectF(cx - ra, cy - ra, cx + ra, cy + ra), ph * 0.9f * 180 / pi, 52f, false, paint)

        // 3. anillo de puntos
        paint.style = Paint.Style.FILL
        val r3 = r * 0.75f
        val rot3 = ph * 0.1f
        for (i in 0 until 72) {
            val an = rot3 + i * pi / 36
            paint.color = argb(c, if (i % 3 == 0) 0.65f else 0.25f)
            canvas.drawCircle(cx + cos(an) * r3, cy + sin(an) * r3, r * if (i % 3 == 0) 0.008f else 0.005f, paint)
        }

        // 4. resplandor del núcleo
        val gr = r * (0.55f + 0.25f * e) * 1.3f
        paint.shader = RadialGradient(cx, cy, gr, intArrayOf(argb(c, 0.55f * e + 0.15f), argb(c, 0.12f * e), argb(c, 0f)), floatArrayOf(0f, 0.5f, 1f), Shader.TileMode.CLAMP)
        canvas.drawCircle(cx, cy, gr, paint)
        paint.shader = null

        // 5. esfera geodésica girando en 3D
        val rs = r * 0.62f * (1 + 0.03f * e)
        val ay = ph * 0.28f
        val ax = 0.42f + 0.12f * sin(t * 0.25f)
        val sy = sin(ay); val cyy = cos(ay); val sx = sin(ax); val cxx = cos(ax)
        val n = GEO_V.size / 3
        val px = FloatArray(n); val py = FloatArray(n); val pz = FloatArray(n)
        for (i in 0 until n) {
            val x = GEO_V[i * 3]; val y = GEO_V[i * 3 + 1]; val z = GEO_V[i * 3 + 2]
            val x1 = x * cyy + z * sy
            val z1 = -x * sy + z * cyy
            px[i] = cx + x1 * rs
            py[i] = cy + (y * cxx - z1 * sx) * rs
            pz[i] = y * sx + z1 * cxx
        }
        paint.style = Paint.Style.STROKE
        paint.strokeWidth = r * 0.004f
        var j = 0
        while (j < GEO_E.size) {
            val p = GEO_E[j]; val q = GEO_E[j + 1]
            val d = ((pz[p] + pz[q]) / 2 + 1) / 2
            paint.color = argb(c, 0.07f + 0.5f * d * d)
            canvas.drawLine(px[p], py[p], px[q], py[q], paint)
            j += 2
        }
        paint.style = Paint.Style.FILL
        val white = intArrayOf(255, 255, 255)
        for (i in 0 until n) {
            val d = (pz[i] + 1) / 2
            val tw = 0.5f + 0.5f * sin(t * 3 + i * 1.7f)
            paint.color = argb(mix(c, white, 0.5f * d), 0.15f + 0.85f * d * (0.6f + 0.4f * tw))
            canvas.drawCircle(px[i], py[i], r * (0.006f + 0.01f * d), paint)
        }

        // 6. núcleo blanco que late
        val rc = r * (0.09f + 0.13f * e) * 2.4f
        paint.shader = RadialGradient(cx, cy, rc, intArrayOf(Color.WHITE, argb(mix(c, white, 0.6f), 0.9f), argb(c, 0.35f), argb(c, 0f)), floatArrayOf(0f, 0.25f, 0.6f, 1f), Shader.TileMode.CLAMP)
        canvas.drawCircle(cx, cy, rc, paint)
        paint.shader = null

        // 7. chispas que orbitan
        for (s in stars) {
            s[0] += dt * k * 0.15f * s[2]
            paint.color = argb(c, 0.25f + 0.45f * abs(sin(t * 2 + s[3] * 9)))
            canvas.drawCircle(cx + cos(s[0]) * r * s[1], cy + sin(s[0]) * r * s[1] * 0.92f, r * 0.006f, paint)
        }

        if (isShown) postInvalidateOnAnimation()
    }

    override fun onVisibilityChanged(changedView: View, visibility: Int) {
        super.onVisibilityChanged(changedView, visibility)
        if (visibility == VISIBLE) { last = 0L; postInvalidateOnAnimation() }
    }

    companion object {
        /** Icosaedro subdividido una vez: 42 vértices (x,y,z seguidos) y 120 aristas (pares). */
        val GEO_V: FloatArray
        val GEO_E: IntArray

        init {
            val t = ((1 + sqrt(5.0)) / 2).toFloat()
            val v = mutableListOf(
                floatArrayOf(-1f, t, 0f), floatArrayOf(1f, t, 0f), floatArrayOf(-1f, -t, 0f), floatArrayOf(1f, -t, 0f),
                floatArrayOf(0f, -1f, t), floatArrayOf(0f, 1f, t), floatArrayOf(0f, -1f, -t), floatArrayOf(0f, 1f, -t),
                floatArrayOf(t, 0f, -1f), floatArrayOf(t, 0f, 1f), floatArrayOf(-t, 0f, -1f), floatArrayOf(-t, 0f, 1f),
            ).map { norm(it) }.toMutableList()
            val faces = arrayOf(
                intArrayOf(0, 11, 5), intArrayOf(0, 5, 1), intArrayOf(0, 1, 7), intArrayOf(0, 7, 10), intArrayOf(0, 10, 11),
                intArrayOf(1, 5, 9), intArrayOf(5, 11, 4), intArrayOf(11, 10, 2), intArrayOf(10, 7, 6), intArrayOf(7, 1, 8),
                intArrayOf(3, 9, 4), intArrayOf(3, 4, 2), intArrayOf(3, 2, 6), intArrayOf(3, 6, 8), intArrayOf(3, 8, 9),
                intArrayOf(4, 9, 5), intArrayOf(2, 4, 11), intArrayOf(6, 2, 10), intArrayOf(8, 6, 7), intArrayOf(9, 8, 1),
            )
            val mids = HashMap<Long, Int>()
            val edges = LinkedHashSet<Long>()
            fun key(a: Int, b: Int) = min(a, b).toLong() * 1000 + maxOf(a, b)
            fun mid(a: Int, b: Int): Int = mids.getOrPut(key(a, b)) {
                v.add(norm(FloatArray(3) { (v[a][it] + v[b][it]) / 2 })); v.size - 1
            }
            for (f in faces) {
                val ab = mid(f[0], f[1]); val bc = mid(f[1], f[2]); val ca = mid(f[2], f[0])
                for (tri in arrayOf(intArrayOf(f[0], ab, ca), intArrayOf(f[1], bc, ab), intArrayOf(f[2], ca, bc), intArrayOf(ab, bc, ca))) {
                    edges.add(key(tri[0], tri[1])); edges.add(key(tri[1], tri[2])); edges.add(key(tri[2], tri[0]))
                }
            }
            GEO_V = FloatArray(v.size * 3) { v[it / 3][it % 3] }
            GEO_E = IntArray(edges.size * 2) { val e = edges.elementAt(it / 2); if (it % 2 == 0) (e / 1000).toInt() else (e % 1000).toInt() }
        }

        private fun norm(p: FloatArray): FloatArray {
            val l = hypot(hypot(p[0], p[1]), p[2])
            return floatArrayOf(p[0] / l, p[1] / l, p[2] / l)
        }
    }
}
