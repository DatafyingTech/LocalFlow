package tech.datafying.localflow

import tech.datafying.localflow.InsertPolicy.Method

/**
 * Gets a text into a field and makes sure that it arrived. Free of Android objects, so that every way
 * in which an app can lose a text is covered by a unit test.
 *
 * The keyboard's channel does not report failure. When an app replaces its own text (a messenger that
 * empties the box after sending), Android renumbers the channel and silently drops whatever still comes
 * in under the old number. So the field is read back after each attempt, and the next method only runs
 * when the text is certainly not there. In doubt nothing is typed again: the text is copied as well.
 *
 * Blocks for as long as that takes (a frame or two when all is well): not for the main thread.
 */
class Delivery(
    private val field: Field,
    private val clock: () -> Long,
    private val pause: (Long) -> Unit = { Thread.sleep(it) },
) {

    /** The text around the cursor as the keyboard's channel reports it. [at] is the cursor, -1 when not told. */
    data class Near(val before: String, val after: String, val at: Int)

    /** The whole field as accessibility reports it. Without a cursor, [start] and [end] are -1. */
    data class Whole(val text: String, val start: Int, val end: Int)

    /** Everything that can be known about the field at one moment; null = that source does not answer. */
    data class Look(val channel: Near?, val node: Whole?, val moves: Int)

    interface Field {
        fun look(): Look
        /** Why the keyboard's channel cannot be used, or null. */
        fun commitBlocker(): String?
        fun commit(text: String)
        /** Replaces the whole contents. Null = the app accepted it, else why not. */
        fun setText(text: String, caret: Int): String?
        fun paste(text: String): String?
        fun copy(text: String)
        fun enter(likeKeyboard: Boolean)
    }

    /** [confirmed] is false when nothing showed that all of the text arrived; it is on the clipboard then. */
    data class Outcome(val method: Method, val confirmed: Boolean, val notes: List<String>)

    private enum class Seen { YES, NO, PARTLY, CANNOT_TELL }

    /** [separate]: put a space before [text] unless the cursor follows one already. */
    fun deliver(text: String, separate: Boolean, pressEnter: Boolean, methods: List<Method>): Outcome {
        val notes = mutableListOf<String>()
        var start = field.look()
        var piece = piece(text, separate, start)

        var gaveUpOn: Method? = null

        for (method in methods) {
            if (method == Method.CLIPBOARD) break
            gaveUpOn?.let {
                // It may still have come through in the meantime.
                val now = field.look()
                if (landed(piece, start, now)) return done(it, pressEnter, notes)
                start = now
                piece = piece(text, separate, start)
            }
            var why = attempt(method, text, piece, separate, start)
            if ((why == LOST || why == UNSEEN) && method == Method.COMMIT && start.channel == null) {
                // The channel was dead when the text went in, so that text is gone. It is worth a second
                // try when the app has opened a new channel since.
                val now = field.look()
                if (landed(piece, start, now)) return done(method, pressEnter, notes)
                if (now.channel != null && now.moves == start.moves && field.commitBlocker() == null) {
                    notes += "commit: sent again on a new connection"
                    start = now
                    piece = piece(text, separate, start)
                    why = attempt(method, text, piece, separate, start)
                }
            }
            when (why) {
                null -> return done(method, pressEnter, notes)
                UNSEEN, CUT -> {
                    if (pressEnter && why == UNSEEN) field.enter(method == Method.COMMIT)
                    field.copy(piece)
                    return Outcome(method, false, notes + "${method.wire}: $why")
                }
                else -> {
                    notes += "${method.wire}: $why"
                    if (why == LOST) gaveUpOn = method
                }
            }
        }
        field.copy(piece)
        return Outcome(Method.CLIPBOARD, true, notes)
    }

    private fun done(method: Method, pressEnter: Boolean, notes: List<String>): Outcome {
        if (pressEnter) field.enter(method == Method.COMMIT)
        return Outcome(method, true, notes)
    }

    /** Null = the text is in the field; [UNSEEN] = nobody can tell; [CUT] = a part of it; anything else = it is not. */
    private fun attempt(method: Method, text: String, piece: String, separate: Boolean, start: Look): String? {
        val refused = try {
            when (method) {
                Method.COMMIT -> (field.commitBlocker() ?: InsertPolicy.breakBlocker(piece)).also { if (it == null) field.commit(piece) }
                Method.SETTEXT -> start.node?.let {
                    val r = TextSplice.splice(it.text, it.start, it.end, text, separate)
                    field.setText(r.text, r.caret)
                } ?: if (start.node == null) "no focused text field" else null
                Method.PASTE -> field.paste(piece)
                Method.CLIPBOARD -> null
            }
        } catch (e: InterruptedException) {
            throw e
        } catch (e: Exception) {
            "threw ${e.javaClass.simpleName}"
        }
        if (refused != null) return refused
        return when (watch(method, piece, start)) {
            Seen.YES -> null
            Seen.NO -> LOST
            Seen.PARTLY -> CUT
            Seen.CANNOT_TELL -> UNSEEN
        }
    }

    /** Looks until the text is there, or for as long as an app that is alive may need to show it. */
    private fun watch(method: Method, piece: String, start: Look): Seen {
        // Nothing comes of a commit on a channel that was dead already; everything else gets its time,
        // because an app that is only slow must not get the text a second time.
        val limit = if (method == Method.COMMIT && start.channel == null) GONE_MS else SLOW_MS
        val began = clock()
        var wait = FIRST_PAUSE_MS
        while (true) {
            val now = field.look()
            if (landed(piece, start, now)) return Seen.YES
            val channel = start.channel != null && now.channel != null
            val node = start.node != null && now.node != null
            val moved = now.moves != start.moves
            // Apps that draw their own text can leave it unreadable, yet report that the cursor moved.
            if (moved && !channel && !node) return Seen.YES
            if (clock() - began >= limit) {
                return when {
                    cut(piece, start, now) -> Seen.PARTLY
                    // An open channel delivers. An app that shows nothing then keeps its text elsewhere,
                    // as editors on web pages do, and would take it a second time.
                    channel || moved || !node -> Seen.CANNOT_TELL
                    else -> Seen.NO
                }
            }
            pause(wait)
            wait = (wait * 2).coerceAtMost(LONGEST_PAUSE_MS)
        }
    }

    companion object {
        const val LOST = "the text did not arrive"
        const val UNSEEN = "the app does not show whether the text arrived"
        const val CUT = "only a part of the text fits"

        /** How long to keep looking, and how long when the channel was dead before anything was sent. */
        const val SLOW_MS = 1200L
        const val GONE_MS = 500L
        private const val FIRST_PAUSE_MS = 10L
        private const val LONGEST_PAUSE_MS = 80L
        /** Enough of a long text to recognise it by. */
        const val TAIL = 200
        /** What to ask the channel for on either side of the cursor. */
        const val AROUND = TAIL + 100

        private val SPACE = Regex("[\\s\\u00A0]+")
        private fun plain(s: String) = s.replace(SPACE, " ")

        private fun piece(text: String, separate: Boolean, at: Look): String {
            val before = at.channel?.before ?: at.node?.let { n ->
                n.text.substring(0, if (n.start < 0) n.text.length else minOf(n.start, n.end).coerceIn(0, n.text.length))
            }
            return if (InsertPolicy.commitSeparator(before, separate)) " $text" else text
        }

        /** Whether [piece] went into the field between [start] and [now]. */
        fun landed(piece: String, start: Look, now: Look): Boolean =
            inNode(piece, start.node, now.node) || inChannel(piece, start, now)

        /** Whether the field took only the first part of [piece], because it has a length limit. */
        private fun cut(piece: String, start: Look, now: Look): Boolean =
            isPart(addedToNode(start.node, now.node), piece) || isPart(addedToChannel(start.channel, now.channel), piece)

        private fun isPart(added: String, piece: String) =
            added.isNotBlank() && added.length < piece.length && plain(piece).startsWith(plain(added))

        private fun addedToNode(b: Whole?, n: Whole?): String {
            if (b == null || n == null || n.text.length <= b.text.length) return ""
            val from = b.text.commonPrefixWith(n.text).length
            return n.text.substring(from, from + n.text.length - b.text.length)
        }

        private fun addedToChannel(b: Near?, n: Near?): String =
            if (b == null || n == null || b.at < 0) "" else n.before.takeLast((n.at - b.at).coerceAtLeast(0))

        private fun inChannel(piece: String, start: Look, now: Look): Boolean {
            val b = start.channel
            val n = now.channel ?: return false
            val there = plain(n.before).trimEnd().endsWith(plain(piece).trim().takeLast(TAIL))
            // A channel that only now answers says nothing about what was there before; the node may.
            if (b == null) return there && (start.node == null || now.node == null)
            if (n == b) return false
            return there || (b.at >= 0 && grew(n.at - b.at, piece) && !isPart(addedToChannel(b, n), piece))
        }

        private fun inNode(piece: String, b: Whole?, n: Whole?): Boolean {
            if (b == null || n == null) return false
            val wanted = TextSplice.splice(b.text, b.start, b.end, piece, separate = false).text
            if (n.text == wanted) return true
            if (n.text == b.text) return false
            val words = plain(piece).trim()
            if (count(plain(n.text), words) > count(plain(b.text), words)) return true
            return grew(n.text.length - (b.text.length - Math.abs(b.end - b.start)), piece) && !isPart(addedToNode(b, n), piece)
        }

        /** For fields that show something else than what went in: dots for a password, capitals. */
        private fun grew(by: Int, piece: String) = by > 0 && by * 2 >= piece.length

        private fun count(text: String, words: String): Int {
            if (words.isEmpty()) return 0
            var n = 0
            var i = text.indexOf(words)
            while (i >= 0) {
                n++
                i = text.indexOf(words, i + words.length)
            }
            return n
        }
    }
}
