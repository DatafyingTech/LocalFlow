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

    private fun multiline(inputType: Int?, imeOptions: Int, node: Boolean? = false) =
        InsertPolicy.multiline(inputType, imeOptions) { node }

    private val multi = EditorInfo.TYPE_TEXT_FLAG_MULTI_LINE
    private val sentences = EditorInfo.TYPE_TEXT_FLAG_CAP_SENTENCES
    private val noEnter = EditorInfo.IME_FLAG_NO_ENTER_ACTION

    @Test
    fun aNoteWithoutTheFlagTakesLineBreaks() {
        assertEquals(true, multiline(0x4001, 0x10000001))        // as Samsung Notes reports its page
        assertEquals(true, multiline(text or sentences, noEnter))
        assertEquals(true, multiline(text or sentences, noEnter or EditorInfo.IME_ACTION_DONE))
        assertEquals(true, multiline(text or sentences, EditorInfo.IME_ACTION_DONE, node = true))
    }

    @Test
    fun aChatBoxWithASendKeyTakesLineBreaksWhenItSaysSo() {
        assertEquals(true, multiline(text or sentences or multi, EditorInfo.IME_ACTION_SEND))
        assertEquals(true, multiline(text or sentences or multi, EditorInfo.IME_ACTION_SEND or noEnter))
        assertEquals(true, multiline(text or sentences, EditorInfo.IME_ACTION_SEND, node = true))
        assertEquals(false, multiline(text or sentences, EditorInfo.IME_ACTION_SEND))
    }

    @Test
    fun aFieldWhoseEnterKeyDoesSomethingHasOneLine() {
        for (action in listOf(
            EditorInfo.IME_ACTION_GO, EditorInfo.IME_ACTION_SEARCH, EditorInfo.IME_ACTION_SEND,
            EditorInfo.IME_ACTION_NEXT, EditorInfo.IME_ACTION_DONE, EditorInfo.IME_ACTION_PREVIOUS,
        )) {
            assertEquals(false, multiline(text, action or EditorInfo.IME_FLAG_NO_EXTRACT_UI))
            assertEquals(false, multiline(text, action, node = null))
        }
    }

    @Test
    fun someKindsOfFieldAlwaysHaveOneLine() {
        for (kind in listOf(
            text or EditorInfo.TYPE_TEXT_VARIATION_URI, text or EditorInfo.TYPE_TEXT_VARIATION_EMAIL_ADDRESS,
            text or EditorInfo.TYPE_TEXT_VARIATION_PASSWORD, text or EditorInfo.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD,
            text or EditorInfo.TYPE_TEXT_VARIATION_WEB_PASSWORD, text or EditorInfo.TYPE_TEXT_VARIATION_WEB_EMAIL_ADDRESS,
            EditorInfo.TYPE_CLASS_NUMBER, EditorInfo.TYPE_CLASS_PHONE, EditorInfo.TYPE_CLASS_DATETIME,
        )) {
            assertEquals(false, multiline(kind, EditorInfo.IME_ACTION_UNSPECIFIED))
            assertEquals(false, multiline(kind, EditorInfo.IME_ACTION_NONE))
        }
    }

    @Test
    fun withoutEvidenceNothingIsClaimed() {
        assertNull(multiline(text or sentences, EditorInfo.IME_ACTION_UNSPECIFIED))
        assertNull(multiline(text or EditorInfo.TYPE_TEXT_FLAG_IME_MULTI_LINE, EditorInfo.IME_FLAG_NO_FULLSCREEN))
        assertNull(multiline(EditorInfo.TYPE_NULL, 0))
        assertNull(multiline(null, 0))
        assertNull(multiline(null, 0, node = null))
        assertEquals(true, multiline(null, 0, node = true))
    }

    @Test
    fun onlyAFieldKnownToHaveOneLineLosesTheBreaks() {
        val list = "To buy:\n- milk\n- eggs"
        assertEquals("To buy: - milk - eggs", InsertPolicy.fit(list, false))
        assertEquals(list, InsertPolicy.fit(list, true))
        assertEquals(list, InsertPolicy.fit(list, null))
    }

    @Test
    fun aLineBreakAloneIsNeverCommitted() {
        assertNotNull(InsertPolicy.breakBlocker("\n"))
        assertNotNull(InsertPolicy.breakBlocker(" \n\n"))
        assertNull(InsertPolicy.breakBlocker("Dear Sam,\n\nThank you."))
        assertNull(InsertPolicy.breakBlocker(" "))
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
