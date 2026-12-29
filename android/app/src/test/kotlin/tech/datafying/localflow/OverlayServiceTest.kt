package tech.datafying.localflow

import android.app.Application
import android.os.Looper
import android.os.SystemClock
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.android.controller.ServiceController
import org.robolectric.annotation.Config
import org.robolectric.shadow.api.Shadow
import org.robolectric.shadows.ShadowAudioRecord
import org.robolectric.shadows.ShadowSettings
import org.robolectric.shadows.ShadowToast
import org.robolectric.shadows.ShadowWindowManagerImpl
import tech.datafying.localflow.DotView.State
import java.util.concurrent.TimeUnit

/** The gestures on the dot, from the finger to the request that the PC receives. */
@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = "w384dp-h823dp-port-600dpi")
class OverlayServiceTest {
    private val app: Application get() = RuntimeEnvironment.getApplication()
    private val pc = MockWebServer()
    private lateinit var service: ServiceController<OverlayService>
    private val density get() = app.resources.displayMetrics.density

    private val answer = """{"text":"Hello.","raw":"hello","press_enter":false,"empty":false}"""
    private var dictate = MockResponse().setBody(answer)

    /** The text field of the app in front. */
    private class Box : Delivery.Field {
        @Volatile var text = ""
        @Volatile var works = true
        override fun look() = Delivery.Look(null, Delivery.Whole(text, text.length, text.length), 0)
        override fun commitBlocker(): String? = null
        override fun commit(text: String) { if (works) this.text += text }
        override fun setText(text: String, caret: Int) = "refused"
        override fun paste(text: String) = "refused"
        override fun copy(text: String) { copied = text }
        override fun enter(likeKeyboard: Boolean) {}
        @Volatile var copied: String? = null
    }
    private val box = Box()

    /** The speech model on the phone. */
    private class Phone : PhoneSpeech {
        var there = true
        @Volatile var fails: ApiClient.ApiException? = null
        val begun = java.util.concurrent.CopyOnWriteArrayList<WavBuffer>()
        val dropped = java.util.concurrent.CopyOnWriteArrayList<WavBuffer>()
        val written = java.util.concurrent.CopyOnWriteArrayList<WavBuffer>()
        @Volatile var warmed = 0
        @Volatile var closed = false
        @Volatile var takesMs = 0L
        override fun available() = there
        override fun warm() { warmed++ }
        override fun begin(audio: WavBuffer) { begun += audio }
        override fun drop(audio: WavBuffer) { dropped += audio }
        override fun close() { closed = true }
        override fun dictate(audio: WavBuffer, app: String?, lineBreaks: Boolean): ApiClient.Dictation {
            written += audio
            Thread.sleep(takesMs)
            fails?.let { throw it }
            return ApiClient.Dictation("From the phone.", "from the phone", "none", false, false, false, audio.seconds.toDouble(), 1.0)
        }
    }
    private val phone = Phone()

    @Before
    fun setUp() {
        ShadowSettings.setCanDrawOverlays(true)
        shadowOf(app).grantPermissions(android.Manifest.permission.RECORD_AUDIO)
        ShadowAudioRecord.setSourceProvider {
            object : ShadowAudioRecord.AudioRecordSource {
                override fun readInShortArray(audioData: ShortArray, offset: Int, size: Int, isBlocking: Boolean): Int {
                    if (!isBlocking) return 0
                    Thread.sleep(4)                            // a microphone gives 20 ms at a time, here a little faster
                    audioData.fill(900, offset, offset + size)
                    return size
                }
            }
        }
        pc.dispatcher = object : okhttp3.mockwebserver.Dispatcher() {
            override fun dispatch(request: okhttp3.mockwebserver.RecordedRequest) =
                if (request.path!!.startsWith("/v1/dictate")) dictate else MockResponse().setBody("""{"warming":true}""")
        }
        pc.start(java.net.InetAddress.getByName("127.0.0.1"), 0)
        Settings(app).serverUrl = "http://127.0.0.1:${pc.port}"
        Settings(app).token = "example-token"
        InsertionService.instance = Robolectric.buildService(InsertionService::class.java).get()
        InsertionService.fieldForTests = box
        InsertionService.canType = true
        PhoneEngine.forTests = phone
    }

    @After
    fun tearDown() {
        service.destroy()
        assertTrue("the speech model was not closed", phone.closed)
        PhoneEngine.forTests = null
        InsertionService.instance = null
        InsertionService.fieldForTests = null
        InsertionService.canType = false
        pc.shutdown()
        assertTrue("windows left behind", windows().isEmpty())
    }

