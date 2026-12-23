package tech.datafying.localflow

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import tech.datafying.localflow.DotView.State
import kotlin.math.abs

/** The real dot, drawn off screen at the size and density of a large phone. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w384dp-h823dp-port-600dpi")
class DotPictureTest {
    private val context: Context get() = RuntimeEnvironment.getApplication()

    /** Someone talking: louder and softer syllables with short pauses. */
    private fun speech(ms: Long): Float {
        val s = ms / 1000.0
        val syllable = Math.pow(Math.abs(Math.sin(s * 7.3)), 1.5) * (0.55 + 0.45 * Math.sin(s * 2.1 + 1))
        return (0.0015 + 0.06 * Math.max(0.0, syllable)).toFloat()
    }

    /** The picture [ms] after [state] followed [before], with the pill opening or closing meanwhile. */
    private fun frame(
        state: State, ms: Long, before: State = State.IDLE, pill: Boolean = false, left: Boolean = true, quiet: Float = 1f,
        closing: Boolean = false, cancel: Boolean = false, speed: Float = 1f,
    ): Bitmap {
        val m = DotMotion(speed)
        val start = 10_000L
        var now = 1_000L
        val mode = if (before == State.LISTENING || before == State.HANDSFREE) before else state
        m.tickAtHome = left || mode != State.HANDSFREE
        m.handOver(pill, now - 500)
        m.go(before, now)
        if (closing) m.open(true, now)
        while (now < start) {
            now += 20
            if (before == State.LISTENING || before == State.HANDSFREE) m.hear(speech(now) * quiet, now)
            m.at(now)
        }
        m.go(state, start)
        if (pill) m.open(!closing, start)
        while (now < start + ms) {
            now = minOf(now + 20, start + ms)
            if (state == State.LISTENING || state == State.HANDSFREE) m.hear(speech(now) * quiet, now)
            if (cancel && now >= start + ms - 200) m.overCancel(true, now)
            m.at(now)
        }
        val view = DotView(context, motion = m, asPill = pill)
        view.blank = false
        view.opensLeft = left
        view.clock = { now }
        return Pictures.of(view, if (pill) view.pillPx() else view.touchPx(), view.touchPx())
    }

    private fun sheet(name: String, columns: Int, frames: List<Bitmap>) {
        val w = frames.maxOf { it.width }
        val h = frames.maxOf { it.height }
        val rows = (frames.size + columns - 1) / columns
        val one = Bitmap.createBitmap(w * columns, h * rows, Bitmap.Config.ARGB_8888)
        val all = Bitmap.createBitmap(one.width, one.height * 3, Bitmap.Config.ARGB_8888)
        Pictures.BACKGROUNDS.forEachIndexed { i, paint ->
            val c = Canvas(one)
            paint(c)
            frames.forEachIndexed { n, f -> c.drawBitmap(f, (n % columns * w).toFloat(), (n / columns * h).toFloat(), null) }
            Canvas(all).drawBitmap(one, 0f, (i * one.height).toFloat(), null)
        }
        Pictures.save(name, all)
    }

    @Test
    fun states() {
        val frames = State.entries.map { frame(it, 1700) }
        sheet("states", State.entries.size, frames)
        for (f in frames) {
            assertEquals(180, f.width)                                   // 48 dp to touch
            assertEquals(0, f.getPixel(0, 0) ushr 24)
            assertEquals(255, f.getPixel(f.width / 2 + 50, f.height / 2) ushr 24)
        }
        val large = State.entries.map { s ->
            val m = DotMotion()
            m.go(s, 0)
            for (t in 0L..1700 step 20) {
                m.hear(speech(t), t)
                m.at(t)
            }
            Pictures.of(DotView(context, motion = m).also { it.clock = { 1700 } }, 480, 480)
        }
        sheet("states-large", 4, large)
        for (a in frames.indices) for (b in 0 until a) assertTrue("$a looks like $b", !frames[a].sameAs(frames[b]))
    }

    /** The same phone set to its lower resolution: the dot is as large, in fewer pixels. */
    @Test
    @Config(qualifiers = "w384dp-h823dp-port-450dpi")
    fun statesInFewerPixels() {
        val frames = State.entries.map { frame(it, 1700) }
        assertEquals(135, frames[0].width)
        sheet("states-450dpi", State.entries.size, frames)
    }

    @Test
    fun pillOpens() {
        val times = listOf(0L, 32, 64, 96, 128, 160, 192, 240)
        for (left in listOf(true, false)) {
            sheet("pill-opens-" + if (left) "left" else "right", 2, times.flatMap {
                listOf(frame(State.LISTENING, it, pill = true, left = left), frame(State.HANDSFREE, it, pill = true, left = left))
            })
        }
        sheet("pill-closes-right", 2, times.flatMap {
            listOf(State.LISTENING, State.HANDSFREE).map { mode ->
                frame(State.PROCESSING, it, mode, pill = true, left = false, closing = true)
            }
        })
        sheet("pill-closes", 2, times.flatMap {
            listOf(
                frame(State.PROCESSING, it, State.LISTENING, pill = true, closing = true),
                frame(State.PROCESSING, it, State.HANDSFREE, pill = true, closing = true),
            )
        })
    }

    @Test
    fun pill() {
        sheet("pill", 2, listOf(
            frame(State.LISTENING, 4000, pill = true), frame(State.HANDSFREE, 4000, pill = true),
            frame(State.LISTENING, 4000, pill = true, quiet = 0.12f), frame(State.HANDSFREE, 4000, pill = true, quiet = 0.12f),
            frame(State.LISTENING, 4000, pill = true, quiet = 0f), frame(State.HANDSFREE, 4000, pill = true, quiet = 0f),
            frame(State.LISTENING, 4000, pill = true, cancel = true), frame(State.HANDSFREE, 4000, pill = true, cancel = true),
        ))
    }

    /** While both windows are on the screen it must look as if there were one dot. */
    @Test
    fun handingOverIsNotSeen() {
        val m = DotMotion()
        m.go(State.PROCESSING, 0)
        val dot = DotView(context, motion = m)
        val pill = DotView(context, motion = m, asPill = true)
        fun both(now: Long, withPill: Boolean): Bitmap {
            val b = Bitmap.createBitmap(dot.pillPx(), dot.touchPx(), Bitmap.Config.ARGB_8888)
            val c = Canvas(b)
            c.drawColor(-1)
            dot.clock = { now }
            pill.clock = { now }
            c.drawBitmap(Pictures.of(dot, dot.touchPx(), dot.touchPx()), (dot.pillPx() - dot.touchPx()).toFloat(), 0f, null)
            if (withPill) c.drawBitmap(Pictures.of(pill, dot.pillPx(), dot.touchPx()), 0f, 0f, null)
            return b
        }
        val alone = both(1000, false)
        pill.blank = false
        m.handOver(true, 1000)
        for (ms in listOf(0L, 30L, 60L)) {
            val over = both(1000 + ms, true)
            var worst = 0
            for (y in 0 until over.height) for (x in 0 until 30) worst = maxOf(worst, abs((over.getPixel(over.width - 1 - x, y) and 255) - (alone.getPixel(over.width - 1 - x, y) and 255)))
            assertTrue("differs by $worst after $ms ms", worst <= 24)
        }
    }

    @Test
    fun pillOnTheLeftEdge() {
        sheet("pill-left-edge", 2, listOf(
            frame(State.LISTENING, 4000, pill = true, left = false), frame(State.HANDSFREE, 4000, pill = true, left = false),
            frame(State.LISTENING, 4000, pill = true, left = false, cancel = true),
            frame(State.HANDSFREE, 4000, pill = true, left = false, quiet = 0.12f),
        ))
    }

    @Test
    fun melting() {
        val steps = listOf(
            State.IDLE to State.LISTENING, State.IDLE to State.HANDSFREE, State.HANDSFREE to State.PROCESSING,
            State.PROCESSING to State.DONE, State.PROCESSING to State.ERROR, State.DONE to State.IDLE, State.LOADING to State.IDLE,
        )
        sheet("melting", 7, steps.flatMap { (a, b) -> listOf(0L, 30, 60, 90, 120, 150, 185).map { frame(b, it, a) } })
    }
}
