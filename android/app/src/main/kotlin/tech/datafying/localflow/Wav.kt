package tech.datafying.localflow

import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Wraps raw little-endian PCM in a canonical 44-byte RIFF/WAVE header. Pure Kotlin, unit-tested. */
object Wav {
    const val HEADER_SIZE = 44

    fun build(pcm: ByteArray, sampleRate: Int = 16_000, channels: Int = 1, bitsPerSample: Int = 16): ByteArray =
        header(pcm.size, sampleRate, channels, bitsPerSample) + pcm

    fun header(pcmBytes: Int, sampleRate: Int = 16_000, channels: Int = 1, bitsPerSample: Int = 16): ByteArray {
        require(channels > 0 && bitsPerSample % 8 == 0 && sampleRate > 0) { "bad WAV format" }
        val blockAlign = channels * bitsPerSample / 8
        val byteRate = sampleRate * blockAlign
        val buf = ByteBuffer.allocate(HEADER_SIZE).order(ByteOrder.LITTLE_ENDIAN)
        buf.put(ascii("RIFF"))
        buf.putInt(36 + pcmBytes)
        buf.put(ascii("WAVE"))
        buf.put(ascii("fmt "))
        buf.putInt(16)                       // PCM fmt chunk size
        buf.putShort(1)                      // audio format 1 = PCM
        buf.putShort(channels.toShort())
        buf.putInt(sampleRate)
        buf.putInt(byteRate)
        buf.putShort(blockAlign.toShort())
        buf.putShort(bitsPerSample.toShort())
        buf.put(ascii("data"))
        buf.putInt(pcmBytes)
        return buf.array()
    }

    /** Seconds of audio in a raw 16-bit mono PCM buffer. */
    fun durationSeconds(pcmBytes: Int, sampleRate: Int = 16_000): Float =
        pcmBytes / 2f / sampleRate

    private fun ascii(s: String) = s.toByteArray(Charsets.US_ASCII)
}

/**
 * A WAV file that grows while someone speaks: room for the header first, then the samples. A long speech
 * is tens of megabytes, so it is sent from here without being copied again.
 */
class WavBuffer : ByteArrayOutputStream(Wav.HEADER_SIZE + 320_000) {
    init {
        write(ByteArray(Wav.HEADER_SIZE), 0, Wav.HEADER_SIZE)
    }

    private var closed = false
    val pcmSize: Int get() = count - Wav.HEADER_SIZE
    val seconds: Float get() = Wav.durationSeconds(pcmSize)

    /** The file is the first [size] of these bytes. */
    val bytes: ByteArray get() = buf

    /** Nothing more is added after this, not even by a microphone that answers late. */
    @Synchronized
    override fun close() {
        closed = true
        Wav.header(pcmSize).copyInto(buf)
    }

    @Synchronized
    override fun write(b: ByteArray, off: Int, len: Int) {
        if (!closed) super.write(b, off, len)
    }

    /** The samples from the [first] on, 16 bits each. For whoever listens while somebody still speaks. */
    @Synchronized
    fun since(first: Int): ByteArray {
        val from = Wav.HEADER_SIZE + first * 2
        return if (from >= count) ByteArray(0) else buf.copyOfRange(from, count)
    }
}