    private fun windows(): List<View> {
        val wm = app.getSystemService(WindowManager::class.java)
        return Shadow.extract<ShadowWindowManagerImpl>(wm).views.filterIsInstance<DotView>()
    }

    private fun start() {
        service = Robolectric.buildService(OverlayService::class.java).create()
        pass(50)
    }

    private val dot get() = windows().first() as DotView
    private fun params(v: View) = v.layoutParams as WindowManager.LayoutParams

    /** Time goes by for the service and for its threads. */
    private fun pass(ms: Long) {
        repeat((ms / 10).toInt().coerceAtLeast(1)) {
            shadowOf(Looper.getMainLooper()).idleFor(10, TimeUnit.MILLISECONDS)
            Thread.sleep(2)
        }
    }

    private fun until(what: String, ok: () -> Boolean) {
        repeat(500) {
            if (ok()) return
            pass(10)
        }
        throw AssertionError("never happened: $what")
    }

    private fun touch(action: Int, dx: Float = 0f) {
        val size = 48 * density
        val x = params(dot).x + size / 2 + dx * density
        val now = SystemClock.uptimeMillis()
        val e = MotionEvent.obtain(now, now, action, x, params(dot).y + size / 2, 0)
        dot.dispatchTouchEvent(e)
        e.recycle()
    }

    private fun dictations(): List<String> = generateSequence { pc.takeRequest(50, TimeUnit.MILLISECONDS) }
        .map { it.path!! }.filter { it.startsWith("/v1/dictate") }.toList()

    private fun holdAndRelease(slide: Float) {
        start()
        touch(MotionEvent.ACTION_DOWN)
        pass(600)
        assertEquals(State.LISTENING, dot.motion.state)
        pass(1200)
        touch(MotionEvent.ACTION_MOVE, slide)
        touch(MotionEvent.ACTION_UP, slide)
    }

    @Test
    fun `hold and release on the right edge sends`() {
        holdAndRelease(0f)
        until("done") { dot.motion.state == State.DONE }
        assertEquals(1, dictations().size)
        until("ready again") { dot.motion.state == State.IDLE }
    }

    @Test
    fun `hold and release on the left edge sends`() {
        Settings(app).dotX = 0
        Settings(app).dotY = 500
        holdAndRelease(3f)
        assertEquals(0, params(dot).x)
        until("done") { dot.motion.state == State.DONE }
        assertEquals(1, dictations().size)
    }

    @Test
    fun `sliding onto the X throws the recording away`() {
        holdAndRelease(-150f)
        pass(300)
        assertEquals(State.IDLE, dot.motion.state)
        assertEquals(0, dictations().size)
    }

    @Test
    fun `tap starts hands-free and a second tap sends`() {
        start()
        touch(MotionEvent.ACTION_DOWN)
        touch(MotionEvent.ACTION_UP)
        assertEquals(State.HANDSFREE, dot.motion.state)
        pass(1500)
        assertEquals("the pill lies over the dot", 2, windows().size)
        touch(MotionEvent.ACTION_DOWN)
        touch(MotionEvent.ACTION_UP)
        until("done") { dot.motion.state == State.DONE }
        assertTrue(dictations().single().contains("mode=handsfree"))
        until("the pill has gone") { windows().size == 1 }
    }

    private fun handsFree(left: Boolean) {
        if (left) {
            Settings(app).dotX = 0
            Settings(app).dotY = 500
        }
        start()
        tap()
        assertEquals(State.HANDSFREE, dot.motion.state)
    }

    private fun tap(dx: Float = 0f) {
        touch(MotionEvent.ACTION_DOWN, dx)
        touch(MotionEvent.ACTION_UP, dx)
    }

    @Test
    fun `hands-free on the left edge has the X on the left`() {
        handsFree(left = true)
        pass(1500)
        tap()
        pass(300)
        assertEquals(State.IDLE, dot.motion.state)
        assertEquals(0, dictations().size)
    }

    @Test
    fun `hands-free on the left edge has the tick on the right`() {
        handsFree(left = true)
        pass(1500)
        tap(150f)
        until("done") { dot.motion.state == State.DONE }
        assertEquals(1, dictations().size)
    }

    @Test
    fun `hands-free on the right edge has the X on the left`() {
        handsFree(left = false)
        pass(1500)
        tap(-150f)
        pass(300)
        assertEquals(State.IDLE, dot.motion.state)
        assertEquals(0, dictations().size)
    }

    @Test
    fun `a double tap only starts hands-free, on either edge`() {
        handsFree(left = true)
        for (i in 0 until 2) {
            pass(200)
            tap()
            assertEquals(State.HANDSFREE, dot.motion.state)
        }
        pass(1000)
        tap(150f)
        until("done") { dot.motion.state == State.DONE }
        assertEquals(1, dictations().size)
    }

