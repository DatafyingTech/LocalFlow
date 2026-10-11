package tech.datafying.localflow

/**
 * "Recent insertions" on the setup screen: the last [MAX] results, newest first, stored as one
 * SharedPreferences string (one tab-separated line per entry). Pure so it can be unit-tested;
 * org.json is not usable in plain JVM tests.
 */
object InsertLog {
    const val MAX = 15

    data class Entry(
        val timeMs: Long,
        /** Target app package, or "" when unknown. */
        val pkg: String,
        /** [InsertPolicy.Method.wire]. */
        val outcome: String,
        /** Why the better methods failed; "" when the first method worked. */
        val reason: String,
    )

    private fun clean(s: String): String = s.replace('\t', ' ').replace('\n', ' ').replace('\r', ' ').trim()

    fun encode(e: Entry): String = listOf(e.timeMs.toString(), clean(e.pkg), clean(e.outcome), clean(e.reason)).joinToString("\t")

    fun decode(line: String): Entry? {
        val parts = line.split('\t')
        if (parts.size < 3) return null
        val t = parts[0].toLongOrNull() ?: return null
        return Entry(t, parts[1], parts[2], parts.getOrElse(3) { "" })
    }

    fun parse(stored: String?): List<Entry> =
        stored.orEmpty().lines().filter { it.isNotBlank() }.mapNotNull { decode(it) }

    /** Puts [e] first and keeps at most [max] entries. */
    fun append(stored: String?, e: Entry, max: Int = MAX): String =
        (listOf(e) + parse(stored)).take(max).joinToString("\n") { encode(it) }

    /** Adds [note] to the reason of the entry recorded at [timeMs] (no-op when it has rolled off). */
    fun annotate(stored: String?, timeMs: Long, note: String): String =
        parse(stored).joinToString("\n") { e ->
            if (e.timeMs != timeMs) encode(e)
            else encode(e.copy(reason = if (e.reason.isBlank()) note else "${e.reason}; $note"))
        }
}
