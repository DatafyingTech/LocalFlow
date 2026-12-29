package tech.datafying.localflow

import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.IOException
import java.io.InterruptedIOException
import java.net.ConnectException
import java.net.InetAddress
import java.net.NoRouteToHostException
import java.net.PortUnreachableException
import java.net.Socket
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.util.concurrent.TimeUnit
import javax.net.SocketFactory

/**
 * The phone side of docs/API.md. Blocking calls; run them off the main thread.
 * Every failure is an [ApiException] whose [ApiException.kind] maps to a dot state and a toast.
 */
class ApiClient(private val settings: Settings) {

    /**
     * NO_DNS / REFUSED / UNREACHABLE are kept apart because they are
     * three different jobs for the user: turn Tailscale on, start LocalFlow on the PC, wake the
     * PC up. NETWORK stays as the catch-all for an IOException none of them explain.
     */
    enum class Kind {
        UNAUTHORIZED, UNAVAILABLE, TIMEOUT, NO_DNS, REFUSED, UNREACHABLE, NETWORK, SERVER, BAD_URL,
        /** The speech model on this phone, not the PC. */
        PHONE,
    }

    /** What the PC answered when it was told that audio is coming. */
    enum class PcState { READY, LOADING, PAUSED }

    class ApiException(
        val kind: Kind,
        message: String,
        val status: Int = 0,
        /** Exception class that actually failed, for the Diagnose button. Never shown in a toast. */
        val causeName: String = "",
    ) : Exception(message) {
        /** True when the same audio may well succeed later: it is kept, so a tap can send it again. */
        val retryable: Boolean get() = kind != Kind.SERVER && kind != Kind.BAD_URL
    }

    data class Health(
        val ok: Boolean,
        val version: String,
        val engine: String,
        val gpu: Boolean,
        val llm: String,
        val llmOk: Boolean,
        val ready: Boolean,
        /** Why the PC will not become ready by itself; "" normally (since 0.3.1). */
        val error: String = "",
    )

    data class Dictation(
        val text: String,
        val raw: String,
        val level: String,
        val llmUsed: Boolean,
        val pressEnter: Boolean,
        val empty: Boolean,
        val audioSeconds: Double,
        val totalMs: Double,
        /** A part could not be understood and is not in the text. */
        val incomplete: Boolean = false,
    )

    companion object {
        const val MODE_PTT = "ptt"
        const val MODE_HANDSFREE = "handsfree"
        private const val CONNECT_S = 5L
        private const val READ_PTT_S = 30L
        private const val READ_HANDSFREE_S = 120L
        private const val WARM_CONNECT_S = 2L
        private const val WARM_READ_S = 3L
        private val WAV = "audio/wav".toMediaType()

        const val MSG_URL_BLANK = "No PC address set. Paste the setup line from your PC."
        const val MSG_URL_MALFORMED = "That address does not look right. Expected http://pc-name.tailnet.ts.net"

        // The three ways "PC not reachable" actually happens, each with its own fix.
        const val MSG_NO_DNS = "Tailscale is off on this phone, or the PC name is wrong"
        const val MSG_REFUSED = "The PC is on the network but LocalFlow is not running on it"
        const val MSG_UNREACHABLE = "The PC is offline or asleep"
        const val MSG_NETWORK = "Could not reach the PC"

        /**
         * Which of the three failures is this?
         *
         * - the name did not resolve            -> Tailscale is off here / wrong PC name
         * - the host answered with a reset       -> the PC is up, LocalFlow is not
         * - nothing answered at all, or no route -> the PC is off or asleep
         *
         * ConnectException covers both "refused" and "timed out"/"no route" depending on the
         * message the OS put in it, so the text is what separates them. UnknownHostException is
         * checked first because it is also an IOException.
         */
        fun kindForIo(e: IOException): Kind {
            val msg = (e.message ?: "") + " " + (e.cause?.message ?: "")
            return when {
                e is UnknownHostException -> Kind.NO_DNS
                e is NoRouteToHostException || e is PortUnreachableException -> Kind.UNREACHABLE
                e is SocketTimeoutException -> Kind.UNREACHABLE
                e is ConnectException && msg.contains("refused", ignoreCase = true) -> Kind.REFUSED
                e is ConnectException && msg.contains("ECONNREFUSED", ignoreCase = true) -> Kind.REFUSED
                e is ConnectException -> Kind.UNREACHABLE
                msg.contains("ECONNREFUSED", ignoreCase = true) -> Kind.REFUSED
                msg.contains("unable to resolve host", ignoreCase = true) -> Kind.NO_DNS
                else -> Kind.NETWORK
            }
        }

        /** The one sentence the user sees for a [Kind]. */
        fun messageFor(kind: Kind): String = when (kind) {
            Kind.NO_DNS -> MSG_NO_DNS
            Kind.REFUSED -> MSG_REFUSED
            Kind.UNREACHABLE -> MSG_UNREACHABLE
            Kind.NETWORK -> MSG_NETWORK
            Kind.TIMEOUT -> "PC busy, tap to retry"
            Kind.UNAUTHORIZED -> "Wrong token"
            Kind.UNAVAILABLE -> "PC is warming up / paused"
            Kind.BAD_URL -> MSG_URL_MALFORMED
            Kind.SERVER -> "The PC answered with an error"
            Kind.PHONE -> "The speech model on this phone did not work"
        }

        const val MSG_PAUSED = "LocalFlow is paused on the PC. Resume it from the tray"

        /** A 503 means one of several things, and the PC says which one in [error]. */
        fun messageForUnavailable(error: String): String = when {
            error.startsWith("busy", ignoreCase = true) -> messageFor(Kind.TIMEOUT)
            pcState(503, error) == PcState.PAUSED -> MSG_PAUSED
            error.isBlank() || pcState(503, error) == PcState.LOADING -> messageFor(Kind.UNAVAILABLE)
            else -> error                              // "restarting", or why the speech engine did not load
        }

        /** The PC's state from its answer to /v1/warm; null when the answer says nothing about it. */
        fun pcState(code: Int, error: String): PcState? = when {
            code == 200 -> PcState.READY
            code != 503 -> null
            error.contains("paused", ignoreCase = true) -> PcState.PAUSED
            error.contains("not ready", ignoreCase = true) || error.contains("not loaded", ignoreCase = true) -> PcState.LOADING
            else -> null
        }

        /** Blank means "never set up"; malformed means the user typed something that is not a URL. */
        fun classifyUrl(raw: String): UrlProblem = when {
            raw.isBlank() -> UrlProblem.BLANK
            raw.trim().toHttpUrlOrNull() == null -> UrlProblem.MALFORMED
            else -> UrlProblem.NONE
        }

        /** Human-readable reason the address cannot be used, or null when it can. */
        fun urlProblemMessage(raw: String): String? = when (classifyUrl(raw)) {
            UrlProblem.BLANK -> MSG_URL_BLANK
            UrlProblem.MALFORMED -> MSG_URL_MALFORMED
            UrlProblem.NONE -> null
        }
    }

