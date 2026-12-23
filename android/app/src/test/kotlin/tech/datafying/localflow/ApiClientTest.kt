package tech.datafying.localflow

import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.SocketPolicy
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import java.net.InetAddress

/** What goes over the wire, as docs/API.md has it. */
@RunWith(RobolectricTestRunner::class)
class ApiClientTest {
    private val pc = MockWebServer()
    private val settings by lazy { Settings(RuntimeEnvironment.getApplication()) }
    private val api by lazy { ApiClient(settings) }
    private val wav = Wav.build(ByteArray(64_000) { it.toByte() })
    private val good = MockResponse().setBody(
        """{"text":"Hello.","raw":"hello","level":"medium","llm_used":true,"press_enter":true,"empty":false,"audio_s":2.0,"timings":{"total_ms":208}}""",
    )

    @Before
    fun start() {
        pc.start(InetAddress.getByName("127.0.0.1"), 0)
        settings.serverUrl = "http://127.0.0.1:${pc.port}"
        settings.token = "example-token"
    }

    @After
    fun stop() = pc.shutdown()

    @Test
    fun `a dictation is one POST with the whole file and its length`() {
        pc.enqueue(good)
        val roomy = wav + ByteArray(500)
        val r = api.dictate(roomy, ApiClient.MODE_PTT, "com.example.notes", "commit", wav.size)
        assertEquals("Hello.", r.text)
        assertTrue(r.pressEnter)
        val sent = pc.takeRequest()
        assertEquals("POST /v1/dictate?mode=ptt&app=com.example.notes&last_insert=commit HTTP/1.1", sent.requestLine)
        assertEquals("audio/wav", sent.getHeader("Content-Type"))
        assertEquals(wav.size.toString(), sent.getHeader("Content-Length"))
        assertEquals("Bearer example-token", sent.getHeader("Authorization"))
        assertArrayEquals(wav, sent.body.readByteArray())
    }

    @Test
    fun `says whether the field takes line breaks, if it is known`() {
        fun sent(multiline: Boolean?): String? {
            pc.enqueue(good)
            api.dictate(wav, ApiClient.MODE_PTT, null, multiline = multiline)
            return pc.takeRequest().requestUrl!!.queryParameter("multiline")
        }
        assertEquals("1", sent(true))
        assertEquals("0", sent(false))
        assertEquals(null, sent(null))
    }

    @Test
    fun `the audio uses the connection that warm has opened`() {
        pc.enqueue(MockResponse().setBody("""{"warming":true,"llm_loaded":false,"ready":true}"""))
        pc.enqueue(good)
        assertEquals(ApiClient.PcState.READY, api.warm())
        api.dictate(wav, ApiClient.MODE_HANDSFREE, null)
        assertEquals(0, pc.takeRequest().sequenceNumber)
        assertEquals(1, pc.takeRequest().sequenceNumber)
    }

    @Test
    fun `a kept connection that has died does not lose the dictation`() {
        pc.enqueue(MockResponse().setBody("{}"))
        pc.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST))
        pc.enqueue(good)
        api.warm()
        assertEquals("Hello.", api.dictate(wav, ApiClient.MODE_PTT, null).text)
    }

    @Test
    fun `an older PC without warm is no problem`() {
        pc.enqueue(MockResponse().setResponseCode(404).setBody("""{"error":"not found"}"""))
        assertEquals(null, api.warm())
    }

    @Test
    fun `a busy PC says so and the audio is kept`() {
        pc.enqueue(MockResponse().setResponseCode(503).setBody("""{"error":"busy: the PC is still working on another dictation"}"""))
        try {
            api.dictate(wav, ApiClient.MODE_PTT, null)
            fail()
        } catch (e: ApiClient.ApiException) {
            assertEquals("PC busy, tap to retry", e.message)
            assertTrue(e.retryable)
        }
    }
}
