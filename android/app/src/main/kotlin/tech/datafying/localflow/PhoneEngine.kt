package tech.datafying.localflow

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import com.k2fsa.sherpa.onnx.OfflineCohereTranscribeModelConfig
import com.k2fsa.sherpa.onnx.OfflineModelConfig
import com.k2fsa.sherpa.onnx.OfflineRecognizer
import com.k2fsa.sherpa.onnx.OfflineRecognizerConfig
import com.k2fsa.sherpa.onnx.OfflineTransducerModelConfig
import com.k2fsa.sherpa.onnx.SileroVadModelConfig
import com.k2fsa.sherpa.onnx.Vad
import com.k2fsa.sherpa.onnx.VadModelConfig
import org.json.JSONObject
import java.io.File
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.atomic.AtomicInteger
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Dictation without a PC. What [OverlayService] needs of it, so that tests can stand in for it. */
interface PhoneSpeech {
    /** The chosen model is on the phone. */
    fun available(): Boolean

    /** Somebody is likely to dictate soon. Returns at once. */
    fun warm()

    /** A recording has begun; it is listened to while it grows. Returns at once. */
    fun begin(audio: WavBuffer)

    /** Nobody wants the text of that recording any more. */
    fun drop(audio: WavBuffer)

    /** The text of a complete recording. Blocks; throws [ApiClient.ApiException]. */
    fun dictate(audio: WavBuffer, app: String?, lineBreaks: Boolean): ApiClient.Dictation

    /** Gives the memory back. */
    fun close()
}

/**
 * The speech model and the PC's Python files in this process: Android gives an app with a dot over other apps
 * the fast processor cores, but not a helper process without one.
 */
class PhoneEngine(context: Context, private val settings: Settings) : PhoneSpeech {
    private val ctx = context.applicationContext
    private val main = Handler(Looper.getMainLooper())
    private val lock = Any()                             // loading and leaving
    private var loaded: Loaded? = null
    private var listening: Pair<WavBuffer, PyObject>? = null
    private val busy = AtomicInteger()
    @Volatile private var closed = false
    private val rest = Runnable { leaveIfIdle() }
    private val loader = java.util.concurrent.Executors.newSingleThreadExecutor { r -> Thread(r, "localflow-speech") }

    override fun available() = settings.speechModel.installed(ctx)

    override fun warm() {
        if (!available()) return
        later { quietly { load() } }
    }

    override fun begin(audio: WavBuffer) {
        if (!available()) return
        later { quietly { listen(audio) } }
    }

    override fun drop(audio: WavBuffer) = later {
        synchronized(lock) {
            listening?.takeIf { it.first === audio }?.let { quietly { it.second.callAttr("cancel") }; listening = null }
        }
    }

    /** After [close] there is nothing left to do. */
    private fun later(block: () -> Unit) {
        try {
            loader.execute { if (!closed) block() }
        } catch (ignored: RejectedExecutionException) {
        }
    }

    override fun dictate(audio: WavBuffer, app: String?, lineBreaks: Boolean): ApiClient.Dictation {
        if (!available()) throw ApiClient.ApiException(ApiClient.Kind.PHONE, ctx.getString(R.string.model_missing))
        busy.incrementAndGet()
        try {
            val listener = listen(audio)
            val j = JSONObject(listener.callAttr("finish", app.orEmpty(), lineBreaks).toString())
            synchronized(lock) { if (listening?.first === audio) listening = null }
            Log.i(TAG, "%.1f s of speech: %.0f ms, %d runs while speaking, %s".format(
                j.getDouble("audio_s"), j.getDouble("total_ms"), j.getInt("runs"), j.getString("why").ifEmpty { "text" }))
            if (j.getString("why") == "not understood") {
                // SERVER: sending the same audio again would not help, so it is not kept.
                throw ApiClient.ApiException(ApiClient.Kind.SERVER, ctx.getString(R.string.not_understood))
            }
            return ApiClient.Dictation(
                text = j.getString("text"), raw = j.getString("raw"), level = "none", llmUsed = false,
                pressEnter = j.getBoolean("press_enter"), empty = j.getBoolean("empty"),
                audioSeconds = j.getDouble("audio_s"), totalMs = j.getDouble("total_ms"),
                incomplete = j.getDouble("lost_s") > 0,
            )
        } catch (e: ApiClient.ApiException) {
            throw e
        } catch (e: Throwable) {                          // a damaged file, no memory, or a fault in the rules
            Log.e(TAG, "dictation on the phone failed", e)
            synchronized(lock) { leave() }
            throw ApiClient.ApiException(ApiClient.Kind.PHONE, ApiClient.messageFor(ApiClient.Kind.PHONE), causeName = e.javaClass.simpleName)
        } finally {
            if (busy.decrementAndGet() == 0 && closed) synchronized(lock) { leave() } else restLater()
        }
    }

    override fun close() {
        main.removeCallbacks(rest)
        // What is being written down is finished first; [dictate] then clears up.
        loader.execute { closed = true; synchronized(lock) { if (busy.get() == 0) leave() } }
        loader.shutdown()
    }

    private fun quietly(block: () -> Unit) = try {
        block()
    } catch (e: Throwable) {
        Log.e(TAG, "speech model", e)                     // the dictation itself reports it
        Unit
    }

    /** Listens to [audio] from its beginning, however late this is called. */
    private fun listen(audio: WavBuffer): PyObject = synchronized(lock) {
        listening?.let { (of, listener) ->
            if (of === audio) return listener
            quietly { listener.callAttr("cancel") }
            listening = null
        }
        load()
        python().callAttr("Listener", audio).also { listening = audio to it }
    }

