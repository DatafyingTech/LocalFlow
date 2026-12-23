package tech.datafying.localflow

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.acos
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.hypot
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

/**
 * The shapes, colours and timings of the dot, the same as on the PC (localflow/dotart.py). Lengths are
 * in units: the dot is [SIZE] units wide on every screen. Pure Kotlin, so it can be unit-tested.
 *
 * Every mark is [STROKES] round strokes of (x0, y0, x1, y1, r0, r1), so any mark can melt into any other.
 */
object DotArt {
    const val SIZE = 26f
    const val STROKES = 20
    const val FIELDS = 6

    /** From the middle of the dot to the middle of the X when the pill is open. */
    const val RUN = 123.5f

    const val MORPH_MS = 180f      // one mark melting into the next
    const val FLASH_MS = 450f      // the tick arrives bright and settles
    const val ALERT_MS = 1400f     // two slow pulses when something went wrong
    const val OPEN_MS = 220f
    const val CLOSE_MS = 200f
    const val LIGHT_MS = 100f      // a button lighting up under the finger
    const val HAND_MS = 60f        // the shadow passes between the dot's window and the pill's
    const val BAR_MS = 90f         // the waveform moves on by one bar

    const val FACE_TOP = 0xFF2D3746.toInt()
    const val FACE_BOTTOM = 0xFF171E2A.toInt()
    const val INK = 0xFFE3E9F1.toInt()
    const val HOT = 0xFFFFE9D6.toInt()
    const val CALL = 0xFFFF4C45.toInt()
    const val ORANGE = 0xFFFF9838.toInt()

    /** Half the length of the orange plate in the open pill, without its round ends. */
    const val PLATE_RUN = 34f
    const val PLATE_R = 9f
    private const val WAVE_PITCH = 3.8f

    fun colour(state: DotView.State): Int = when (state) {
        DotView.State.LOADING -> 0xFF5AA7FF.toInt()
        DotView.State.IDLE -> 0xFFC6D1DF.toInt()
        DotView.State.LISTENING -> 0xFFFF5A52.toInt()
        DotView.State.HANDSFREE -> ORANGE
        DotView.State.PROCESSING -> 0xFF62ADFF.toInt()
        DotView.State.DONE -> 0xFF35D97F.toInt()
        DotView.State.ERROR -> 0xFFFF6058.toInt()
        DotView.State.PAUSED -> 0xFF8792A3.toInt()
    }

    /** How far it has moved after the part [p] of the time: a soft start, quick, and a long soft landing. */
    fun ease(p: Float): Float {
        val q = 1 - p.coerceIn(0f, 1f)
        return 1 - q * q * q * q * (1 + 4 * (1 - q))
    }

    fun smooth(low: Float, high: Float, v: Float): Float {
        val k = ((v - low) / (high - low)).coerceIn(0f, 1f)
        return k * k * (3 - 2 * k)
    }

    fun mix(a: Float, b: Float, k: Float) = a + (b - a) * k

    /** 0 to 1 for the level of the microphone (RMS), by ear: a quiet voice moves the bars visibly too. */
    fun loudness(rms: Float): Float =
        (log10(max(rms, 1e-6f) / QUIET) / log10(LOUD / QUIET)).coerceIn(0f, 1f)

    private const val QUIET = 0.001f   // shows as nothing: a silent room on a phone microphone
    private const val LOUD = 0.12f     // shows as full

    // ---------------------------------------------------------------- marks
    private fun FloatArray.set(i: Int, x0: Float, y0: Float, x1: Float, y1: Float, r0: Float, r1: Float) {
        val o = i * FIELDS
        this[o] = x0; this[o + 1] = y0; this[o + 2] = x1; this[o + 3] = y1; this[o + 4] = r0; this[o + 5] = r1
    }

    private fun FloatArray.line(
        from: Int, n: Int, x0: Float, y0: Float, x1: Float, y1: Float, w0: Float, w1: Float = w0,
    ) {
        for (i in 0 until n) {
            val a = i.toFloat() / n
            val b = (i + 1f) / n
            set(from + i, mix(x0, x1, a), mix(y0, y1, a), mix(x0, x1, b), mix(y0, y1, b), mix(w0, w1, a) / 2, mix(w0, w1, b) / 2)
        }
    }

    private fun mark(draw: FloatArray.() -> Unit) = FloatArray(STROKES * FIELDS).apply(draw)

    private val READY = mark { line(0, STROKES, 0f, 0f, 0f, 0f, 6.4f) }
    val TICK = mark {
        line(0, 7, -4.9f, 0.5f, -1.5f, 3.9f, 2.3f)
        line(7, 13, -1.5f, 3.9f, 5f, -3.5f, 2.3f)
    }
    private val ALERT = mark {
        line(0, 14, 0f, -5.1f, 0f, 0.9f, 3.6f, 2.8f)
        line(14, 6, 0f, 5.1f, 0f, 5.1f, 3.5f)
    }
    val CROSS = mark {
        line(0, 10, -4.1f, -4.1f, 4.1f, 4.1f, 2.2f)
        line(10, 10, 4.1f, -4.1f, -4.1f, 4.1f, 2.2f)
    }

    /** A big circle minus a small one: strokes along the line halfway between the two edges. */
    private val MOON = mark {
        val big = 6.2; val small = 5.1; val dx = 2.9; val dy = -2.5
        val d = hypot(dx, dy)
        val total = big + small
        val tip = acos(((total - (total * total - d * d) / (2 * big)) / d).coerceIn(-1.0, 1.0))
        val turn = atan2(dy, dx)
        fun at(i: Int): Triple<Float, Float, Float> {
            val a = 2 * PI - tip - (2 * PI - 2 * tip) * i / STROKES
            val r = (total * total - d * d) / (2 * (total - d * cos(a)))
            return Triple((r * cos(a + turn) + 0.5).toFloat(), (r * sin(a + turn) - 0.3).toFloat(), (big - r).toFloat())
        }
        for (i in 0 until STROKES) {
            val (x0, y0, r0) = at(i)
            val (x1, y1, r1) = at(i + 1)
            set(i, x0, y0, x1, y1, max(r0, 0f), max(r1, 0f))
        }
    }