    @Test
    fun `a double tap on the right edge does not end the recording either`() {
        handsFree(left = false)
        pass(250)
        tap()
        assertEquals(State.HANDSFREE, dot.motion.state)
    }

    @Test
    fun `what did not get through is kept, and a tap sends it again`() {
        dictate = MockResponse().setResponseCode(503).setBody("""{"error":"busy: another dictation"}""")
        holdAndRelease(0f)
        until("error") { dot.motion.state == State.ERROR }
        assertEquals("PC busy, tap to retry", ShadowToast.getTextOfLatestToast())
        pass(5000)
        assertEquals("the mark stays", State.ERROR, dot.motion.state)
        dictate = MockResponse().setBody(answer)
        touch(MotionEvent.ACTION_DOWN)
        touch(MotionEvent.ACTION_UP)
        until("done") { dot.motion.state == State.DONE }
        assertEquals(2, dictations().size)
    }

    @Test
    fun `the tick means that the text is in the field`() {
        holdAndRelease(0f)
        until("done") { dot.motion.state == State.DONE }
        assertEquals("Hello.", box.text)
        assertNull(box.copied)
    }

    @Test
    fun `a text that did not arrive never gets the tick`() {
        box.works = false
        holdAndRelease(0f)
        until("not at work any more") {
            assertTrue("no tick", dot.motion.state != State.DONE)
            dot.motion.state == State.ERROR
        }
        assertEquals("", box.text)
        assertEquals("Hello.", box.copied)
        assertEquals(app.getString(R.string.copied_not_typed), ShadowToast.getTextOfLatestToast())
        until("ready again") { dot.motion.state == State.IDLE }
    }

    @Test
    fun `without the accessibility service it is copied and there is no tick`() {
        InsertionService.instance = null
        holdAndRelease(0f)
        until("error") { dot.motion.state == State.ERROR }
        val clip = app.getSystemService(android.content.ClipboardManager::class.java).primaryClip!!
        assertEquals("Hello.", clip.getItemAt(0).text)
    }

    @Test
    fun `a dot that is dragged settles on the nearest edge and stays there`() {
        start()
        val right = params(dot).x
        assertTrue(right > 0)
        touch(MotionEvent.ACTION_DOWN)
        val y = params(dot).y
        val e = MotionEvent.obtain(0, 0, MotionEvent.ACTION_MOVE, 100f, y - 300f, 0)
        dot.dispatchTouchEvent(e)
        dot.dispatchTouchEvent(MotionEvent.obtain(e).apply { action = MotionEvent.ACTION_UP })
        assertEquals("no pill for a drag", 1, windows().size)
        pass(400)
        assertEquals(0, params(dot).x)
        assertEquals(0, Settings(app).dotX)
        assertEquals(false, Settings(app).dotOnRight)
        assertEquals(State.IDLE, dot.motion.state)
    }

    @Test
    fun `the dot stays on the screen until the pill can take over`() {
        start()
        touch(MotionEvent.ACTION_DOWN)
        assertEquals("the pill waits, blank", listOf(false, true), windows().map { (it as DotView).blank })
        touch(MotionEvent.ACTION_UP)
        val (dotView, pill) = windows().map { it as DotView }
        assertEquals(false, pill.blank)
        assertEquals(false, dotView.blank)
        until("the pill has taken over") { dotView.blank }
        assertTrue(dotView.motion.apply { at(SystemClock.uptimeMillis()) }.hand == 1f)
        pass(700)
        tap(-150f)                                           // the X
        while (windows().size == 2) {
            pass(10)
            assertEquals("always one of them", true, !dotView.blank || !pill.blank)
        }
        assertEquals(false, dotView.blank)
    }

    @Test
    fun `without a PC nothing is recorded and the mark tells again on a tap`() {
        Settings(app).where = Settings.Where.PC
        Settings(app).token = ""
        start()
        touch(MotionEvent.ACTION_DOWN)
        pass(600)
        touch(MotionEvent.ACTION_UP)
        assertEquals(State.ERROR, dot.motion.state)
        assertNotNull(shadowOf(app).nextStartedActivity)
        assertNull("setup opens once", shadowOf(app).nextStartedActivity)
        val said = ShadowToast.shownToastCount()
        touch(MotionEvent.ACTION_DOWN)
        touch(MotionEvent.ACTION_UP)
        assertEquals(said + 1, ShadowToast.shownToastCount())
        assertEquals(State.IDLE, dot.motion.state)
    }

