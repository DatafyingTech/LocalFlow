package tech.datafying.localflow

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import tech.datafying.localflow.InsertPolicy.Method

/** A dictated text either arrives exactly once, or the user is told that it did not. */
class DeliveryTest {

    private var time = 0L

    /** An app with one text field, and all the ways in which it can lose a text. */
    private inner class App(var text: String = "", var caret: Int = text.length) : Delivery.Field {
        /** The app replaced its own text: Android drops everything sent on the old connection. */
        var staleChannel = false
        var channelReadable = true
        var nodeReadable = true
        var takesCommit = true
        var takesSetText = true
        /** ACTION_SET_TEXT says yes and does nothing. */
        var pretendsSetText = false
        var takesPaste = true
        var blocker: String? = null
        /** How long the app needs to show a change. */
        var delay = 0L
        var limit = Int.MAX_VALUE
        /** Takes the text into a model of its own and empties the field, as editors on web pages do. */
        var swallows = false
        var swallowed = ""
        var shows: (String) -> String = { it }
        var reconnectsAt = Long.MAX_VALUE

        var clipboard: String? = null
        var moves = 0
        var commits = 0
        var enters = mutableListOf<Boolean>()
        private var due: Pair<Long, () -> Unit>? = null

        private fun settle() {
            due?.let { (at, change) -> if (time >= at) { due = null; change() } }
            if (time >= reconnectsAt) staleChannel = false
        }

        private fun type(piece: String) {
            if (swallows) { swallowed += piece; return }
            due = (time + delay) to {
                val piece = piece.take(limit - text.length)
                text = text.substring(0, caret) + piece + text.substring(caret)
                caret += piece.length
                moves++
            }
            settle()
        }

        override fun look(): Delivery.Look {
            settle()
            val t = shows(text)
            val at = if (t.length == text.length) caret else t.length
            return Delivery.Look(
                if (channelReadable && !staleChannel && blocker == null) {
                    Delivery.Near(t.substring(0, at).takeLast(Delivery.AROUND), t.substring(at).take(Delivery.AROUND), at)
                } else null,
                if (nodeReadable) Delivery.Whole(t, at, at) else null,
                moves,
            )
        }

        override fun commitBlocker() = blocker
        override fun commit(text: String) {
            commits++
            if (takesCommit && !staleChannel) type(text)
        }

        override fun setText(text: String, caret: Int): String? {
            if (!nodeReadable) return "no focused text field"
            if (pretendsSetText) return null
            if (!takesSetText) return "SET_TEXT refused"
            this.text = text
            this.caret = caret
            return null
        }

        override fun paste(text: String): String? {
            clipboard = text
            if (!takesPaste) return "paste refused"
            type(text)
            return null
        }

        override fun copy(text: String) { clipboard = text }
        override fun enter(likeKeyboard: Boolean) { enters += likeKeyboard }
    }

    private fun App.dictate(said: String, separate: Boolean = true, enter: Boolean = false, sdk: Int = 35) =
        Delivery(this, { time }, { time += it }).deliver(said, separate, enter, InsertPolicy.order(sdk))

    @Test
    fun `a text that arrives is confirmed at once and typed once`() {
        val app = App("Hi.")
        val out = app.dictate("How are you?")
        assertEquals(Delivery.Outcome(Method.COMMIT, true, emptyList()), out)
        assertEquals("Hi. How are you?", app.text)
        assertEquals(null, app.clipboard)
        assertEquals(0L, time)
    }

    @Test
    fun `after a message was sent the next dictation still arrives`() {
        val app = App()
        app.dictate("On my way.")
        app.text = ""                                        // sent: the messenger empties its box
        app.caret = 0
        app.staleChannel = true
        val out = app.dictate("See you soon.")
        assertEquals("See you soon.", app.text)
        assertEquals(Method.SETTEXT, out.method)
        assertTrue(out.confirmed)
        assertEquals(listOf("commit: ${Delivery.LOST}"), out.notes)
        app.dictate("Bye.")
        assertEquals("See you soon. Bye.", app.text)
        assertTrue("took $time ms for two", time <= 1200)
    }

    @Test
    fun `when the app opens a new connection the keyboard's way is used again`() {
        val app = App("Hi.").apply { staleChannel = true; takesSetText = false; reconnectsAt = 200 }
        val out = app.dictate("There.")
        assertEquals(Method.COMMIT, out.method)
        assertEquals("Hi. There.", app.text)
        assertEquals(2, app.commits)
    }

    @Test
    fun `a slow app does not get the text twice`() {
        for (ms in listOf(5L, 60L, 300L, 1100L)) {
            val app = App("Hi.").apply { delay = ms }
            assertEquals(Method.COMMIT, app.dictate("There.").method)
            assertEquals("Hi. There.", app.text)
        }
    }

    @Test
    fun `an app that is slower still does not get it twice either`() {
        val app = App("Hi.").apply { delay = 1250 }
        app.dictate("There.")
        time += 5000
        app.look()
        assertEquals(1, Regex("There").findAll(app.text).count())
    }

    @Test
    fun `saying the same thing again types it again`() {
        val app = App("Heading over now.")
        assertEquals(Method.COMMIT, app.dictate("Heading over now.").method)
        assertEquals("Heading over now. Heading over now.", app.text)
        app.staleChannel = true
        assertEquals(Method.SETTEXT, app.dictate("Heading over now.").method)
        assertEquals("Heading over now. Heading over now. Heading over now.", app.text)
    }

    @Test
    fun `in the middle of a text it goes to the cursor`() {
        for (stale in listOf(false, true)) {
            val app = App("Dear Sam, bye", 9).apply { staleChannel = stale }
            assertTrue(app.dictate("thank you.").confirmed)
            assertEquals("Dear Sam, thank you. bye", app.text)
        }
    }