    private val VOICE = floatArrayOf(8f, 13f, 17f, 12f, 7f)
    private val VOICE_SMALL = floatArrayOf(8f, 12f, 7f)

    /**
     * Voice bars. On the closed dot a few bars that ripple slowly in silence and stand tall and uneven
     * while someone speaks. As the pill opens ([open] to 1) more bars sprout between them to make the waveform [wave] (loudness,
     * oldest first), which has moved on by the part [step] of a bar.
     */
    private fun bars(out: FloatArray, heights: FloatArray, level: Float, t: Float, open: Float, wave: FloatArray, step: Float) {
        val n = heights.size
        for (i in 0 until STROKES) {
            val g = i * n / STROKES
            val calm = 2 + 0.3f * heights[g] + 1.3f * sin(4.5f * t - 1.2f * g)
            val speech = heights[g] * (0.7f + 0.3f * sin((9 + 5 * g % 7) * t + 2.4f * g))
            val shut = max(1f, (calm + max(0f, speech - calm) * level) / 2)
            var x = 4f * (g - n / 2)
            var half = shut
            var r = 1f
            if (open > 0) {
                val along = i + 1 - step - STROKES / 2f
                val edge = ((STROKES / 2f - abs(along)) / 1.5f).coerceIn(0f, 1f)
                val tall = max(1f, 1.35f + 0.35f * sin(4.5f * t - 0.7f * i) + 6.6f * wave[i])
                x = mix(x, along * WAVE_PITCH, open)
                val first = i == (g * STROKES + STROKES / 2) / n
                val grown = if (first) 1f else smooth(0.4f, 0.9f, open)
                r = mix(1f, 1.05f * edge, open) * grown
                half = max(r, mix(shut, tall * edge, open) * grown)
            }
            val reach = max(0f, half - r)
            out.set(i, x, -reach, x, reach, r, r)
        }
    }

    /** The mark of [state], [t] seconds after it began. With [still] nothing moves by itself. */
    fun mark(
        out: FloatArray, state: DotView.State, t: Float, level: Float, open: Float, wave: FloatArray, step: Float, still: Boolean,
    ) {
        when (state) {
            DotView.State.LISTENING -> bars(out, VOICE, level, if (still) STILL_T else t, open, wave, step)
            DotView.State.HANDSFREE -> bars(out, VOICE_SMALL, level, if (still) STILL_T else t, open, wave, step)
            DotView.State.PROCESSING -> for (i in 0 until STROKES) {
                val g = i * 3 / STROKES - 1
                val y = if (still) 0f else 1 - 3 * max(0f, sin(TAU * (t / 0.8f - g * 0.16f - 0.1f)))
                out.set(i, 5.6f * g, y, 5.6f * g, y, 1.9f, 1.9f)
            }
            DotView.State.LOADING -> {
                val turn = if (still) -90f else 360 * t / 1.5f - 90
                for (i in 0 until STROKES) {
                    val a = Math.toRadians((turn + 110.0 * i / STROKES))
                    val b = Math.toRadians((turn + 110.0 * (i + 1) / STROKES))
                    out.set(
                        i, (6.2 * cos(a)).toFloat(), (6.2 * sin(a)).toFloat(), (6.2 * cos(b)).toFloat(), (6.2 * sin(b)).toFloat(),
                        0.6f + 0.6f * i / STROKES, 0.6f + 0.6f * (i + 1) / STROKES,
                    )
                }
            }
            DotView.State.DONE -> TICK.copyInto(out)
            DotView.State.ERROR -> ALERT.copyInto(out)
            DotView.State.PAUSED -> MOON.copyInto(out)
            DotView.State.IDLE -> READY.copyInto(out)
        }
    }

    /** A moment of the voice bars that looks good standing still. */
    private const val STILL_T = 0.42f
    private const val TAU = (2 * PI).toFloat()

    // ---------------------------------------------------------------- light
    /** How much of its light a shape spills onto the face at the distance [d] from its edge. */
    fun spill(d: Float): Float = exp(-max(d, 0f) / 2.4f)

    /** Darkness of the shadow at the distance [d] outside the edge of the surface. */
    fun shadow(d: Float): Float {
        val k = smooth(4.5f, -4.5f, d).toDouble()
        return (0.42 * Math.pow(k, 1.5)).toFloat()
    }

    fun mixColour(a: Int, b: Int, k: Float): Int {
        fun ch(shift: Int) = mix((a ushr shift and 255).toFloat(), (b ushr shift and 255).toFloat(), k).let { min(255, (it + 0.5f).toInt()) }
        return (255 shl 24) or (ch(16) shl 16) or (ch(8) shl 8) or ch(0)
    }

    /** Spilled light is purer than its source. */
    fun pure(c: Int): Int {
        fun ch(shift: Int) = (255 * Math.pow((c ushr shift and 255) / 255.0, 1.7) + 0.5).toInt()
        return (255 shl 24) or (ch(16) shl 16) or (ch(8) shl 8) or ch(0)
    }

    fun alpha(c: Int, a: Float): Int = (c and 0xFFFFFF) or ((255 * a.coerceIn(0f, 1f) + 0.5f).toInt() shl 24)
}
