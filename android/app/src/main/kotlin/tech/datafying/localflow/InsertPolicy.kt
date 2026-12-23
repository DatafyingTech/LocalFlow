package tech.datafying.localflow

import android.view.inputmethod.EditorInfo

/**
 * The decisions InsertionService makes, kept free of Android objects so they can be unit-tested.
 * (EditorInfo's constants are compile-time ints, inlined, so the JVM tests can use them.)
 */
object InsertPolicy {

    /** How a result reached the app. [wire] is the `last_insert` value in docs/API.md. */
    enum class Method(val wire: String) {
        /** Committed through the accessibility input connection (Android 13+), like the keyboard. */
        COMMIT("commit"),
        /** ACTION_SET_TEXT on the focused editable node. */
        SETTEXT("settext"),
        /** Clipboard + ACTION_PASTE on the focused node. */
        PASTE("paste"),
        /** Only copied; the user has to paste it. */
        CLIPBOARD("clipboard"),
    }

    /** `last_insert` when the previous dictation delivered nothing (empty audio, an error). */
    const val WIRE_NONE = "none"

    /** API 33 = Android 13, where AccessibilityService.InputMethod arrived. */
    const val INPUT_METHOD_API = 33

    /** Attempts in order. The last one (clipboard) always succeeds. */
    fun order(sdkInt: Int): List<Method> =
        if (sdkInt >= INPUT_METHOD_API) {
            listOf(Method.COMMIT, Method.SETTEXT, Method.PASTE, Method.CLIPBOARD)
        } else {
            listOf(Method.SETTEXT, Method.PASTE, Method.CLIPBOARD)
        }

    /**
     * Whether the input connection can take the text. Null = go ahead; otherwise the short reason
     * it cannot, which ends up in the log and in Recent insertions.
     */
    fun commitBlocker(hasConnection: Boolean, inputStarted: Boolean, inputType: Int?): String? = when {
        !hasConnection -> "no input connection"
        !inputStarted -> "no editor has input"
        inputType == null -> "no editor info"
        inputType and EditorInfo.TYPE_MASK_CLASS == EditorInfo.TYPE_NULL -> "focused view is not a text editor"
        else -> null
    }

    /**
     * Whether an editor of this input type takes line breaks; null when the type does not tell.
     * (TYPE_TEXT_FLAG_IME_MULTI_LINE is about the keyboard: the field itself still has one line.)
     */
    fun multiline(inputType: Int?): Boolean? = when (inputType?.and(EditorInfo.TYPE_MASK_CLASS)) {
        null, EditorInfo.TYPE_NULL -> null
        EditorInfo.TYPE_CLASS_TEXT -> inputType and EditorInfo.TYPE_TEXT_FLAG_MULTI_LINE != 0
        else -> false                                  // numbers, phone numbers, dates
    }

    /** The text as the field can take it. A field that nothing is known about gets it unchanged. */
    fun fit(text: String, multiline: Boolean?): String = if (multiline == false) TextSplice.oneLine(text) else text

    /**
     * Browsers and React Native take a committed line break that comes alone for the Enter key, which
     * sends the message in many chats. Such a text goes in another way. Null = safe to commit.
     */
    fun breakBlocker(text: String): String? =
        if (text.isBlank() && TextSplice.hasBreak(text)) "a line break alone could act as Enter" else null

    /**
     * Separator rule for a commit at the cursor. [beforeCursor] is the text before the cursor when
     * the editor reported it, else null; then the remembered "previous was hands-free" flag decides
     * on its own (a result never ends in whitespace, so the previous one needs the space).
     */
    fun commitSeparator(beforeCursor: CharSequence?, separate: Boolean): Boolean =
        if (beforeCursor == null) separate else TextSplice.needsSeparator(beforeCursor.toString(), separate)

    enum class EnterVia { EDITOR_ACTION, ENTER_KEY }

    data class EnterPlan(val via: EnterVia, val action: Int = EditorInfo.IME_ACTION_UNSPECIFIED)

    /**
     * "Press enter" the way a keyboard does: an editor that advertises an action (Send, Search,
     * Go, Done, Next...) gets that action; one that says "no enter action" (plain multi-line
     * fields) or advertises none gets a real Enter key.
     */
    fun enterPlan(inputType: Int, imeOptions: Int): EnterPlan {
        if (imeOptions and EditorInfo.IME_FLAG_NO_ENTER_ACTION != 0) return EnterPlan(EnterVia.ENTER_KEY)
        val action = imeOptions and EditorInfo.IME_MASK_ACTION
        if (action == EditorInfo.IME_ACTION_NONE || action == EditorInfo.IME_ACTION_UNSPECIFIED) {
            return EnterPlan(EnterVia.ENTER_KEY)
        }
        // Same as AOSP LatinIME: multi-line alone does not matter, only NO_ENTER_ACTION does
        // (TextView sets that flag itself on plain multi-line fields).
        if (inputType and EditorInfo.TYPE_MASK_CLASS == EditorInfo.TYPE_NULL) return EnterPlan(EnterVia.ENTER_KEY)
        return EnterPlan(EnterVia.EDITOR_ACTION, action)
    }
}