    // ------------------------------------------------------------------ the phone's own speech model
    private fun dictateOnce() {
        touch(MotionEvent.ACTION_DOWN)
        pass(600)
        pass(1200)
        touch(MotionEvent.ACTION_UP)
    }

    @Test
    fun `on the phone alone the PC is never asked`() {
        Settings(app).where = Settings.Where.PHONE
        start()
        dictateOnce()
        until("done") { dot.motion.state == State.DONE }
        assertEquals("From the phone.", box.text)
        assertEquals("listened to while it grew", phone.written, phone.begun)
        assertEquals("not even to wake it", null, pc.takeRequest(100, TimeUnit.MILLISECONDS))
    }

    @Test
    fun `it works without any PC set up`() {
        Settings(app).serverUrl = ""
        Settings(app).token = ""
        start()
        dictateOnce()
        until("done") { dot.motion.state == State.DONE }
        assertEquals("From the phone.", box.text)
    }

    @Test
    fun `whoever had connected a PC goes on using it`() {
        start()
        dictateOnce()
        until("done") { dot.motion.state == State.DONE }
        assertEquals("Hello.", box.text)
        assertTrue(phone.begun.isEmpty() && phone.warmed == 0)
    }

    @Test
    fun `the PC while it answers`() {
        Settings(app).where = Settings.Where.EITHER
        start()
        dictateOnce()
        until("done") { dot.motion.state == State.DONE }
        assertEquals("Hello.", box.text)
        assertTrue(phone.written.isEmpty())
        until("what the phone heard is forgotten") { phone.dropped.size == 1 }
    }

    @Test
    fun `the phone when the PC fails`() {
        Settings(app).where = Settings.Where.EITHER
        dictate = MockResponse().setResponseCode(503).setBody("""{"error":"busy"}""")
        start()
        dictateOnce()
        until("done") { dot.motion.state == State.DONE }
        assertEquals("From the phone.", box.text)
        assertEquals("nothing is sent twice", 1, phone.written.size)
    }

    @Test
    fun `the phone does not wait long for a PC that has gone to sleep`() {
        Settings(app).where = Settings.Where.EITHER
        dictate = MockResponse().setSocketPolicy(okhttp3.mockwebserver.SocketPolicy.NO_RESPONSE)
        start()
        dictateOnce()
        val since = System.nanoTime()
        while (dot.motion.state != State.DONE && System.nanoTime() - since < 15_000_000_000) pass(20)
        assertEquals("From the phone.", box.text)
    }

    @Test
    fun `switching the dot off while it is writing loses nothing`() {
        Settings(app).where = Settings.Where.PHONE
        phone.takesMs = 400
        start()
        dictateOnce()
        until("it is writing") { phone.written.size == 1 }
        service.destroy()
        val clips = app.getSystemService(android.content.ClipboardManager::class.java)
        until("the text is copied") { clips.primaryClip?.getItemAt(0)?.text == "From the phone." }
        assertEquals("and not typed", "", box.text)
        service = Robolectric.buildService(OverlayService::class.java).create()     // for tearDown
    }

    @Test
    fun `emptying the PC's address does not change who writes`() {
        start()
        Settings(app).token = ""
        assertEquals(Settings.Where.PC, Settings(app).where)
    }

    @Test
    fun `without a model setup opens and nothing is recorded`() {
        Settings(app).where = Settings.Where.PHONE
        phone.there = false
        start()
        dictateOnce()
        assertEquals(State.ERROR, dot.motion.state)
        assertTrue(shadowOf(app).nextStartedActivity.getBooleanExtra(MainActivity.EXTRA_SHOW_WHERE, false))
        assertTrue(phone.begun.isEmpty())
    }

    @Test
    fun `a model that fails keeps the recording for a tap`() {
        Settings(app).where = Settings.Where.PHONE
        phone.fails = ApiClient.ApiException(ApiClient.Kind.PHONE, "did not work")
        start()
        dictateOnce()
        until("the red mark") { dot.motion.state == State.ERROR }
        phone.fails = null
        touch(MotionEvent.ACTION_DOWN)
        touch(MotionEvent.ACTION_UP)
        until("done") { dot.motion.state == State.DONE }
        assertEquals("From the phone.", box.text)
        assertEquals(phone.written[0], phone.written[1])
    }

    @Test
    fun `a recording thrown away is not listened to any longer`() {
        Settings(app).where = Settings.Where.PHONE
        holdAndRelease(-150f)
        pass(100)
        assertEquals(phone.begun, phone.dropped)
        assertTrue(phone.written.isEmpty() && phone.begun.size == 1)
    }
}
