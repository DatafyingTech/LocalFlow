package tech.datafying.localflow

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.InputMethod
import android.content.ClipData
import android.content.ClipboardManager
import android.content.ComponentName
import android.content.Context
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings as SysSettings
import android.text.Spanned
import android.text.style.CharacterStyle
import android.text.style.SuggestionSpan
import android.text.style.UnderlineSpan
import android.util.Log
import android.view.InputDevice
import android.view.KeyCharacterMap
import android.view.KeyEvent
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityWindowInfo
import android.view.inputmethod.EditorInfo
import androidx.annotation.RequiresApi
import tech.datafying.localflow.InsertPolicy.Method

/**
 * Types the PC's text into the focused field of whatever app is in front.
 *
 * Order of attempts ([InsertPolicy.order]; see docs/API.md, "What the phone should do with text"):
 *  1. Android 13+: commitText on the accessibility input connection, the same channel the
 *     keyboard and the native voice typing use. Works in Compose, React Native and WebViews,
 *     which often refuse the node actions below. Needs flagInputMethodEditor in
 *     res/xml/accessibility_service_config.xml.
 *  2. ACTION_SET_TEXT on the focused editable node (re-found now, not when recording started):
 *     splice at caret / over selection, then ACTION_SET_SELECTION after the new text;
 *  3. clipboard + ACTION_PASTE on that node;
 *  4. clipboard only (the overlay shows the red mark and says so).
 * After each attempt [Delivery] reads the field to see whether the text is really there.
 */
class InsertionService : AccessibilityService() {

    /**
     * What [insert] did. [confirmed] is false when the app does not show whether the text arrived.
     * [reason] lists why the better methods failed ("" when the first worked).
     */
    data class Result(val method: Method, val confirmed: Boolean, val reason: String, val pkg: String?)

    /** Where the user is about to dictate. [multiline] is null when nothing says whether it takes line breaks. */
    data class Field(val pkg: String?, val multiline: Boolean?)

    companion object {
        private const val TAG = "LocalFlow.Insert"
        /** Time budget for the slow tree walk that looks for a focused editable node. */
        private const val TREE_WALK_BUDGET_MS = 30L
        private const val TREE_WALK_MAX_NODES = 600

        @Volatile
        var instance: InsertionService? = null
            internal set

        /** Stands in for the focused field of another app, which tests do not have. */
        internal var fieldForTests: Delivery.Field? = null

        /**
         * Last known "the user can type right now": an editable node has input focus, an editor has
         * the input connection, or a keyboard window is showing. Only meaningful while [instance]
         * is non-null.
         */
        @Volatile
        var canType: Boolean = false
            internal set

        /**
         * Called (on the main thread) whenever [canType] is recomputed, and with false when the
         * service goes away. OverlayService sets this and posts to its main handler.
         */
        @Volatile
        var canTypeListener: ((Boolean) -> Unit)? = null

        /** True when the user has switched the service on in Settings > Accessibility. */
        fun isEnabled(context: Context): Boolean {
            val me = ComponentName(context, InsertionService::class.java)
            val enabled = SysSettings.Secure.getString(
                context.contentResolver, SysSettings.Secure.ENABLED_ACCESSIBILITY_SERVICES,
            ) ?: return false
            return enabled.split(':').any { ComponentName.unflattenFromString(it) == me }
        }

        /** Adds one line to Recent insertions on the setup screen. */
        fun record(context: Context, timeMs: Long, pkg: String?, method: Method, reason: String) {
            val s = Settings(context)
            s.recentInsertions = InsertLog.append(
                s.recentInsertions, InsertLog.Entry(timeMs, pkg ?: "", method.wire, reason),
            )
        }
    }

    private val main = Handler(Looper.getMainLooper())

