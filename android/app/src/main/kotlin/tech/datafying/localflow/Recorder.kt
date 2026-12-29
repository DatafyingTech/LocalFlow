package tech.datafying.localflow

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Process
import android.util.Log
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.math.sqrt

/**
 * Captures 16 kHz mono 16-bit PCM into a [WavBuffer] and reports the RMS level of every 20 ms.
 * Everything that can take time (opening and closing the microphone) happens on its own thread, so
 * neither the dot's animation nor sending waits for it. Callbacks arrive on that thread.
 */
class Recorder(
    private val maxMillis: Long,
    private val onLevel: (Float) -> Unit,
    /** [maxMillis] is reached; the recording should be sent. */
    private val onLimit: () -> Unit,
    /** The microphone could not be opened, or with `true` it stopped working while recording. */
    private val onFail: (Boolean) -> Unit,
) {
    companion object {
        const val SAMPLE_RATE = 16_000
        private const val TAG = "LocalFlow.Recorder"
        private const val CHUNK_SAMPLES = SAMPLE_RATE / 50   // 20 ms
        private const val STOP_WAIT_MS = 700L
    }

    @Volatile private var running = false
    private val out = WavBuffer()
    /** What was recorded so far; it goes on growing. */
    val audio: WavBuffer get() = out
    private val finished = CountDownLatch(1)

    /** Requires RECORD_AUDIO to have been granted; the caller checks. Use each Recorder once. */
    fun start() {
        running = true
        Thread({
            Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO)
            val mic = open()
            try {
                if (mic == null) {
                    if (running) onFail(false)
                } else {
                    loop(mic)
                }
            } finally {
                finished.countDown()                          // the audio is complete: do not make anyone wait for the rest
                mic?.let {
                    try { it.stop() } catch (ignored: IllegalStateException) {}
                    it.release()
                }
            }
        }, "localflow-rec").start()
    }

    @SuppressLint("MissingPermission")
    private fun open(): AudioRecord? {
        val minBuf = AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        if (minBuf <= 0) return null
        var mic: AudioRecord? = null
        return try {
            mic = AudioRecord(
                MediaRecorder.AudioSource.VOICE_RECOGNITION,
                SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, maxOf(minBuf, SAMPLE_RATE),
            )
            check(mic.state == AudioRecord.STATE_INITIALIZED) { "not initialised" }
            mic.startRecording()
            check(mic.recordingState == AudioRecord.RECORDSTATE_RECORDING) { "did not start" }
            mic
        } catch (e: Exception) {
            Log.w(TAG, "microphone unavailable", e)
            mic?.release()
            null
        }
    }

    private fun loop(mic: AudioRecord) {
        val chunk = ShortArray(CHUNK_SAMPLES)
        val bytes = ByteBuffer.allocate(CHUNK_SAMPLES * 2).order(ByteOrder.LITTLE_ENDIAN)
        val maxBytes = maxMillis * SAMPLE_RATE * 2 / 1000

        fun keep(n: Int): Int {
            bytes.asShortBuffer().put(chunk, 0, n)
            return synchronized(out) {
                out.write(bytes.array(), 0, n * 2)
                out.pcmSize
            }
        }

        while (running) {
            val n = mic.read(chunk, 0, chunk.size)
            if (n < 0) {
                Log.w(TAG, "read error $n")
                if (running) onFail(true)
                return
            }
            if (n == 0) continue
            val total = keep(n)
            onLevel(rms(chunk, n))
            if (total >= maxBytes) {
                onLimit()
                return
            }
        }
        // The last syllable is still in the buffer when the finger lifts.
        var left = SAMPLE_RATE / CHUNK_SAMPLES
        while (left-- > 0) {
            val n = mic.read(chunk, 0, chunk.size, AudioRecord.READ_NON_BLOCKING)
            if (n <= 0) break
            keep(n)
        }
    }

    private fun rms(chunk: ShortArray, n: Int): Float {
        var sum = 0.0
        for (i in 0 until n) {
            val s = chunk[i].toDouble()
            sum += s * s
        }
        return (sqrt(sum / n) / 32768.0).toFloat()
    }

    /** Stops capture and returns everything recorded. */
    fun stop(): WavBuffer {
        running = false
        try {
            finished.await(STOP_WAIT_MS, TimeUnit.MILLISECONDS)
        } catch (ignored: InterruptedException) {
        }
        return synchronized(out) { out.close(); out }
    }

    /** Stops capture; nobody needs the audio, so nobody waits for it. */
    fun discard() {
        running = false
    }
}