    enum class UrlProblem { NONE, BLANK, MALFORMED }

    /** Sends the last small packet of a request at once instead of waiting for an acknowledgement first. */
    private object PromptSockets : SocketFactory() {
        private val plain = getDefault()
        private fun Socket.prompt() = apply { tcpNoDelay = true }
        override fun createSocket(): Socket = plain.createSocket().prompt()
        override fun createSocket(host: String, port: Int): Socket = plain.createSocket(host, port).prompt()
        override fun createSocket(host: String, port: Int, local: InetAddress, localPort: Int): Socket =
            plain.createSocket(host, port, local, localPort).prompt()
        override fun createSocket(host: InetAddress, port: Int): Socket = plain.createSocket(host, port).prompt()
        override fun createSocket(host: InetAddress, port: Int, local: InetAddress, localPort: Int): Socket =
            plain.createSocket(host, port, local, localPort).prompt()
    }

    /**
     * A kept connection that has gone stale, or one of the PC's two addresses not answering, is no reason
     * to fail: the request is sent once more. All three clients share their connections, so the call that
     * says "audio is coming" has already opened the one that the audio uses.
     */
    private val client = OkHttpClient.Builder()
        .socketFactory(PromptSockets)
        .connectTimeout(CONNECT_S, TimeUnit.SECONDS)
        .readTimeout(READ_PTT_S, TimeUnit.SECONDS)
        .writeTimeout(READ_PTT_S, TimeUnit.SECONDS)
        .retryOnConnectionFailure(true)
        .build()
    private val patient = client.newBuilder()
        .readTimeout(READ_HANDSFREE_S, TimeUnit.SECONDS)
        .writeTimeout(READ_HANDSFREE_S, TimeUnit.SECONDS)
        .build()
    private val brief = client.newBuilder()
        .connectTimeout(WARM_CONNECT_S, TimeUnit.SECONDS)
        .readTimeout(WARM_READ_S, TimeUnit.SECONDS)
        .writeTimeout(WARM_READ_S, TimeUnit.SECONDS)
        .build()

    private fun baseUrl(): HttpUrl {
        val raw = settings.serverUrl
        return raw.trim().toHttpUrlOrNull()
            ?: throw ApiException(Kind.BAD_URL, urlProblemMessage(raw) ?: MSG_URL_MALFORMED)
    }

    private fun userAgent() = "LocalFlow-Android/${BuildConfig.VERSION_NAME}"

    /** GET /v1/health (no auth). */
    fun health(): Health {
        val url = baseUrl().newBuilder().addPathSegments("v1/health").build()
        val req = Request.Builder().url(url).header("User-Agent", userAgent()).get().build()
        val body = execute(client, req) { code, body ->
            if (code != 200) throw ApiException(Kind.SERVER, errorMessage(body, code), code)
            body
        }
        val j = parseJson(body)
        return Health(
            ok = j.optBoolean("ok", false),
            version = j.optString("version", "?"),
            engine = j.optString("engine", "?"),
            gpu = j.optBoolean("gpu", false),
            llm = j.optString("llm", ""),
            llmOk = j.optBoolean("llm_ok", false),
            ready = j.optBoolean("ready", false),
            error = j.optString("error", ""),
        )
    }

