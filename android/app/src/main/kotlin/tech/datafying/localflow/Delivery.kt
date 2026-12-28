package tech.datafying.localflow

import tech.datafying.localflow.InsertPolicy.Method

/**
 * Gets a text into a field and makes sure that it arrived. Free of Android objects, so that every way
 * in which an app can lose a text is covered by a unit test.
 *
 * The keyboard's channel does not report failure. When an app replaces its own text (a messenger that
 * empties the box after sending), Android renumbers the channel and silently drops whatever still comes
 * in under the old number. So the field is read back after each attempt, and the next method only runs
 * when the text is not there.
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

    /** [confirmed] is false when neither source could show whether the text arrived. */
    data class Outcome(val method: Method, val confirmed: Boolean, val notes: List<String>)

    private enum class Seen { YES, NO, CANNOT_TELL }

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
            if (why == LOST && method == Method.COMMIT) {
                // The channel was dead when the text went in, so that text is gone. It is worth a second
                // try when the app has opened a new channel since.
                val now = field.look()
                if (start.channel == null && now.channel != null && field.commitBlocker() == null) {
                    notes += "commit: sent again on a new connection"
                    start = now
                    piece = piece(text, separate, start)
                    why = attempt(method, text, piece, separate, start)
                }
            }
            when (why) {
                null -> return done(method, pressEnter, notes)
                UNSEEN -> {
                    if (pressEnter) field.enter(method == Method.COMMIT)
                    field.copy(piece)
                    return Outcome(method, false, notes + "${method.wire}: $UNSEEN")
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

    /** Null = the text is in the field; [UNSEEN] = nobody can tell; anything else = it is not. */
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
        return when (watch(piece, start)) {
            Seen.YES -> null
            Seen.NO -> LOST
            // These two do report whether the app took them, unlike the channel.
            Seen.CANNOT_TELL -> if (method == Method.COMMIT) UNSEEN else null
        }
    }

    /** Looks until the text is there, or for as long as an app that is alive may need to show it. */
    private fun watch(piece: String, start: Look): Seen {
        val began = clock()
        var wait = FIRST_PAUSE_MS
        while (true) {
            val now = field.look()
            if (landed(piece, start, now)) return Seen.YES
            val channel = start.channel != null && now.channel != null
            val node = start.node != null && now.node != null
            val limit = if (channel) SLOW_MS else GONE_MS
            // Apps that draw their own text can leave it unreadable, yet report that the cursor moved.
            val moved = !channel && now.moves != start.moves
            if (moved && !node) return Seen.YES
            if (clock() - began >= limit) {
                return if (moved) Seen.YES else if (channel || node) Seen.NO else Seen.CANNOT_TELL
            }
            pause(wait)
            wait = (wait * 2).coerceAtMost(LONGEST_PAUSE_MS)
        }
    }

    companion object {
        const val LOST = "the text did not arrive"
        const val UNSEEN = "the app does not show whether the text arrived"

        /** How long to keep looking while the channel answers, and when it does not. */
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

        private fun inChannel(piece: String, start: Look, now: Look): Boolean {
            val b = start.channel
            val n = now.channel ?: return false
            val there = plain(n.before).trimEnd().endsWith(plain(piece).trim().takeLast(TAIL))
            // A channel that only now answers says nothing about what was there before; the node may.
            if (b == null) return there && (start.node == null || now.node == null)
            if (n == b) return false
            return there || (b.at >= 0 && grew(n.at - b.at, piece))
        }

        private fun inNode(piece: String, b: Whole?, n: Whole?): Boolean {
            if (b == null || n == null) return false
            val wanted = TextSplice.splice(b.text, b.start, b.end, piece, separate = false).text
            if (n.text == wanted) return true
            if (n.text == b.text) return false
            val words = plain(piece).trim()
            if (count(plain(n.text), words) > count(plain(b.text), words)) return true
            return grew(n.text.length - (b.text.length - Math.abs(b.end - b.start)), piece)
        }

        /** For fields that show something else than what went in: dots for a password, a length limit, capitals. */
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
