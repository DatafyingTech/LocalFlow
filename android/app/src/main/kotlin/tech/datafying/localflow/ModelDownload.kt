package tech.datafying.localflow

import android.content.Context
import android.net.ConnectivityManager
import android.os.StatFs
import android.system.ErrnoException
import android.system.OsConstants
import android.util.Log
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.util.concurrent.TimeUnit

/**
 * Fetches a [SpeechModel]: goes on where it stopped, waits for Wi-Fi unless mobile data is allowed, and gives a
 * file its real name only when its checksum was right. (Android's own download manager is no use here: on some
 * phones the app may not open the files it has fetched.) [ModelService] keeps the app alive meanwhile.
 */
class ModelDownload(private val ctx: Context, private val settings: Settings = Settings(ctx)) {

    sealed interface State {
        data object Missing : State
        /** [waiting]: for Wi-Fi, or for the network to come back. */
        data class Loading(val done: Long, val total: Long, val waiting: Boolean) : State
        data object Checking : State
        data object Ready : State
        data class Failed(val message: String) : State
    }

    /** Null when it has begun, otherwise why not. */
    fun start(model: SpeechModel, mobileData: Boolean): String? {
        val dir = model.dir(ctx).apply { mkdirs() }
        val need = left(dir, model.files) + SPARE_BYTES
        val free = StatFs(dir.path).availableBytes
        if (free < need) return ctx.getString(R.string.model_no_room, gigabytes(need), gigabytes(free))
        settings.setDownloadProblem(model, "")
        now = Now(model, State.Loading(model.bytes - left(dir, model.files), model.bytes, !mobileData && !onWifi()))
        ModelService.start(ctx, model, mobileData)
        return null
    }

    /** Ends it. What has arrived stays, and the next start goes on from there. */
    fun cancel(model: SpeechModel) {
        if (now?.model == model) now = null
        ModelService.stop(ctx)
        settings.setDownloadProblem(model, "")
    }

    /** How it stands. Cheap enough to ask every second. */
    fun state(model: SpeechModel): State {
        now?.let { if (it.model == model) return it.state }
        val problem = settings.downloadProblem(model)
        return when {
            model.installed(ctx) -> State.Ready
            problem.isNotEmpty() -> State.Failed(problem)
            else -> State.Missing
        }
    }

    /** Does the work; blocks until it is done, has failed or [stopped] says so. */
    fun run(model: SpeechModel, mobileData: Boolean, stopped: () -> Boolean, told: (State) -> Unit): State {
        val end = fetch(model.dir(ctx), model.files, "$base/${model.folder}-", { mobileData && connected() || onWifi() }, stopped) {
            if (!stopped()) {
                now = Now(model, it)
                told(it)
            }
        }
        if (end is State.Failed) settings.setDownloadProblem(model, end.message)
        if (!stopped()) now = null
        return end
    }

    internal fun fetch(
        dir: File, files: List<SpeechModel.Part>, from: String, allowed: () -> Boolean, stopped: () -> Boolean, told: (State) -> Unit,
    ): State {
        dir.mkdirs()
        val total = files.sumOf { it.size }
        var failures = 0
        for (part in files) {
            val target = File(dir, part.name)
            if (target.length() == part.size) continue
            val growing = File(dir, part.name + PART)
            while (growing.length() < part.size) {
                if (stopped()) return State.Missing
                if (!allowed()) {
                    told(State.Loading(total - left(dir, files), total, true))
                    Thread.sleep(waitMs)
                    continue
                }
                val before = growing.length()
                try {
                    get(from + part.name, growing, part.size, stopped) { told(State.Loading(total - left(dir, files), total, false)) }
                } catch (e: Refused) {
                    Log.w(TAG, "${part.name}: the server said ${e.code}")
                    return State.Failed(ctx.getString(R.string.model_failed, e.code))
                } catch (e: IOException) {
                    if ((e.cause as? ErrnoException)?.errno == OsConstants.ENOSPC || StatFs(dir.path).availableBytes < 1 shl 20) {
                        return State.Failed(ctx.getString(R.string.model_no_room_now))
                    }
                    failures = if (growing.length() > before) 1 else failures + 1
                    Log.i(TAG, "${part.name} at ${growing.length()}: ${e.javaClass.simpleName}, attempt $failures")
                    if (failures >= ATTEMPTS) return State.Failed(ctx.getString(R.string.model_stopped))
                    told(State.Loading(total - left(dir, files), total, true))
                    Thread.sleep(waitMs * minOf(failures, 10))
                }
            }
            if (stopped()) return State.Missing
            told(State.Checking)
            if (growing.length() != part.size || SpeechModel.sha256(growing) != part.sha256 || !growing.renameTo(target)) {
                growing.delete()
                return State.Failed(ctx.getString(R.string.model_damaged))
            }
        }
        return State.Ready
    }

    private class Refused(val code: Int) : Exception()

    /** Adds to [file] what is still missing of it. */
    private fun get(url: String, file: File, size: Long, stopped: () -> Boolean, told: () -> Unit) {
        val have = file.length()
        val request = Request.Builder().url(url).header("User-Agent", "LocalFlow-Android/${BuildConfig.VERSION_NAME}")
            .header("Accept-Encoding", "identity").apply { if (have > 0) header("Range", "bytes=$have-") }.build()
        http.newCall(request).execute().use { r ->
            if (r.code == 416 || r.code >= 500 || r.code == 429) {          // a wrong place, or a server in trouble: later
                if (r.code == 416) file.delete()
                throw IOException("HTTP ${r.code}")
            }
            if (r.code != 200 && r.code != 206) throw Refused(r.code)
            FileOutputStream(file, r.code == 206).use { out ->
                val from = r.body!!.byteStream()
                val b = ByteArray(1 shl 16)
                var written = if (r.code == 206) have else 0
                var toldAt = 0L
                while (!stopped()) {
                    val n = from.read(b)
                    if (n < 0) break
                    written += n
                    if (written > size) throw IOException("more than expected")
                    out.write(b, 0, n)
                    val t = System.nanoTime()
                    if (t - toldAt > 500_000_000) {
                        toldAt = t
                        told()
                    }
                }
                if (!stopped() && written < size) throw IOException("cut off")
            }
        }
    }

    private fun left(dir: File, files: List<SpeechModel.Part>) = files.sumOf {
        if (File(dir, it.name).length() == it.size) 0 else maxOf(0, it.size - File(dir, it.name + PART).length())
    }

    private val net get() = ctx.getSystemService(ConnectivityManager::class.java)
    private fun connected() = net.activeNetwork != null

    /** On a network that costs nothing extra. */
    fun onWifi(): Boolean = connected() && !net.isActiveNetworkMetered

    private data class Now(val model: SpeechModel, val state: State)

    companion object {
        private const val TAG = "LocalFlow.Download"
        private const val PART = ".part"
        private const val SPARE_BYTES = 500L shl 20
        private const val ATTEMPTS = 40
        internal var waitMs = 2000L

        /** The download that is under way in this process. */
        @Volatile private var now: Now? = null

        /** Release files of this project; the names are "folder-file". */
        @Volatile var base = "https://github.com/DatafyingTech/LocalFlow/releases/download/phone-models-1"

        private val http = OkHttpClient.Builder().connectTimeout(20, TimeUnit.SECONDS).readTimeout(30, TimeUnit.SECONDS).build()

        fun gigabytes(bytes: Long) = "%.1f GB".format(bytes / 1e9)
    }
}