    private fun load(): Loaded = synchronized(lock) {
        val model = settings.speechModel
        restLater()
        loaded?.let { if (it.model == model) return it }
        leave()
        val t = SystemClock.elapsedRealtime()
        val rules = python()
        val fresh = Loaded(ctx, model)
        rules.callAttr("setup", fresh, rulesConfig)
        fresh.transcribe(noise)                           // the first run reads the weights from the storage
        loaded = fresh
        Log.i(TAG, "$model ready in ${SystemClock.elapsedRealtime() - t} ms")
        fresh
    }

    /** A second of faint noise. (For digital silence some models make up a sentence.) */
    private val noise by lazy {
        val r = java.util.Random(1)
        ByteBuffer.allocate(4 * RATE).order(ByteOrder.LITTLE_ENDIAN).apply { repeat(RATE) { putFloat(r.nextGaussian().toFloat() * 0.01f) } }.array()
    }
    private val rulesConfig by lazy { ctx.assets.open("cleanup.json").bufferedReader().use { it.readText() } }

    private fun python(): PyObject {
        if (!Python.isStarted()) Python.start(AndroidPlatform(ctx))
        return Python.getInstance().getModule("phone")
    }

    private fun restLater() {
        main.removeCallbacks(rest)
        if (!closed) main.postDelayed(rest, REST_MS)
    }

    private fun leaveIfIdle() {
        if (busy.get() > 0 || listening != null) restLater() else later { synchronized(lock) { if (busy.get() == 0 && listening == null) leave() } }
    }

    private fun leave() {
        listening?.let { l -> quietly { l.second.callAttr("cancel") } }
        listening = null
        loaded?.close()
        loaded = null
    }

    /** What Python calls: the model and the voice detector. */
    class Loaded(ctx: Context, val model: SpeechModel) {
        class Heard(val text: String, val starts: FloatArray?)

        private var recognizer: OfflineRecognizer? = null
        private var detector: Vad? = null

        init {
            val dir = model.dir(ctx)
            fun path(name: String) = File(dir, name).path
            // Without this the library keeps a second, rearranged copy of the weights: 900 MB.
            val options = File(ctx.filesDir, "ort.config").apply { writeText("SessionConfig.session.disable_prepacking=1\n") }
            val cfg = OfflineModelConfig(tokens = path("tokens.txt"), numThreads = THREADS, provider = "cpu:${options.path}")
            when (model) {
                SpeechModel.ACCURATE -> cfg.cohereTranscribe = OfflineCohereTranscribeModelConfig(
                    encoder = path("encoder.int8.onnx"), decoder = path("decoder.int8.onnx"), language = "en",
                )
                SpeechModel.FAST -> {
                    cfg.transducer = OfflineTransducerModelConfig(path("encoder.int8.onnx"), path("decoder.int8.onnx"), path("joiner.int8.onnx"))
                    cfg.modelType = "nemo_transducer"
                }
            }
            recognizer = OfflineRecognizer(config = OfflineRecognizerConfig(modelConfig = cfg))
            detector = Vad(ctx.assets, VadModelConfig(SileroVadModelConfig(model = "silero_vad.int8.onnx")))
        }

        @Synchronized
        fun transcribe(samples: ByteArray): Heard {
            val r = checkNotNull(recognizer) { "closed" }
            val s = r.createStream()
            try {
                s.acceptWaveform(floats(samples), RATE)
                r.decode(s)
                val out = r.getResult(s)
                return Heard(out.text.trim(), starts(out.tokens, out.timestamps))
            } finally {
                s.release()
            }
        }

        /** How sure the detector is of a voice in every 512 samples. */
        @Synchronized
        fun voice(samples: ByteArray): ByteArray {
            val d = checkNotNull(detector) { "closed" }
            val audio = floats(samples)
            val out = ByteBuffer.allocate(audio.size / FRAME * 4).order(ByteOrder.LITTLE_ENDIAN)
            d.reset()
            for (i in 0 until audio.size / FRAME) out.putFloat(d.compute(audio.copyOfRange(i * FRAME, (i + 1) * FRAME)))
            return out.array()
        }

        @Synchronized
        fun close() {
            recognizer?.release()
            detector?.release()
            recognizer = null
            detector = null
        }
    }

    companion object {
        private const val TAG = "LocalFlow.Speech"
        private const val RATE = 16_000
        private const val FRAME = 512
        private const val THREADS = 4
        /** Loading takes under a second, so the memory is not kept for the rest of the day. */
        private const val REST_MS = 10 * 60_000L

        /** Tests stand in for the real one here. */
        @Volatile internal var forTests: PhoneSpeech? = null

        fun of(ctx: Context, settings: Settings): PhoneSpeech = forTests ?: PhoneEngine(ctx, settings)

        internal fun floats(b: ByteArray): FloatArray =
            FloatArray(b.size / 4).also { ByteBuffer.wrap(b).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer().get(it) }

        /** When each word began. A piece that begins with a space begins a word; null when the model does not say. */
        internal fun starts(tokens: Array<String>, times: FloatArray): FloatArray? {
            if (tokens.isEmpty() || tokens.size != times.size) return null
            return tokens.indices.filter { it == 0 || tokens[it].startsWith(" ") || tokens[it].startsWith("\u2581") }
                .map { times[it] }.toFloatArray()
        }
    }
}
