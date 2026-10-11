package tech.datafying.localflow

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class InsertLogTest {

    private fun e(t: Long, pkg: String = "com.discord", outcome: String = "commit", reason: String = "") =
        InsertLog.Entry(t, pkg, outcome, reason)

    @Test
    fun newestFirstAndCappedAtFifteen() {
        var s = ""
        for (t in 1L..20L) s = InsertLog.append(s, e(t))
        val list = InsertLog.parse(s)
        assertEquals(15, list.size)
        assertEquals(20L, list.first().timeMs)
        assertEquals(6L, list.last().timeMs)
    }

    @Test
    fun roundTripsAndStripsSeparators() {
        val s = InsertLog.append("", e(5, "com.openai.chatgpt", "clipboard", "commit: no input connection;\tpaste\nrefused"))
        val back = InsertLog.parse(s).single()
        assertEquals("com.openai.chatgpt", back.pkg)
        assertEquals("clipboard", back.outcome)
        assertEquals("commit: no input connection; paste refused", back.reason)
    }

    @Test
    fun garbageLinesAreSkipped() {
        assertTrue(InsertLog.parse("not a line\n\nabc\tx\ty").isEmpty())
        assertTrue(InsertLog.parse(null).isEmpty())
    }

    @Test
    fun annotateAddsToTheMatchingEntryOnly() {
        var s = InsertLog.append("", e(1))
        s = InsertLog.append(s, e(2, reason = "x"))
        s = InsertLog.annotate(s, 1, "unconfirmed")
        s = InsertLog.annotate(s, 2, "y")
        val list = InsertLog.parse(s)
        assertEquals("x; y", list[0].reason)
        assertEquals("unconfirmed", list[1].reason)
    }
}
