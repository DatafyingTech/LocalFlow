package tech.datafying.localflow

import android.app.Application
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import okhttp3.mockwebserver.SocketPolicy
import okio.Buffer
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.shadows.ShadowStatFs
import java.io.File
import java.security.MessageDigest
import kotlin.random.Random

@RunWith(RobolectricTestRunner::class)
class ModelDownloadTest {
    private val app: Application get() = RuntimeEnvironment.getApplication()
    private val download by lazy { ModelDownload(app) }
    private val server = MockWebServer()
    private val dir by lazy { File(app.noBackupFilesDir, "try").apply { mkdirs() } }

    private val contents = mapOf("a.bin" to Random(1).nextBytes(300_000), "b.txt" to Random(2).nextBytes(500))
    private val files = contents.map { (name, b) ->
        SpeechModel.Part(name, b.size.toLong(), MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) })
    }
    private val asked = java.util.concurrent.CopyOnWriteArrayList<String>()
    /** What happens to the nth request; null = the right answer. */
    private var trouble: (Int) -> MockResponse? = { null }
    private val told = java.util.concurrent.CopyOnWriteArrayList<ModelDownload.State>()

    @Before
    fun setUp() {
        ModelDownload.waitMs = 1
        ShadowStatFs.registerStats(dir.path, 1_000_000, 1_000_000, 1_000_000)
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                val range = request.getHeader("Range")
                asked += request.path!!.removePrefix("/m-") + (range?.let { " $it" } ?: "")
                trouble(asked.size)?.let { return it }
                val all = contents.getValue(request.path!!.removePrefix("/m-"))
                val from = range?.substringAfter('=')?.substringBefore('-')?.toInt() ?: 0
                return MockResponse().setResponseCode(if (range == null) 200 else 206).setBody(Buffer().write(all, from, all.size - from))
            }
        }
        server.start(java.net.InetAddress.getByName("127.0.0.1"), 0)
    }

    @After
    fun tearDown() {
        server.shutdown()
        ModelDownload.waitMs = 2000
    }

    private fun fetch(allowed: () -> Boolean = { true }, stopped: () -> Boolean = { false }) =
        download.fetch(dir, files, "http://127.0.0.1:${server.port}/m-", allowed, stopped) { told += it }

    private fun allThere() = contents.forEach { (name, b) -> assertArrayEquals(b, File(dir, name).readBytes()) }

    @Test
    fun `fetches every file once`() {
        assertEquals(ModelDownload.State.Ready, fetch())
        allThere()
        assertEquals(listOf("a.bin", "b.txt"), asked)
        assertEquals("nothing is left over", 2, dir.list()!!.size)
        assertEquals("and not again", ModelDownload.State.Ready, fetch())
        assertEquals(2, asked.size)
    }

    @Test
    fun `goes on where the connection broke`() {
        trouble = { n -> if (n == 1) MockResponse().setBody(Buffer().write(contents.getValue("a.bin"))).setSocketPolicy(SocketPolicy.DISCONNECT_DURING_RESPONSE_BODY) else null }
        assertEquals(ModelDownload.State.Ready, fetch())
        allThere()
        assertTrue(asked.toString(), asked[1].startsWith("a.bin bytes=") && asked[1] != "a.bin bytes=0-")
    }

    @Test
    fun `a server that begins again from the start is no problem`() {
        File(dir, "a.bin.part").writeBytes(ByteArray(1000))
        trouble = { n -> if (n == 1) MockResponse().setBody(Buffer().write(contents.getValue("a.bin"))) else null }
        assertEquals(ModelDownload.State.Ready, fetch())
        allThere()
    }

    @Test
    fun `a damaged file never gets its name and is fetched again next time`() {
        File(dir, "a.bin.part").writeBytes(ByteArray(1000))           // the rest will not fit to it
        assertTrue(fetch() is ModelDownload.State.Failed)
        assertFalse(File(dir, "a.bin").exists() || File(dir, "a.bin.part").exists())
        assertEquals(ModelDownload.State.Ready, fetch())
        allThere()
    }

    @Test
    fun `waits for Wi-Fi and says so`() {
        var checks = 0
        assertEquals(ModelDownload.State.Ready, fetch(allowed = { ++checks > 3 }))
        assertTrue((told.first() as ModelDownload.State.Loading).waiting)
        allThere()
    }

    @Test
    fun `a file that is not there is told at once, a server in trouble is asked again`() {
        trouble = { MockResponse().setResponseCode(404) }
        assertTrue((fetch() as ModelDownload.State.Failed).message.contains("404"))
        assertEquals(1, asked.size)
        trouble = { n -> if (n < 5) MockResponse().setResponseCode(503) else null }
        assertEquals(ModelDownload.State.Ready, fetch())
    }

    @Test
    fun `stops when it is told to and keeps what it has`() {
        File(dir, "a.bin.part").writeBytes(contents.getValue("a.bin").copyOf(1000))
        assertEquals(ModelDownload.State.Missing, fetch(stopped = { true }))
        assertEquals(1000, File(dir, "a.bin.part").length())
        assertEquals(0, asked.size)
    }

    @Test
    fun `starting needs room, and cancelling ends it`() {
        val model = SpeechModel.FAST
        val at = model.dir(app).apply { mkdirs() }
        ShadowStatFs.registerStats(at.path, 262_144, 262_144, 262_144)
        val why = download.start(model, false)
        assertNotNull(why)
        assertTrue(why!!, why.contains("1.2 GB needed"))
        assertEquals(ModelDownload.State.Missing, download.state(model))
        ShadowStatFs.registerStats(at.path, 1_000_000, 1_000_000, 1_000_000)
        assertNull(download.start(model, false))
        assertEquals(ModelService::class.java.name, shadowOf(app).nextStartedService.component!!.className)
        assertTrue(download.state(model) is ModelDownload.State.Loading)
        assertEquals("the other one is not affected", ModelDownload.State.Missing, download.state(SpeechModel.ACCURATE))
        download.cancel(model)
        assertEquals(ModelDownload.State.Missing, download.state(model))
    }

    @Test
    fun `what went wrong is remembered for that model only`() {
        Settings(app).setDownloadProblem(SpeechModel.FAST, "damaged")
        assertEquals(ModelDownload.State.Failed("damaged"), download.state(SpeechModel.FAST))
        assertEquals(ModelDownload.State.Missing, download.state(SpeechModel.ACCURATE))
    }

    @Test
    fun `words begin where a piece begins with a space`() {
        assertArrayEquals(
            floatArrayOf(0.1f, 0.5f), PhoneEngine.starts(arrayOf(" Hel", "lo", " there", "."), floatArrayOf(0.1f, 0.2f, 0.5f, 0.7f)), 0f,
        )
        assertNull("the model does not say", PhoneEngine.starts(arrayOf(" Hello"), floatArrayOf()))
    }
}