    @Test
    fun `a refused method is followed by the next one`() {
        val app = App("Hi.").apply { staleChannel = true; takesSetText = false }
        assertEquals(Method.PASTE, app.dictate("There.").method)
        assertEquals("Hi. There.", app.text)
    }

    @Test
    fun `an app that claims to have taken the text is not believed`() {
        val app = App("Hi.").apply { staleChannel = true; pretendsSetText = true; takesPaste = false }
        val out = app.dictate("There.")
        assertEquals(Method.CLIPBOARD, out.method)
        assertEquals("Hi.", app.text)
        assertEquals(" There.", app.clipboard)
        assertEquals(listOf("commit: ${Delivery.LOST}", "settext: ${Delivery.LOST}", "paste: paste refused"), out.notes)
    }

    @Test
    fun `an app that shows nothing gets it once, with a copy to be safe`() {
        val app = App().apply { nodeReadable = false; channelReadable = false; takesCommit = false }
        val out = app.dictate("Hello.", separate = false)
        assertFalse(out.confirmed)
        assertEquals(1, app.commits)
        assertEquals("Hello.", app.clipboard)
    }

    @Test
    fun `a cursor that moves is enough for an app whose text cannot be read`() {
        val app = App().apply { nodeReadable = false; channelReadable = false; delay = 40 }
        assertEquals(Delivery.Outcome(Method.COMMIT, true, emptyList()), app.dictate("Hello."))
        assertEquals(null, app.clipboard)
    }

    @Test
    fun `fields that show something else than was typed`() {
        for (shown in listOf<(String) -> String>({ "•".repeat(it.length) }, { it.uppercase() }, { it.replace(' ', '\u00A0') })) {
            val app = App().apply { shows = shown }
            assertEquals(Method.COMMIT, app.dictate("Hello out there.").method)
            assertEquals("Hello out there.", app.text)
        }
    }

    @Test
    fun `a text that is cut off is copied and not tried again`() {
        for (room in listOf(4, 14)) {
            val app = App("Hi.").apply { limit = 3 + room }
            val out = app.dictate("Hello out there.", separate = false, enter = true)
            assertEquals(Delivery.Outcome(Method.COMMIT, false, listOf("commit: ${Delivery.CUT}")), out)
            assertEquals("Hi." + "Hello out there.".take(room), app.text)
            assertEquals("Hello out there.", app.clipboard)
            assertEquals("not sent half", emptyList<Boolean>(), app.enters)
        }
    }

    @Test
    fun `an editor that keeps its text elsewhere gets it once`() {
        val app = App().apply { swallows = true }
        assertFalse(app.dictate("Hello.").confirmed)
        assertEquals("Hello.", app.swallowed)
        assertEquals("Hello.", app.clipboard)
    }

    @Test
    fun `a paste that nobody can see is not called done`() {
        val app = App().apply { blocker = "no editor has input"; nodeReadable = false; swallows = true }
        val out = app.dictate("Hello.", separate = false)
        assertEquals(Method.PASTE, out.method)
        assertFalse(out.confirmed)
        assertEquals("Hello.", app.clipboard)
    }

    @Test
    fun `a new connection helps an app whose text accessibility cannot read, too`() {
        val app = App("Hi.").apply { staleChannel = true; nodeReadable = false; reconnectsAt = 200 }
        assertTrue(app.dictate("There.").confirmed)
        assertEquals("Hi. There.", app.text)
    }

    @Test
    fun `a cursor that the user moves does not stand for a text that is not there`() {
        val app = object : Delivery.Field by App("Hi.").apply({ staleChannel = true }) {
            var looks = 0
            override fun look() = Delivery.Look(null, Delivery.Whole("Hi.", 3, 3), looks++)
        }
        assertFalse(Delivery(app, { time }, { time += it }).deliver("There.", true, false, InsertPolicy.order(35)).confirmed)
    }

    @Test
    fun `older Android gives a slow page its time, too`() {
        val app = App("Hi.").apply { blocker = "needs Android 13"; takesSetText = false; delay = 900 }
        assertEquals(Method.PASTE, app.dictate("There.", sdk = 31).method)
        assertEquals("Hi. There.", app.text)
    }

    @Test
    fun `a long text is recognised by its end`() {
        val long = (1..900).joinToString(" ") { "word$it" }
        val app = App("Start.")
        assertEquals(Delivery.Outcome(Method.COMMIT, true, emptyList()), app.dictate(long))
        app.nodeReadable = false
        assertEquals(Delivery.Outcome(Method.COMMIT, true, emptyList()), app.dictate(long))
    }

    @Test
    fun `enter is only pressed once the text is there, the same way it went in`() {
        val app = App()
        app.dictate("Send this.", enter = true)
        assertEquals(listOf(true), app.enters)
        val stale = App().apply { staleChannel = true }
        stale.dictate("Send this.", enter = true)
        assertEquals(listOf(false), stale.enters)
        val dead = App().apply { staleChannel = true; takesSetText = false; takesPaste = false }
        dead.dictate("Send this.", enter = true)
        assertEquals(emptyList<Boolean>(), dead.enters)
    }

    @Test
    fun `a line break alone is not committed`() {
        val app = App("Hi.")
        assertEquals(Method.SETTEXT, app.dictate("\n", separate = false).method)
        assertEquals(0, app.commits)
        assertEquals("Hi.\n", app.text)
    }

    @Test
    fun `older Android starts with the field itself`() {
        val app = App("Hi.").apply { blocker = "needs Android 13" }
        val out = app.dictate("There.", sdk = 31)
        assertEquals(Delivery.Outcome(Method.SETTEXT, true, emptyList()), out)
        assertEquals("Hi. There.", app.text)
    }
}
