package tech.datafying.localflow

import android.graphics.Canvas
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PorterDuff
import android.graphics.PorterDuffXfermode
import android.graphics.RadialGradient
import android.graphics.RectF
import android.graphics.Shader
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Draws one moment of a [DotMotion]: a dark, softly lit surface with one luminous mark on it, stretched
 * into the recording pill when that is open. Everything is a shape in units, so it is sharp at any size.
 */
class DotPainter {
    private companion object {
        const val R = DotArt.SIZE / 2
        const val SHADOW_DOWN = 1.4f
        const val SHADOW_FAR = 4.5f
        const val HAIR = 0.5f
        const val RIM = 0.8f
        const val GLOW = 6.6f
        const val WHITE = -1
        const val BLACK = 0xFF000000.toInt()
    }

    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private val soft = Paint(Paint.DITHER_FLAG)          // no anti-aliasing: the pieces of the shadow must meet exactly
    private val face = Paint(Paint.ANTI_ALIAS_FLAG or Paint.DITHER_FLAG)
    private val rim = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = RIM }
    private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
    }
    private val glow = Paint(line).apply { xfermode = PorterDuffXfermode(PorterDuff.Mode.SCREEN) }
    private val pool = Paint(Paint.ANTI_ALIAS_FLAG or Paint.DITHER_FLAG).apply { xfermode = PorterDuffXfermode(PorterDuff.Mode.SCREEN) }

    private var rings = 0
    private val box = RectF()
    private val outline = Path()
    private val path = Path()

    private val shadowCap: Shader
    private val shadowSide: Shader
    private val dish: Shader
    private val pools = HashMap<Int, Shader>()

    init {
        val far = R + SHADOW_FAR
        val n = 24
        val stops = FloatArray(n + 1) { it.toFloat() / n }
        val dark = IntArray(n + 1) { DotArt.alpha(BLACK, DotArt.shadow(far * it / n - R)) }
        shadowCap = RadialGradient(0f, SHADOW_DOWN, far, dark, stops, Shader.TileMode.CLAMP)
        shadowSide = LinearGradient(
            0f, SHADOW_DOWN - far, 0f, SHADOW_DOWN + far,
            IntArray(2 * n + 1) { dark[abs(it - n)] }, FloatArray(2 * n + 1) { it / (2f * n) }, Shader.TileMode.CLAMP,
        )
        face.shader = LinearGradient(0f, -R, 0f, R, DotArt.FACE_TOP, DotArt.FACE_BOTTOM, Shader.TileMode.CLAMP)
        rim.shader = LinearGradient(
            0f, -R, 0f, R, DotArt.alpha(WHITE, 0.32f), DotArt.alpha(WHITE, 0.13f), Shader.TileMode.CLAMP,
        )
        dish = RadialGradient(
            0f, 0f, R, IntArray(n + 1) { DotArt.alpha(BLACK, 0.24f * DotArt.smooth(13f, 4f, R * it / n)) }, stops, Shader.TileMode.CLAMP,
        )
    }

    /**
     * Draws the picture [m] holds with the middle of the dot at ([x], [y]), [unit] pixels to a unit.
     * The pill is [open] by so much, to the left when [way] is -1, to the right when it is 1. [shade] is
     * the strength of the shadow and the dark outline.
     */
    fun draw(canvas: Canvas, m: DotMotion, x: Float, y: Float, unit: Float, way: Int, open: Float, shade: Float) {
        rings = (GLOW * unit / 3).roundToInt().coerceIn(8, 28)      // fine enough not to be seen one by one
        val run = open * DotArt.RUN
        val left = min(0f, way * run)
        val right = max(0f, way * run)
        canvas.save()
        canvas.translate(x, y)
        canvas.scale(unit, unit)

        soft.alpha = (255 * shade).roundToInt()
        shadow(canvas, left, right)
        soft.alpha = 255
        box.set(left - R - HAIR, -R - HAIR, right + R + HAIR, R + HAIR)
        fill.color = DotArt.alpha(BLACK, 0.34f * shade)              // a dark hairline, for white pages
        canvas.drawRoundRect(box, R + HAIR, R + HAIR, fill)

        box.set(left - R, -R, right + R, R)
        canvas.drawRoundRect(box, R, R, face)
        outline.rewind()
        outline.addRoundRect(box, R, R, Path.Direction.CW)
        canvas.clipPath(outline)
        soft.shader = dish                                   // the mark sits in a shallow dish
        canvas.drawRect(-R, -R, R, R, soft)
        box.inset(RIM / 2, RIM / 2)
        canvas.drawRoundRect(box, R - RIM / 2, R - RIM / 2, rim)

        buttons(canvas, m, run, way)
        canvas.translate(way * run / 2, 0f)
        mark(canvas, m)
        canvas.restore()
    }

    private fun shadow(canvas: Canvas, left: Float, right: Float) {
        val far = R + SHADOW_FAR
        soft.shader = shadowCap
        canvas.save()
        canvas.translate(left, 0f)
        canvas.drawRect(-far, SHADOW_DOWN - far, 0f, SHADOW_DOWN + far, soft)
        canvas.restore()
        canvas.save()
        canvas.translate(right, 0f)
        canvas.drawRect(0f, SHADOW_DOWN - far, far, SHADOW_DOWN + far, soft)
        canvas.restore()
        if (right > left) {
            soft.shader = shadowSide
            canvas.drawRect(left, SHADOW_DOWN - far, right, SHADOW_DOWN + far, soft)
        }
    }

    private fun mark(canvas: Canvas, m: DotMotion) {
        val s = m.strokes
        val dim = 0.75f * m.cancel                           // a recording about to be thrown away goes dark
        var ink = DotArt.mixColour(m.colour, 0xFF5C6675.toInt(), dim)
        var bloom = m.bloom * (1 - dim)
        if (m.track > 0) {
            line.color = DotArt.alpha(ink, 0.2f * m.track)
            line.strokeWidth = 2f
            canvas.drawCircle(0f, 0f, 6.2f, line)
        }
        if (m.plate > 0) {                                   // hands-free goes on by itself, so it stands out most
            val orange = DotArt.mixColour(DotArt.ORANGE, 0xFF7A6A5C.toInt(), dim)
            val r = DotArt.PLATE_R * m.plate
            val half = DotArt.PLATE_RUN * m.open * m.plate + 0.01f
            path.rewind()
            path.moveTo(-half, 0f)
            path.lineTo(half, 0f)
            shine(canvas, DotArt.pure(orange), r, bloom)
            line.color = orange
            line.strokeWidth = 2 * r
            canvas.drawPath(path, line)
            for (i in 1..6) {                                // hotter towards the middle
                line.color = DotArt.alpha(DotArt.HOT, 0.04f * (1 - dim))
                line.strokeWidth = 2 * max(0f, r - i * 0.5f)
                canvas.drawPath(path, line)
            }
            ink = DotArt.mixColour(ink, DotArt.FACE_BOTTOM, m.plate)
            bloom *= 1 - m.plate
        }
        strokes(canvas, s, ink, bloom)
    }

    /** All strokes in one colour, their light first. */
    private fun strokes(canvas: Canvas, s: FloatArray, ink: Int, bloom: Float) {
        path.rewind()
        var sum = 0f
        var n = 0
        var low = Float.MAX_VALUE
        var high = 0f
        for (o in s.indices step DotArt.FIELDS) {
            val r = (s[o + 4] + s[o + 5]) / 2
            low = min(low, r)
            high = max(high, r)
            if (r < 0.3f) continue
            path.moveTo(s[o], s[o + 1])
            path.lineTo(s[o + 2] + 0.01f, s[o + 3])          // never empty, so a point becomes a dot
            sum += r
            n++
        }
        if (n > 0 && bloom > 0) shine(canvas, DotArt.pure(ink), sum / n, bloom)
        line.color = ink
        if (high - low < 0.01f) {
            line.strokeWidth = 2 * high
            canvas.drawPath(path, line)
            return
        }
        for (o in s.indices step DotArt.FIELDS) {
            val parts = 1 + (abs(s[o + 5] - s[o + 4]) / 0.06f).toInt()      // a stroke that gets thinner, in small steps
            for (i in 0 until parts) {
                val a = i.toFloat() / parts
                val b = (i + 1f) / parts
                val r = DotArt.mix(s[o + 4], s[o + 5], (a + b) / 2)
                if (r < 0.03f) continue
                line.strokeWidth = 2 * r
                canvas.drawLine(
                    DotArt.mix(s[o], s[o + 2], a), DotArt.mix(s[o + 1], s[o + 3], a),
                    DotArt.mix(s[o], s[o + 2], b) + 0.01f, DotArt.mix(s[o + 1], s[o + 3], b), line,
                )
            }
        }
    }

    /** The light that [path], drawn with the half width [r], spills on the face: rings that add up. */
    private fun shine(canvas: Canvas, colour: Int, r: Float, bloom: Float) {
        val step = GLOW / rings
        var shown = 0                                        // of 255, so that rounding does not add up
        for (i in rings downTo 1) {
            val here = (255 * bloom * (DotArt.spill((i - 0.5f) * step) - DotArt.spill(GLOW))).roundToInt()
            if (here <= shown) continue
            glow.color = colour
            glow.alpha = here - shown
            glow.strokeWidth = 2 * (r + i * step)
            canvas.drawPath(path, glow)
            shown = here
        }
    }

    // ---------------------------------------------------------------- the X and the tick
    private fun buttons(canvas: Canvas, m: DotMotion, run: Float, way: Int) {
        if (m.open <= 0) return
        val home = DotArt.smooth(0.45f, 1f, m.open)          // where the dot was, once the mark has moved away
        val far = DotArt.smooth(DotArt.RUN - 14f, DotArt.RUN, run)    // the end of the pill uncovers it
        val farX = way * (DotArt.RUN - 5 * (1 - far))
        tick(canvas, m, if (m.tickAtHome) 0f else farX, if (m.tickAtHome) home else far)
        cross(canvas, m, if (m.tickAtHome) farX else 0f, if (m.tickAtHome) far else home)
    }

    private fun tick(canvas: Canvas, m: DotMotion, x: Float, shown: Float) {
        if (shown > 0) button(canvas, x, DotArt.TICK, DotArt.INK, 0f, shown * (1 - 0.6f * m.cancel))
    }

    private fun cross(canvas: Canvas, m: DotMotion, x: Float, shown: Float) {
        if (shown > 0) button(canvas, x, DotArt.CROSS, DotArt.CALL, m.cancel, shown)
    }

    private fun button(canvas: Canvas, x: Float, shape: FloatArray, light: Int, lit: Float, shown: Float) {
        canvas.save()
        canvas.translate(x, 0f)
        if (lit > 0) {
            pool.shader = pools.getOrPut(light) {
                val n = 12
                RadialGradient(
                    0f, 0f, 12.5f, IntArray(n + 1) { DotArt.alpha(DotArt.pure(light), DotArt.smooth(12.5f, 1f, 12.5f * it / n)) },
                    FloatArray(n + 1) { it.toFloat() / n }, Shader.TileMode.CLAMP,
                )
            }
            pool.alpha = (255 * 0.5f * lit * shown).toInt()
            canvas.drawCircle(0f, 0f, 12.5f, pool)
        }
        path.rewind()
        for (o in shape.indices step DotArt.FIELDS) {
            path.moveTo(shape[o], shape[o + 1])
            path.lineTo(shape[o + 2], shape[o + 3])
        }
        val size = 1 + 0.12f * lit
        canvas.scale(size, size)
        line.color = DotArt.alpha(DotArt.mixColour(DotArt.INK, light, lit), shown * (0.82f + 0.18f * lit))
        line.strokeWidth = 2 * shape[4]
        canvas.drawPath(path, line)
        canvas.restore()
    }
}
