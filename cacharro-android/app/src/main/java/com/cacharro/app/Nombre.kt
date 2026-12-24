package com.cacharro.app

import java.text.Normalizer

/** Reconoce en lo que se ha oído el nombre elegido (como cacharro_nombre.py en el PC). */
object Nombre {
    // ---------- palabra de activación ----------
    fun normalize(t: String): String =
        Normalizer.normalize(t.lowercase(), Normalizer.Form.NFD).replace(Regex("\\p{Mn}+"), "")

    private val SALUDOS = setOf("hey", "ey", "eh", "ei", "he", "je", "ay", "y", "oye", "oiga", "hoy", "hola", "ok", "vale")

    /** Clave de cómo suena en español (las mismas cuentas que cacharro_nombre.py). */
    private fun suena(t: String): String {
        var s = normalize(t.lowercase().replace("ñ", "ny")).replace(Regex("[^a-z]"), "")
        for ((a, b) in listOf("ch" to "x", "sh" to "x", "ph" to "f", "ll" to "y", "qu" to "k", "h" to "", "v" to "b", "w" to "u", "z" to "s")) s = s.replace(a, b)
        s = s.replace(Regex("c(?=[ei])"), "s").replace("c", "k").replace(Regex("g(?=[ei])"), "j")
        return s.replace(Regex("(.)\\1+"), "$1")
    }

    /** Suena igual o, si el nombre es largo, con una letra de diferencia. */
    private fun cerca(a: String, b: String): Boolean {
        if (a == b) return true
        if (b.length < 6 || kotlin.math.abs(a.length - b.length) > 1 || a.isEmpty() || a[0] != b[0]) return false
        val i = a.commonPrefixWith(b).length
        return a.substring(minOf(a.length, i + if (a.length >= b.length) 1 else 0)) == b.substring(minOf(b.length, i + if (b.length >= a.length) 1 else 0))
    }

    /** null = no han dicho su nombre; "" = sólo lo han llamado; otro texto = la orden. */
    fun orden(n: String, heard: String): String? {
        if (n != "Cacharro") {
            // «Chacarro» y «Cacharro» se confunden al decirlos y al oírlos: vale cualquiera de los dos
            val claves = suena(n).let { if (it == "xakaro") listOf(it, "kaxaro") else listOf(it) }; val h = normalize(heard)
            val toks = Regex("\\w+").findAll(h).toList()
            // sólo al principio: el modelo del móvil escribe «al ver» por «Albert», y eso se dice mucho en mitad de una frase
            val w = toks.map { it.value }
            val desde = buildList {
                add(0)
                if (w.isNotEmpty() && w[0] in SALUDOS) add(1)
                if (w.size > 1 && w[0] in setOf("hoy", "oye", "je") && w[1] in setOf("he", "el", "e", "y")) add(2)
            }
            for (i in desde) for (k in 1..n.split(" ").size + 1) {
                if (i + k <= toks.size && suena(toks.subList(i, i + k).joinToString("") { it.value }).let { s -> claves.any { cerca(s, it) } })
                    return h.substring(toks[i + k - 1].range.last + 1).trim(' ', ',')
            }
            return null
        }
        val alts = "oye cacharro|hey cacharro|cacharro"
        val re = Regex("\\b(?:$alts|[ck]ach?arr?o)\\b[\\s,]*(.*)$")
        return re.find(normalize(heard))?.groupValues?.get(1)?.trim()
    }
}
