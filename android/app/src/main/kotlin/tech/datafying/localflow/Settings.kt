package tech.datafying.localflow

import android.content.Context
import android.content.SharedPreferences

/** All persisted state, in one SharedPreferences file. Keys are stable; do not rename them. */
class Settings(context: Context) {
    private val prefs: SharedPreferences =
        context.applicationContext.getSharedPreferences("localflow", Context.MODE_PRIVATE)

    var serverUrl: String
        get() = prefs.getString(KEY_URL, DEFAULT_URL)?.takeIf { it.isNotBlank() } ?: DEFAULT_URL
        set(v) = prefs.edit().putString(KEY_URL, normaliseUrl(v)).apply()

    var token: String
        get() = prefs.getString(KEY_TOKEN, "") ?: ""
        set(v) = prefs.edit().putString(KEY_TOKEN, v.trim()).apply()

    /** Who turns speech into text. Whoever had connected a PC before there was a choice keeps it. */
    var where: Where
        get() = Where.entries.firstOrNull { it.name == prefs.getString(KEY_WHERE, null) }
            ?: if (hasPc) Where.PC else Where.PHONE
        set(v) = prefs.edit().putString(KEY_WHERE, v.name).apply()

    /** From the first start on it is the user's own choice, whatever happens to the PC's address. */
    fun keepWhere() {
        if (!prefs.contains(KEY_WHERE)) where = where
    }

    /** [EITHER]: the PC while it answers, otherwise this phone. */
    enum class Where { PHONE, PC, EITHER }

    val hasPc: Boolean get() = serverUrl.isNotBlank() && token.isNotBlank()

    /** The speech model used on this phone. */
    var speechModel: SpeechModel
        get() = SpeechModel.entries.firstOrNull { it.name == prefs.getString(KEY_MODEL, null) } ?: SpeechModel.ACCURATE
        set(v) = prefs.edit().putString(KEY_MODEL, v.name).apply()

    /** Why the last download of a model stopped, "" when it did not. */
    fun downloadProblem(model: SpeechModel): String = prefs.getString("$KEY_PROBLEM${model.folder}", "") ?: ""
    fun setDownloadProblem(model: SpeechModel, why: String) = prefs.edit().putString("$KEY_PROBLEM${model.folder}", why).apply()

    var showDot: Boolean
        get() = prefs.getBoolean(KEY_SHOW_DOT, false)
        set(v) = prefs.edit().putBoolean(KEY_SHOW_DOT, v).apply()

    var pressEnter: Boolean
        get() = prefs.getBoolean(KEY_PRESS_ENTER, true)
        set(v) = prefs.edit().putBoolean(KEY_PRESS_ENTER, v).apply()

    var haptics: Boolean
        get() = prefs.getBoolean(KEY_HAPTICS, true)
        set(v) = prefs.edit().putBoolean(KEY_HAPTICS, v).apply()

    var sounds: Boolean
        get() = prefs.getBoolean(KEY_SOUNDS, false)
        set(v) = prefs.edit().putBoolean(KEY_SOUNDS, v).apply()

    /** Show the dot only while a text field is focused or the keyboard is up (needs the accessibility service). */
    var showOnlyWhenTyping: Boolean
        get() = prefs.getBoolean(KEY_SHOW_ONLY_WHEN_TYPING, true)
        set(v) = prefs.edit().putBoolean(KEY_SHOW_ONLY_WHEN_TYPING, v).apply()

    /** The listener is held weakly by SharedPreferences: the caller must keep a reference. */
    fun addListener(l: SharedPreferences.OnSharedPreferenceChangeListener) = prefs.registerOnSharedPreferenceChangeListener(l)
    fun removeListener(l: SharedPreferences.OnSharedPreferenceChangeListener) = prefs.unregisterOnSharedPreferenceChangeListener(l)

    /** The runtime microphone prompt has been shown at least once (after two denials Android stops showing it). */
    var micAsked: Boolean
        get() = prefs.getBoolean(KEY_MIC_ASKED, false)
        set(v) = prefs.edit().putBoolean(KEY_MIC_ASKED, v).apply()

    /** Dot position in window coordinates; -1 = never placed. */
    var dotX: Int
        get() = prefs.getInt(KEY_DOT_X, -1)
        set(v) = prefs.edit().putInt(KEY_DOT_X, v).apply()

    var dotY: Int
        get() = prefs.getInt(KEY_DOT_Y, -1)
        set(v) = prefs.edit().putInt(KEY_DOT_Y, v).apply()

    /** The edge the dot rests on; null until it has been dragged with a version that remembers it. */
    var dotOnRight: Boolean?
        get() = if (prefs.contains(KEY_DOT_ON_RIGHT)) prefs.getBoolean(KEY_DOT_ON_RIGHT, true) else null
        set(v) = prefs.edit().apply { if (v == null) remove(KEY_DOT_ON_RIGHT) else putBoolean(KEY_DOT_ON_RIGHT, v) }.apply()

    /** The accessibility service has connected at least once; lets app start spot Samsung switching it off. */
    var accessWasOn: Boolean
        get() = prefs.getBoolean(KEY_ACCESS_WAS_ON, false)
        set(v) = prefs.edit().putBoolean(KEY_ACCESS_WAS_ON, v).apply()

    /** Recent insertions, encoded by [InsertLog]. */
    var recentInsertions: String
        get() = prefs.getString(KEY_RECENT_INSERTIONS, "") ?: ""
        set(v) = prefs.edit().putString(KEY_RECENT_INSERTIONS, v).apply()

    companion object {
        const val DEFAULT_URL = ""  // filled in by "Paste setup line"; looks like http://localflow-pc.<tailnet>.ts.net

        private const val KEY_URL = "server_url"
        private const val KEY_TOKEN = "token"
        const val KEY_WHERE = "where"
        const val KEY_MODEL = "speech_model"
        private const val KEY_PROBLEM = "download_problem_"
        private const val KEY_SHOW_DOT = "show_dot"
        private const val KEY_PRESS_ENTER = "press_enter"
        private const val KEY_HAPTICS = "haptics"
        private const val KEY_SOUNDS = "sounds"
        const val KEY_SHOW_ONLY_WHEN_TYPING = "show_only_when_typing"
        private const val KEY_MIC_ASKED = "mic_asked"
        private const val KEY_DOT_X = "dot_x"
        private const val KEY_DOT_Y = "dot_y"
        private const val KEY_DOT_ON_RIGHT = "dot_on_right"
        private const val KEY_ACCESS_WAS_ON = "access_was_on"
        const val KEY_RECENT_INSERTIONS = "recent_insertions"

        /** Trim, add a scheme if missing, drop a trailing slash. */
        fun normaliseUrl(raw: String): String {
            var u = raw.trim()
            if (u.isEmpty()) return DEFAULT_URL
            if (!u.startsWith("http://") && !u.startsWith("https://")) u = "http://$u"
            return u.trimEnd('/')
        }

        /**
         * The PC tray copies "URL|TOKEN" to the clipboard under Phone setup.
         * Returns (url, token) or null when the text is not that shape.
         */
        fun parseSetupLine(text: String?): Pair<String, String>? {
            val line = text?.trim()?.lines()?.firstOrNull { it.contains('|') } ?: return null
            val bar = line.indexOf('|')
            val url = line.substring(0, bar).trim()
            val token = line.substring(bar + 1).trim()
            if (url.isEmpty() || token.isEmpty() || token.contains('|')) return null
            if (!url.startsWith("http://") && !url.startsWith("https://") && !url.contains('.')) return null
            return normaliseUrl(url) to token
        }
    }
}
