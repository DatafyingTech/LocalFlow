package tech.datafying.localflow

import android.app.Application
import android.content.ComponentName
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.os.Looper
import android.provider.Settings as SysSettings
import android.view.View
import android.widget.EditText
import android.widget.TextView
import android.widget.ScrollView
import androidx.core.graphics.Insets
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import java.util.concurrent.TimeUnit
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowSettings

/** The app's own screen, drawn off screen in both themes. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w384dp-h823dp-port-notnight-600dpi")
class ScreenPictureTest {
    private val app: Application get() = RuntimeEnvironment.getApplication()
    private val loopback = java.net.InetAddress.getByName("127.0.0.1")
    private val status = 40
    private val navigation = 24

    private fun setUpEverything() {
        ShadowSettings.setCanDrawOverlays(true)
        shadowOf(app).grantPermissions(android.Manifest.permission.RECORD_AUDIO, android.Manifest.permission.POST_NOTIFICATIONS)
        shadowOf(app.getSystemService(android.os.PowerManager::class.java)).setIgnoringBatteryOptimizations(app.packageName, true)
        SysSettings.Secure.putString(
            app.contentResolver, SysSettings.Secure.ENABLED_ACCESSIBILITY_SERVICES,
            ComponentName(app, InsertionService::class.java).flattenToString(),
        )
        Settings(app).recentInsertions = listOf(
            InsertLog.Entry(1_700_000_000_000, "com.discord", "commit", ""),
            InsertLog.Entry(1_699_999_000_000, "com.example.notes", "paste", "commit: no input connection; settext: SET_TEXT refused"),
            InsertLog.Entry(1_699_990_000_000, "com.example.game", "clipboard", "commit: focused view is not a text editor"),
        ).joinToString("\n") { InsertLog.encode(it) }
    }

    private fun open(name: String, scrollTo: Int = 0, whole: Boolean = false, look: (MainActivity) -> Unit = {}) {
        val controller = Robolectric.buildActivity(MainActivity::class.java).setup()
        val a = controller.get()
        val density = a.resources.displayMetrics.density
        val root = a.findViewById<View>(R.id.root)
        ViewCompat.dispatchApplyWindowInsets(
            root,
            WindowInsetsCompat.Builder().setInsets(
                WindowInsetsCompat.Type.systemBars(), Insets.of(0, (status * density).toInt(), 0, (navigation * density).toInt()),
            ).build(),
        )
        for (i in 0 until 40) {                                   // until the PC has answered
            shadowOf(Looper.getMainLooper()).idle()
            Thread.sleep(25)
        }
        look(a)
        shadowOf(Looper.getMainLooper()).idleFor(2, TimeUnit.SECONDS)      // the mark has settled
        val w = a.resources.displayMetrics.widthPixels
        var h = a.resources.displayMetrics.heightPixels
        val scroll = a.findViewById<ScrollView>(R.id.scroll)
        if (whole) {
            root.measure(View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(h, View.MeasureSpec.EXACTLY))
            h = scroll.getChildAt(0).measuredHeight + scroll.paddingTop + scroll.paddingBottom
        }
        Pictures.of(root, w, h)
        assertEquals("the page starts at its top", 0, scroll.scrollY)
        scroll.scrollTo(0, (scrollTo * density).toInt())
        val b = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        val c = Canvas(b)
        c.drawColor(a.getColor(R.color.page))
        root.draw(c)
        Pictures.save(name, b)
        assertEquals((status * density).toInt(), scroll.paddingTop)
        controller.pause().stop().destroy()
    }

    private fun withPc(run: () -> Unit) {
        MockWebServer().use { pc ->
            repeat(3) {
                pc.enqueue(MockResponse().setBody("""{"ok":true,"version":"0.5.1","engine":"parakeet","gpu":true,"llm":"gemma3:4b","llm_ok":true,"ready":true,"error":""}"""))
            }
            pc.start(loopback, 0)
            Settings(app).serverUrl = "http://127.0.0.1:${pc.port}"
            Settings(app).token = "example-token"
            run()
        }
    }

    private fun shownAsIfNamed(a: MainActivity) {
        // pictures show an example address, not the test server's
        a.findViewById<EditText>(R.id.serverUrl).setText("http://my-pc.example.ts.net")
    }

    @Test
    fun firstStart() = open("screen-first-light") {
        assertEquals("Download the speech model", it.findViewById<TextView>(R.id.statusTitle).text)
        assertEquals("nothing about a PC that nobody asked for", View.GONE, it.findViewById<View>(R.id.connectionCard).visibility)
        it.findViewById<View>(R.id.wherePc).performClick()
        assertEquals("Connect your PC", it.findViewById<TextView>(R.id.statusTitle).text)
        assertEquals(View.VISIBLE, it.findViewById<View>(R.id.connectionCard).visibility)
        it.findViewById<View>(R.id.wherePhone).performClick()
        it.findViewById<View>(R.id.where).jumpDrawablesToCurrentState()
    }

    @Test
    @Config(qualifiers = "+land")
    fun sideways() = open("screen-land")

    @Test
    fun largeText() {
        RuntimeEnvironment.setFontScale(1.5f)
        open("screen-large-text", whole = true)
    }

    @Test
    fun pcUnreachable() {
        setUpEverything()
        val nobody = java.net.ServerSocket(0, 1, loopback).use { it.localPort }
        Settings(app).serverUrl = "http://127.0.0.1:$nobody"
        Settings(app).token = "example-token"
        open("screen-error-light", look = ::shownAsIfNamed)
    }

    @Test
    @Config(qualifiers = "+night")
    fun firstStartDark() = open("screen-first-dark", whole = true)

    /** For docs/images/android-setup.png. */
    @Test
    @Config(qualifiers = "+night")
    fun firstStartGuide() = open("screen-guide-dark")

    @Test
    fun ready() = withPc {
        setUpEverything()
        open("screen-off-light") { assertEquals("The dot is off", it.findViewById<TextView>(R.id.statusTitle).text) }
        Settings(app).showDot = true
        open("screen-ready-light-whole", whole = true) {
            assertEquals("Ready", it.findViewById<TextView>(R.id.statusTitle).text)
            assertEquals(View.GONE, it.findViewById<View>(R.id.connectionBody).visibility)
        }
        open("screen-connection-light", scrollTo = 200) {
            it.findViewById<View>(R.id.connectionToggle).performClick()
            shownAsIfNamed(it)
        }
    }

    @Test
    @Config(qualifiers = "+night")
    fun readyDark() = withPc {
        setUpEverything()
        Settings(app).showDot = true
        open("screen-ready-dark")
    }

    @Test
    fun icons() {
        val size = 432
        val b = Bitmap.createBitmap(size * 4, size, Bitmap.Config.ARGB_8888)
        val c = Canvas(b)
        c.drawColor(Color.WHITE)
        fun draw(id: Int, x: Int, tint: Int? = null, inset: Int = 0) = app.getDrawable(id)!!.mutate().run {
            tint?.let { setTint(it) }
            setBounds(x + inset, inset, x + size - inset, size - inset)
            draw(c)
        }
        for ((n, layers) in listOf(
            listOf(R.drawable.ic_launcher_background to null, R.drawable.ic_launcher_foreground to null),
            listOf(R.drawable.ic_launcher_monochrome to 0xFF1B4FA8.toInt()),
        ).withIndex()) {
            c.save()
            c.clipPath(Path().apply { addCircle(size * (n + 0.5f), size / 2f, size / 3f, Path.Direction.CW) })
            if (n == 1) c.drawColor(0xFFD6E3FF.toInt())
            for ((id, tint) in layers) draw(id, n * size, tint)
            c.restore()
        }
        c.drawRect(size * 2f, 0f, size * 4f, size.toFloat(), Paint().apply { color = 0xFF202124.toInt() })
        draw(R.drawable.ic_stat_dot, size * 2, inset = 60)
        draw(R.drawable.ic_stat_dot, size * 3, inset = size / 2 - 45)
        Pictures.save("icons", b)
        assertTrue(b.getPixel(size / 2, size / 2) != Color.WHITE)
    }
}