    /** Bumped by the input method whenever the editor reports a new selection. */
    @Volatile
    private var selectionUpdates = 0

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
        Settings(this).accessWasOn = true
        AccessPrompt.cancel(this)
        Log.i(TAG, "service connected; input method ${if (Build.VERSION.SDK_INT >= InsertPolicy.INPUT_METHOD_API) "available" else "needs Android 13"}")
        publishCanType()
    }

    override fun onDestroy() {
        if (instance === this) instance = null
        publishCanType(false)
        main.removeCallbacksAndMessages(null)
        super.onDestroy()
    }

    override fun onUnbind(intent: android.content.Intent?): Boolean {
        if (instance === this) instance = null
        publishCanType(false)
        return super.onUnbind(intent)
    }

    /** Android 13+: only called because the config declares flagInputMethodEditor. */
    @RequiresApi(Build.VERSION_CODES.TIRAMISU)
    override fun onCreateInputMethod(): InputMethod = TypingInputMethod()

    /**
     * The accessibility side of the keyboard's input connection. Start/finish feed [canType] (a
     * Compose field with no focused editable node still starts input); selection updates help to
     * confirm a commit in apps whose text cannot be read.
     */
    @RequiresApi(Build.VERSION_CODES.TIRAMISU)
    private inner class TypingInputMethod : InputMethod(this@InsertionService) {
        override fun onStartInput(attribute: EditorInfo, restarting: Boolean) {
            super.onStartInput(attribute, restarting)
            main.post { publishCanType() }
        }

        override fun onFinishInput() {
            super.onFinishInput()
            // The "started" flag is cleared only after this returns: recompute afterwards.
            main.post { publishCanType() }
        }

        override fun onUpdateSelection(
            oldSelStart: Int, oldSelEnd: Int, newSelStart: Int, newSelEnd: Int,
            candidatesStart: Int, candidatesEnd: Int,
        ) {
            super.onUpdateSelection(oldSelStart, oldSelEnd, newSelStart, newSelEnd, candidatesStart, candidatesEnd)
            selectionUpdates++
        }
    }

    /**
     * Text insertion itself is on demand; events are only used to track whether the user can type
     * (which is what decides if the dot is shown). The event types come from
     * res/xml/accessibility_service_config.xml.
     */
    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        when (event?.eventType) {
            AccessibilityEvent.TYPE_VIEW_FOCUSED,
            AccessibilityEvent.TYPE_VIEW_TEXT_SELECTION_CHANGED,
            AccessibilityEvent.TYPE_VIEW_CLICKED,
            AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            AccessibilityEvent.TYPE_WINDOWS_CHANGED -> publishCanType()
            else -> {}
        }
    }

    override fun onInterrupt() {}

    /** Recomputes [canType] (or takes [forced]) and tells the listener when it changed. */
    private fun publishCanType(forced: Boolean? = null) {
        val now = forced ?: computeCanType()
        val changed = now != canType
        canType = now
        if (changed || forced != null) {
            try { canTypeListener?.invoke(now) } catch (e: Exception) { Log.w(TAG, "canType listener", e) }
        }
    }

    private fun computeCanType(): Boolean = try {
        editorHasInput() || focusedEditable() || windows.any { it.type == AccessibilityWindowInfo.TYPE_INPUT_METHOD }
    } catch (e: Exception) {
        Log.d(TAG, "computeCanType", e)
        false
    }

    /** Android 13+: a text editor currently has the (accessibility) input connection. */
    private fun editorHasInput(): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return false
        val im = inputMethod ?: return false
        return InsertPolicy.commitBlocker(
            im.currentInputConnection != null, im.currentInputStarted, im.currentInputEditorInfo?.inputType,
        ) == null
    }

    private fun focusedEditable(): Boolean = findFocusedNode()?.isEditable == true

    /** Package name of the app the user is dictating into, for the API's `app` field. */
    fun focusedPackage(): String? = try {
        findFocusedNode()?.packageName?.toString()
            ?: editorPackage()
            ?: rootInActiveWindow?.packageName?.toString()
    } catch (e: Exception) {
        null
    }

    /** The focused field, for the API's `app` and `multiline`. */
    fun focusedField(): Field = Field(
        focusedPackage(),
        try { takesBreaks { findFocusedNode() } } catch (e: Exception) { null },
    )

    private inline fun takesBreaks(crossinline node: () -> AccessibilityNodeInfo?): Boolean? {
        val info = if (editorHasInput() && Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            inputMethod?.currentInputEditorInfo
        } else null
        return InsertPolicy.multiline(info?.inputType, info?.imeOptions ?: 0) {
            node()?.takeIf { it.isEditable }?.isMultiLine
        }
    }

    private fun editorPackage(): String? {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return null
        val im = inputMethod ?: return null
        if (!im.currentInputStarted) return null
        return im.currentInputEditorInfo?.packageName
    }

    /**
     * Puts [text] into the focused field and checks that it arrived ([Delivery]). Takes a few frames, or
     * a second or two when an app does not play along: not for the main thread.
     *
     * @param separate this is a hands-free result following another hands-free result.
     * @param pressEnter the server said "press enter" and the user has that switch on.
     */
    fun insert(text: String, separate: Boolean, pressEnter: Boolean): Result {
        val now = System.currentTimeMillis()
        val field = fieldForTests ?: FocusedField()
        val pkg = try { focusedPackage() } catch (e: Exception) { null }
        val fitted = InsertPolicy.fit(
            text, try { takesBreaks { findTargetNode() } } catch (e: Exception) { null },
        )
        val out = Delivery(field, SystemClock::uptimeMillis)
            .deliver(fitted, separate, pressEnter, InsertPolicy.order(Build.VERSION.SDK_INT))
        val reason = out.notes.joinToString("; ")
        Log.i(TAG, "inserted ${text.length} chars into ${pkg ?: "?"} via ${out.method.wire}" + if (reason.isEmpty()) "" else " ($reason)")
        record(this, now, pkg, out.method, reason)
        return Result(out.method, out.confirmed, reason, pkg)
    }

    /** The field that has the focus right now, looked up again each time: apps rebuild theirs at will. */
    private inner class FocusedField : Delivery.Field {
        private val api33 = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU

        override fun look() = Delivery.Look(
            try { if (api33) near() else null } catch (e: Exception) { Log.d(TAG, "near", e); null },
            try { whole() } catch (e: Exception) { Log.d(TAG, "whole", e); null },
            selectionUpdates,
        )

        @RequiresApi(Build.VERSION_CODES.TIRAMISU)
        private fun near(): Delivery.Near? {
            if (commitBlocker() != null) return null
            val s = inputMethod?.currentInputConnection
                ?.getSurroundingText(Delivery.AROUND, Delivery.AROUND, 0) ?: return null
            val t = s.text.toString()
            val from = minOf(s.selectionStart, s.selectionEnd).coerceIn(0, t.length)
            val to = maxOf(s.selectionStart, s.selectionEnd).coerceIn(0, t.length)
            return Delivery.Near(t.substring(0, from), t.substring(to), if (s.offset < 0) -1 else s.offset + from)
        }

        private fun node(): AccessibilityNodeInfo? = findTargetNode()?.takeIf { n ->
            val typingInto = if (commitBlocker() == null) editorPackage() else null
            n.refresh() && n.isEditable && (typingInto == null || n.packageName?.toString() == typingInto)
        }

        private fun whole(): Delivery.Whole? {
            val n = node() ?: return null
            val t = n.text?.toString() ?: ""
            // Some apps report the hint as the text, without saying that it is one.
            if (n.isShowingHintText || (t.isNotEmpty() && t == n.hintText?.toString() && n.textSelectionEnd <= 0)) {
                return Delivery.Whole("", 0, 0)
            }
            return Delivery.Whole(t, n.textSelectionStart, n.textSelectionEnd)
        }

        override fun commitBlocker(): String? {
            if (!api33) return "needs Android 13"
            val im = inputMethod ?: return "no input method (service lacks flagInputMethodEditor; re-enable it)"
            return InsertPolicy.commitBlocker(
                im.currentInputConnection != null, im.currentInputStarted, im.currentInputEditorInfo?.inputType,
            )
        }

        override fun commit(text: String) {
            if (api33) inputMethod?.currentInputConnection?.commitText(text, 1, null)
        }

        override fun setText(text: String, caret: Int): String? {
            val n = node() ?: return "no focused text field"
            if (n.isPassword) return "a password only shows as dots, so it cannot be rewritten"
            if (hasLooks(n.text)) return "the text has formatting that would be lost"
            if (n.actionList.none { it.id == AccessibilityNodeInfo.ACTION_SET_TEXT }) return "node offers no SET_TEXT"
            return if (replaceText(n, text, caret)) null else "SET_TEXT refused"
        }

        /** Bold, links, mentions: more than letters. What the keyboard underlines does not count. */
        private fun hasLooks(text: CharSequence?): Boolean =
            (text as? Spanned)?.getSpans(0, text.length, CharacterStyle::class.java).orEmpty()
                .any { it !is SuggestionSpan && it !is UnderlineSpan }

        override fun paste(text: String): String? {
            val n = node() ?: return "no focused text field"
            copy(text)
            return if (n.performAction(AccessibilityNodeInfo.ACTION_PASTE)) null else "paste refused"
        }

        override fun copy(text: String) {
            val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            cm.setPrimaryClip(ClipData.newPlainText("LocalFlow", text))
        }

        override fun enter(likeKeyboard: Boolean) {
            if (likeKeyboard && api33) enterOnChannel() else findTargetNode()?.let { pressEnterOnNode(it) }
        }

        @RequiresApi(Build.VERSION_CODES.TIRAMISU)
        private fun enterOnChannel() {
            val ic = inputMethod?.currentInputConnection ?: return
            val info = inputMethod?.currentInputEditorInfo ?: return
            val plan = InsertPolicy.enterPlan(info.inputType, info.imeOptions)
            when (plan.via) {
                InsertPolicy.EnterVia.EDITOR_ACTION -> ic.performEditorAction(plan.action)
                InsertPolicy.EnterVia.ENTER_KEY -> {
                    ic.sendKeyEvent(enterKey(KeyEvent.ACTION_DOWN))
                    ic.sendKeyEvent(enterKey(KeyEvent.ACTION_UP))
                }
            }
            Log.i(TAG, "press enter via ${plan.via} (action=${plan.action})")
        }
    }

    private fun replaceText(node: AccessibilityNodeInfo, text: String, caret: Int): Boolean {
        val args = Bundle().apply { putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text) }
        if (!node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) return false
        val sel = Bundle().apply {
            putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_START_INT, caret)
            putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_END_INT, caret)
        }
        node.performAction(AccessibilityNodeInfo.ACTION_SET_SELECTION, sel)
        return true
    }

    /** An Enter key event shaped like the soft keyboard's. */
    private fun enterKey(action: Int): KeyEvent {
        val t = SystemClock.uptimeMillis()
        return KeyEvent(
            t, t, action, KeyEvent.KEYCODE_ENTER, 0, 0, KeyCharacterMap.VIRTUAL_KEYBOARD, 0,
            KeyEvent.FLAG_SOFT_KEYBOARD or KeyEvent.FLAG_KEEP_TOUCH_MODE, InputDevice.SOURCE_KEYBOARD,
        )
    }

    /** Cheap lookup (used for canType and the package name): input focus in the active window or any app window. */
    private fun findFocusedNode(): AccessibilityNodeInfo? {
        rootInActiveWindow?.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)?.let { return it }
        // The active window can be a system dialog or our own overlay; look through app windows too.
        for (w in windows) {
            if (w.type != AccessibilityWindowInfo.TYPE_APPLICATION) continue
            w.root?.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)?.let { return it }
        }
        return null
    }

    /**
     * Insertion-time lookup. The node captured when recording started may be stale (Compose
     * rebuilds its tree), so search now: input focus in the active window, then in every
     * interactive window, then a bounded walk for a node that is focused and editable.
     */
    private fun findTargetNode(): AccessibilityNodeInfo? {
        rootInActiveWindow?.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)?.let { return it }
        val roots = windows.filter { it.type != AccessibilityWindowInfo.TYPE_INPUT_METHOD }.mapNotNull { it.root }
        for (r in roots) r.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)?.let { return it }

        val deadline = SystemClock.uptimeMillis() + TREE_WALK_BUDGET_MS
        var visited = 0
        val queue = ArrayDeque<AccessibilityNodeInfo>()
        rootInActiveWindow?.let { queue.add(it) }
        queue.addAll(roots)
        while (queue.isNotEmpty()) {
            if (visited >= TREE_WALK_MAX_NODES || SystemClock.uptimeMillis() > deadline) {
                Log.d(TAG, "tree walk gave up after $visited nodes")
                break
            }
            val n = queue.removeFirst()
            visited++
            if (n.isFocused && n.isEditable) return n
            for (i in 0 until n.childCount) n.getChild(i)?.let { queue.add(it) }
        }
        return null
    }

    /**
     * Node fallback for "press enter". ACTION_IME_ENTER (Android 11+) is the documented equivalent
     * of the keyboard's Enter key; older versions get a newline at the caret.
     */
    private fun pressEnterOnNode(node: AccessibilityNodeInfo) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            if (node.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id)) return
        }
        node.refresh()
        val t = node.text?.toString() ?: ""
        val caret = node.textSelectionEnd.let { if (it < 0) t.length else it.coerceAtMost(t.length) }
        val r = TextSplice.splice(t, caret, caret, "\n", separate = false)
        replaceText(node, r.text, r.caret)
    }
}
