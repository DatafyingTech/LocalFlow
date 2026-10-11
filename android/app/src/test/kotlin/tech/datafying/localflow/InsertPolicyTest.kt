package tech.datafying.localflow

import android.view.inputmethod.EditorInfo
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import tech.datafying.localflow.InsertPolicy.EnterVia
import tech.datafying.localflow.InsertPolicy.Method

class InsertPolicyTest {

    private val text = EditorInfo.TYPE_CLASS_TEXT

    @Test
    fun android13AndNewerTryTheInputConnectionFirst() {
        assertEquals(listOf(Method.COMMIT, Method.SETTEXT, Method.PASTE, Method.CLIPBOARD), InsertPolicy.order(33))
        assertEquals(listOf(Method.COMMIT, Method.SETTEXT, Method.PASTE, Method.CLIPBOARD), InsertPolicy.order(35))
    }

    @Test
    fun olderAndroidKeepsTheOldOrder() {
        assertEquals(listOf(Method.SETTEXT, Method.PASTE, Method.CLIPBOARD), InsertPolicy.order(32))
        assertEquals(listOf(Method.SETTEXT, Method.PASTE, Method.CLIPBOARD), InsertPolicy.order(26))
    }

    @Test
    fun clipboardIsAlwaysTheLastResort() {
        for (sdk in 26..36) assertEquals(Method.CLIPBOARD, InsertPolicy.order(sdk).last())
    }

    @Test
    fun wireNamesMatchTheApiDoc() {
        assertEquals(listOf("commit", "settext", "paste", "clipboard"), Method.values().map { it.wire })
        assertEquals("none", InsertPolicy.WIRE_NONE)
    }

    @Test
    fun commitNeedsAConnectionAStartedInputAndATextEditor() {
        assertNull(InsertPolicy.commitBlocker(true, true, text))
        assertNull(InsertPolicy.commitBlocker(true, true, text or EditorInfo.TYPE_TEXT_FLAG_MULTI_LINE))
        assertNull(InsertPolicy.commitBlocker(true, true, EditorInfo.TYPE_CLASS_NUMBER))
        assertNotNull(InsertPolicy.commitBlocker(false, true, text))
        assertNotNull(InsertPolicy.commitBlocker(true, false, text))
        assertNotNull(InsertPolicy.commitBlocker(true, true, null))
        assertNotNull(InsertPolicy.commitBlocker(true, true, EditorInfo.TYPE_NULL))
    }

    @Test
    fun commitSeparatorUsesTheTextBeforeTheCursorWhenKnown() {
        assertTrue(InsertPolicy.commitSeparator("Hello", separate = true))
        assertFalse(InsertPolicy.commitSeparator("Hello ", separate = true))
        assertFalse(InsertPolicy.commitSeparator("Hello\n", separate = true))
        assertFalse(InsertPolicy.commitSeparator("", separate = true))
        assertFalse(InsertPolicy.commitSeparator("Hello", separate = false))
    }

    @Test
    fun commitSeparatorFallsBackToTheRememberedFlag() {
        assertTrue(InsertPolicy.commitSeparator(null, separate = true))
        assertFalse(InsertPolicy.commitSeparator(null, separate = false))
    }

    @Test
    fun enterUsesTheEditorsAdvertisedAction() {
        val p = InsertPolicy.enterPlan(text, EditorInfo.IME_ACTION_SEND)
        assertEquals(EnterVia.EDITOR_ACTION, p.via)
        assertEquals(EditorInfo.IME_ACTION_SEND, p.action)
        assertEquals(EditorInfo.IME_ACTION_SEARCH, InsertPolicy.enterPlan(text, EditorInfo.IME_ACTION_SEARCH).action)
    }

    @Test
    fun enterIsAKeyWhenTheEditorSaysNoEnterAction() {
        val opts = EditorInfo.IME_ACTION_SEND or EditorInfo.IME_FLAG_NO_ENTER_ACTION
        assertEquals(EnterVia.ENTER_KEY, InsertPolicy.enterPlan(text or EditorInfo.TYPE_TEXT_FLAG_MULTI_LINE, opts).via)
    }

    @Test
    fun enterIsAKeyWhenNoActionIsAdvertised() {
        assertEquals(EnterVia.ENTER_KEY, InsertPolicy.enterPlan(text, EditorInfo.IME_ACTION_UNSPECIFIED).via)
        assertEquals(EnterVia.ENTER_KEY, InsertPolicy.enterPlan(text, EditorInfo.IME_ACTION_NONE).via)
    }

    @Test
    fun multiLineWithAnExplicitSendActionSends() {
        // A chat box that keeps its Send action despite being multi-line: the keyboard shows Send.
        val p = InsertPolicy.enterPlan(text or EditorInfo.TYPE_TEXT_FLAG_MULTI_LINE, EditorInfo.IME_ACTION_SEND)
        assertEquals(EnterVia.EDITOR_ACTION, p.via)
    }
}
