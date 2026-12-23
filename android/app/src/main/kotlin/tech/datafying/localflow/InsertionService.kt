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
 *  4. clipboard only (the overlay toasts "Copied, paste it where you want").
 */
class InsertionService : AccessibilityService() {

    /** What [insert] did. [reason] lists why the better methods failed ("" when the first worked). */
    data class Result(val method: Method, val reason: String, val pkg: String?)

    /** Where the user is about to dictate. [multiline] is null when nothing says whether it takes line breaks. */
    data class Field(val pkg: String?, val multiline: Boolean?)

    companion object {
        private const val TAG = "LocalFlow.Insert"
        /** Characters before the cursor to ask for when deciding on the separator space. */
        private const val SURROUND_CHARS = 8
        /** Time budget for the slow tree walk that looks for a focused editable node. */
        private const val TREE_WALK_BUDGET_MS = 30L
        private const val TREE_WALK_MAX_NODES = 600
        /** After a commit, how long to wait for the editor to report a cursor move (diagnostics only). */
        private const val COMMIT_CONFIRM_MS = 800L

        @Volatile
        var instance: InsertionService? = null
            private set

        /**
         * Last known "the user can type right now": an editable node has input focus, an editor has
         * the input connection, or a keyboard window is showing. Only meaningful while [instance]
         * is non-null.
         */
        @Volatile
        var canType: Boolean = false
            private set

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
     * Compose field with no focused editable node still starts input); selection updates are how
     * a commit is confirmed after the fact.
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

    /** What the editor says about itself comes first; many apps leave the node's flag out. */
    private inline fun takesBreaks(node: () -> AccessibilityNodeInfo?): Boolean? {
        if (editorHasInput() && Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            InsertPolicy.multiline(inputMethod?.currentInputEditorInfo?.inputType)?.let { return it }
        }
        return node()?.takeIf { it.isEditable }?.isMultiLine
    }

    private fun editorPackage(): String? {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return null
        val im = inputMethod ?: return null
        if (!im.currentInputStarted) return null
        return im.currentInputEditorInfo?.packageName
    }

    /**
     * @param separate this is a hands-free result following another hands-free result.
     * @param pressEnter the server said "press enter" and the user has that switch on.
     */
    fun insert(text: String, separate: Boolean, pressEnter: Boolean): Result {
        val now = System.currentTimeMillis()
        val failures = mutableListOf<String>()
        var pkg: String? = null
        var nodeLooked = false
        var node: AccessibilityNodeInfo? = null
        var clipText: String? = null
        var committed = false

        fun target(): AccessibilityNodeInfo? {
            if (!nodeLooked) {
                nodeLooked = true
                node = try { findTargetNode() } catch (e: Exception) { Log.d(TAG, "findTargetNode", e); null }
                if (pkg == null) pkg = node?.packageName?.toString()
            }
            return node
        }

        fun clip(text: String) {
            if (clipText == text) return
            val n = target()
            val before = if (n != null && !n.isShowingHintText) {
                val t = n.text?.toString() ?: ""
                val cut = n.textSelectionStart.let { if (it < 0) t.length else it.coerceAtMost(t.length) }
                t.substring(0, cut)
            } else ""
            val c = if (TextSplice.needsSeparator(before, separate)) " $text" else text
            val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            cm.setPrimaryClip(ClipData.newPlainText("LocalFlow", c))
            clipText = text
        }

        /** For the ways that go through the node; the input connection knows its own editor. */
        fun fitted(): String = InsertPolicy.fit(text, takesBreaks { target() })

        var used = Method.CLIPBOARD
        for (m in InsertPolicy.order(Build.VERSION.SDK_INT)) {
            val failure: String? = try {
                when (m) {
                    Method.COMMIT ->
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                            tryCommit(text, separate, pressEnter) { pkg = pkg ?: it }
                        } else "needs Android 13"
                    Method.SETTEXT -> trySetText(target(), fitted(), separate, pressEnter)
                    Method.PASTE -> {
                        val n = target()
                        when {
                            n == null -> "no focused node"
                            else -> {
                                clip(fitted())
                                if (n.performAction(AccessibilityNodeInfo.ACTION_PASTE)) {
                                    if (pressEnter) pressEnterOnNode(n)
                                    null
                                } else "paste refused"
                            }
                        }
                    }
                    Method.CLIPBOARD -> { clip(text); null }   // for any field, so as it came
                }
            } catch (e: Exception) {
                "${m.wire} threw ${e.javaClass.simpleName}"
            }
            if (failure == null) {
                used = m
                committed = m == Method.COMMIT
                break
            }
            Log.i(TAG, "${m.wire} failed: $failure")
            failures += "${m.wire}: $failure"
        }