    /**
     * POST /v1/dictate. The first [size] bytes of [wav] are a complete WAV file; [mode] is [MODE_PTT]
     * or [MODE_HANDSFREE].
     * [lastInsert] is how the previous result was delivered (`last_insert` in docs/API.md);
     * null on the first dictation, when it is left out. [multiline]: whether the focused field takes
     * line breaks; left out when null (unknown). [withinMs]: give up after that time; 0 = the usual patience. PCs that do not know a parameter ignore it.
     */
    fun dictate(
        wav: ByteArray, mode: String, app: String?, lastInsert: String? = null, size: Int = wav.size,
        multiline: Boolean? = null, withinMs: Long = 0,
    ): Dictation {
        val urlBuilder = baseUrl().newBuilder().addPathSegments("v1/dictate").addQueryParameter("mode", mode)
        if (!app.isNullOrBlank()) urlBuilder.addQueryParameter("app", app.take(80))
        if (!lastInsert.isNullOrBlank()) urlBuilder.addQueryParameter("last_insert", lastInsert)
        if (multiline != null) urlBuilder.addQueryParameter("multiline", if (multiline) "1" else "0")
        val req = Request.Builder()
            .url(urlBuilder.build())
            .header("Authorization", "Bearer ${settings.token}")
            .header("User-Agent", userAgent())
            .post(wav.toRequestBody(WAV, 0, size))
            .build()
        val body = execute(if (mode == MODE_HANDSFREE) patient else client, req, withinMs) { code, body ->
            when (code) {
                200 -> body
                401 -> throw ApiException(Kind.UNAUTHORIZED, messageFor(Kind.UNAUTHORIZED), code)
                503 -> throw ApiException(Kind.UNAVAILABLE, messageForUnavailable(serverError(body)), code)
                413 -> throw ApiException(Kind.SERVER, "Recording too long for the PC", code)
                else -> throw ApiException(Kind.SERVER, errorMessage(body, code), code)
            }
        }
        val j = parseJson(body)
        val timings = j.optJSONObject("timings")
        return Dictation(
            text = j.optString("text", ""),
            raw = j.optString("raw", ""),
            level = j.optString("level", ""),
            llmUsed = j.optBoolean("llm_used", false),
            pressEnter = j.optBoolean("press_enter", false),
            empty = j.optBoolean("empty", false),
            audioSeconds = j.optDouble("audio_s", 0.0),
            totalMs = timings?.optDouble("total_ms", 0.0) ?: 0.0,
        )
    }

    /**
     * POST /v1/warm: ask the PC to start reloading its cleanup model now, so the reload hides
     * behind the user speaking instead of delaying the first result after an idle spell.
     * Short timeouts, and every failure (including a missing endpoint on an older PC build) is
     * swallowed. Returns what the PC said about itself, or null when it said nothing.
     */
    fun warm(): PcState? =
        try {
            val url = baseUrl().newBuilder().addPathSegments("v1/warm").build()
            val req = Request.Builder()
                .url(url)
                .header("Authorization", "Bearer ${settings.token}")
                .header("User-Agent", userAgent())
                .post(ByteArray(0).toRequestBody(null))
                .build()
            brief.newCall(req).execute().use { pcState(it.code, serverError(it.body?.string() ?: "")) }
        } catch (ignored: Exception) {
            null                                       // best effort only; the dictation reports real problems
        }

    private fun <T> execute(c: OkHttpClient, req: Request, withinMs: Long = 0, handle: (Int, String) -> T): T {
        try {
            val call = c.newCall(req)
            if (withinMs > 0) call.timeout().timeout(withinMs, TimeUnit.MILLISECONDS)
            call.execute().use { resp ->
                val body = resp.body?.string() ?: ""
                return handle(resp.code, body)
            }
        } catch (e: SocketTimeoutException) {
            // Connect timeouts mean the PC is not there; read timeouts mean it is busy thinking.
            if (e.message?.contains("connect", ignoreCase = true) == true) {
                throw ApiException(Kind.UNREACHABLE, MSG_UNREACHABLE, causeName = e.javaClass.simpleName)
            }
            throw ApiException(Kind.TIMEOUT, messageFor(Kind.TIMEOUT), causeName = e.javaClass.simpleName)
        } catch (e: InterruptedIOException) {
            throw ApiException(Kind.TIMEOUT, messageFor(Kind.TIMEOUT), causeName = e.javaClass.simpleName)
        } catch (e: IOException) {
            val kind = kindForIo(e)
            throw ApiException(kind, messageFor(kind), causeName = e.javaClass.simpleName)
        }
    }

    private fun parseJson(body: String): JSONObject = try {
        JSONObject(body)
    } catch (e: Exception) {
        throw ApiException(Kind.SERVER, "PC sent an unreadable reply")
    }

    private fun errorMessage(body: String, code: Int): String {
        val fromServer = serverError(body)
        return if (fromServer.isNotBlank()) fromServer else "PC error $code"
    }

    private fun serverError(body: String): String =
        try { JSONObject(body).optString("error", "") } catch (ignored: Exception) { "" }
}
