package tech.datafying.localflow

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import tech.datafying.localflow.DotView.Region
import tech.datafying.localflow.DotView.State

class DotMotionTest {

    @Test
    fun `eases like the dot on the PC`() {
        assertEquals(0f, DotArt.ease(0f), 0f)
        assertEquals(0.3672f, DotArt.ease(0.25f), 1e-4f)
        assertEquals(0.8125f, DotArt.ease(0.5f), 1e-4f)
        assertEquals(1f, DotArt.ease(1f), 0f)
        assertEquals(1f, DotArt.ease(3f), 0f)
    }

    @Test
    fun `a quiet voice moves the bars too`() {
        assertEquals(0f, DotArt.loudness(0f), 0f)
        assertEquals(0f, DotArt.loudness(0.001f), 0f)
        assertTrue(DotArt.loudness(0.005f) > 0.3f)
        assertTrue(DotArt.loudness(0.02f) > 0.6f)
        assertEquals(1f, DotArt.loudness(0.5f), 0f)
    }

    @Test
    fun `a dot at rest is not redrawn`() {
        for (s in listOf(State.IDLE, State.PAUSED, State.DONE, State.ERROR)) {
            val m = DotMotion()
            m.go(State.PROCESSING, 0)
            assertTrue(m.moves(5000))
            m.go(s, 5000)
            assertTrue(m.moves(5050))
            m.at(5050)
            assertFalse("$s", m.moves(7000))
        }
    }

    @Test
    fun `with animations off everything is immediate and still`() {
        val m = DotMotion(speed = 0f)
        m.go(State.LISTENING, 0)
        m.open(true, 0)
        m.at(0)
        assertEquals(1f, m.open, 0f)
        assertFalse(m.moves(0))
        val quiet = m.strokes.copyOf()
        m.at(500)
        assertArrayEquals(quiet, m.strokes, 0f)
        m.hear(0.1f, 600)                                    // but the bars still show the voice
        m.at(600)
        assertFalse(quiet.contentEquals(m.strokes))
    }

    @Test
    fun `slower animations take longer`() {
        val m = DotMotion(speed = 5f)
        m.open(true, 0)
        m.at(500)
        assertTrue(m.open < 1f)
        m.at(1100)
        assertEquals(1f, m.open, 0f)
    }

    @Test
    fun `nothing jumps when the state changes in the middle of a change`() {
        val m = DotMotion()
        m.go(State.HANDSFREE, 1000)
        m.open(true, 1000)
        m.at(1090)
        val strokes = m.strokes.copyOf()
        val open = m.open
        m.go(State.PROCESSING, 1090)
        m.open(false, 1090)
        m.at(1090)
        assertArrayEquals(strokes, m.strokes, 1e-4f)
        assertEquals(open, m.open, 1e-4f)
    }

    @Test
    fun `the waveform keeps what was said for a while and then forgets it`() {
        val m = DotMotion()
        m.go(State.LISTENING, 0)
        m.open(true, 0)
        fun tallest() = (m.strokes.indices step DotArt.FIELDS).maxOf { m.strokes[it + 3] - m.strokes[it + 1] }
        for (t in 0L..400 step 20) {
            m.hear(0.1f, t)
            m.at(t)
        }
        for (t in 420L..900 step 20) {
            m.hear(0f, t)
            m.at(t)
        }
        assertTrue(tallest() > 8)
        for (t in 920L..4000 step 20) m.at(t)
        assertTrue(tallest() < 3)
    }

    @Test
    fun `releasing where the pill was opened sends, on either edge of the screen`() {
        fun at(dp: Int) = DotView.regionAt(dp * 3.75f, 3.75f, tickAtHome = true)
        for (dp in listOf(-20, 0, 20)) assertEquals(Region.CONFIRM, at(dp))
        assertEquals(Region.DOT, at(76))
        for (dp in listOf(130, 152)) assertEquals(Region.CANCEL, at(dp))
    }

    @Test
    fun `the X and the tick can change places`() {
        fun at(dp: Int) = DotView.regionAt(dp * 3.75f, 3.75f, tickAtHome = false)
        assertEquals(Region.CANCEL, at(0))
        assertEquals(Region.DOT, at(76))
        assertEquals(Region.CONFIRM, at(152))
    }
}