        if (pkg == null) pkg = try { focusedPackage() } catch (e: Exception) { null }
        val reason = failures.joinToString("; ")
        Log.i(TAG, "inserted ${text.length} chars into ${pkg ?: "?"} via ${used.wire}" + if (reason.isEmpty()) "" else " ($reason)")
        record(this, now, pkg, used, reason)
        if (committed) confirmCommitLater(now)
        return Result(used, reason, pkg)
    }

    /**
     * commitText returns nothing, so a field that silently ignores it looks like a success. The
     * editor normally reports the cursor move within a few frames; if it never does, note that in
     * Recent insertions (no retry: the text may well be there, and typing it twice is worse).
     */
    private fun confirmCommitLater(timeMs: Long) {
        val mark = selectionUpdates
        main.postDelayed({
            if (selectionUpdates == mark) {
                Log.w(TAG, "commit at $timeMs: the editor reported no cursor move")
                val s = Settings(this)
                s.recentInsertions = InsertLog.annotate(s.recentInsertions, timeMs, "unconfirmed: app reported no cursor move")
            }
        }, COMMIT_CONFIRM_MS)
    }

    /** Step 1 (Android 13+). Returns null on success, else why it could not be used. */
    @RequiresApi(Build.VERSION_CODES.TIRAMISU)
    private fun tryCommit(text: String, separate: Boolean, pressEnter: Boolean, onPkg: (String?) -> Unit): String? {
        val im = inputMethod ?: return "no input method (service lacks flagInputMethodEditor; re-enable it)"
        val ic = im.currentInputConnection
        val info = im.currentInputEditorInfo
        onPkg(info?.packageName)
        InsertPolicy.commitBlocker(ic != null, im.currentInputStarted, info?.inputType)?.let { return it }
        ic!!
        info!!
        val fitted = InsertPolicy.fit(text, InsertPolicy.multiline(info.inputType))
        InsertPolicy.breakBlocker(fitted)?.let { return it }

        // Only ask the editor what precedes the cursor when it matters (a hands-free follow-up).
        val before: CharSequence? = if (separate) {
            try {
                ic.getSurroundingText(SURROUND_CHARS, 0, 0)?.let { s ->
                    val t = s.text ?: ""
                    val cut = minOf(s.selectionStart, s.selectionEnd).coerceIn(0, t.length)
                    t.subSequence(0, cut)
                }
            } catch (e: Exception) {
                Log.d(TAG, "getSurroundingText", e)
                null
            }
        } else null
        val piece = if (InsertPolicy.commitSeparator(before, separate)) " $fitted" else fitted
        ic.commitText(piece, 1, null)
        if (pressEnter) {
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
        return null
    }

    /** An Enter key event shaped like the soft keyboard's. */
    private fun enterKey(action: Int): KeyEvent {
        val t = SystemClock.uptimeMillis()
        return KeyEvent(
            t, t, action, KeyEvent.KEYCODE_ENTER, 0, 0, KeyCharacterMap.VIRTUAL_KEYBOARD, 0,
            KeyEvent.FLAG_SOFT_KEYBOARD or KeyEvent.FLAG_KEEP_TOUCH_MODE, InputDevice.SOURCE_KEYBOARD,
        )
    }

    /** Step 2. Returns null on success, else why it could not be used. */
    private fun trySetText(node: AccessibilityNodeInfo?, text: String, separate: Boolean, pressEnter: Boolean): String? {
        if (node == null) return "no focused node"
        if (!node.isEditable) return "focused node not editable"
        if (node.actionList.none { it.id == AccessibilityNodeInfo.ACTION_SET_TEXT }) return "node offers no SET_TEXT"
        val existing = if (node.isShowingHintText) "" else node.text?.toString() ?: ""
        val r = TextSplice.splice(existing, node.textSelectionStart, node.textSelectionEnd, text, separate)
        val args = Bundle().apply {
            putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, r.text)
        }
        if (!node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) return "SET_TEXT refused"
        val sel = Bundle().apply {
            putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_START_INT, r.caret)
            putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_END_INT, r.caret)
        }
        node.performAction(AccessibilityNodeInfo.ACTION_SET_SELECTION, sel)
        if (pressEnter) pressEnterOnNode(node)
        return null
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
        val args = Bundle().apply { putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, r.text) }
        if (node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) {
            val sel = Bundle().apply {
                putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_START_INT, r.caret)
                putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_END_INT, r.caret)
            }
            node.performAction(AccessibilityNodeInfo.ACTION_SET_SELECTION, sel)
        }
    }
}
