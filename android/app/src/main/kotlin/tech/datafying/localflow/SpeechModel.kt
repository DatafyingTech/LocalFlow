package tech.datafying.localflow

import android.content.Context
import java.io.File
import java.security.MessageDigest

/**
 * The speech models that run on the phone. The files are the publishers' own (sherpa-onnx packages); the
 * weights of [ACCURATE] were only moved into files of their own, so that Android can drop them from memory
 * and read them again (tools/split_weights.py).
 */
enum class SpeechModel(val folder: String, val files: List<Part>) {
    /** Cohere Transcribe 2.0 Nano, Apache-2.0. */
    ACCURATE(
        "cohere-nano",
        listOf(
            Part("encoder.int8.onnx", 3_261_242, "4f7d4153a2555418bbd9a03aed5a2bf594509578a501aee5ddd0e814f561b7f3"),
            Part("encoder.int8.weights", 751_697_920, "57186d12bcb1b3e3ff97b909745f90069754bd10bf3952c380eb68433bb436ca"),
            Part("decoder.int8.onnx", 656_523, "f814e6c791890503365cd8d7a291cc33a54ada5557f146de61f386739a508a93"),
            Part("decoder.int8.weights", 199_294_976, "9ea07152554ea5570e2507e6cb2b5aade9715974d8ce256b05fec30340e711df"),
            Part("tokens.txt", 207_432, "21ab6cd6f8e45f78021764f2e904e66434ff3a82508463a7f0a218eada320899"),
        ),
    ),

    /** NVIDIA Parakeet TDT 0.6B v2, CC-BY-4.0. */
    FAST(
        "parakeet-v2",
        listOf(
            Part("encoder.int8.onnx", 42_502_569, "742e2e690c0e3c4196a7563c78152828e6c11a8c91f8c9152844ea8541355837"),
            Part("encoder.int8.weights", 609_820_416, "b6678f0e972a038eb45f0f891c3a6be4a810131570e1d4b4702112a7b5aacfbb"),
            Part("decoder.int8.onnx", 7_257_753, "4d097bae3bac5c96018d5293ba39f1b657296102b142affda40378f38b020f41"),
            Part("joiner.int8.onnx", 1_739_080, "77a29f3e5ac7d37074e0af465391b80f314015d5b97f0f90c6c7767f1d56f428"),
            Part("tokens.txt", 9_384, "ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d"),
        ),
    );

    data class Part(val name: String, val size: Long, val sha256: String)

    val bytes: Long get() = files.sumOf { it.size }

    fun dir(ctx: Context) = File(home(ctx), folder)

    /** Every file is there. A file gets its name only when its checksum was right, see [ModelDownload]. */
    fun installed(ctx: Context): Boolean = files.all { File(dir(ctx), it.name).length() == it.size }

    fun delete(ctx: Context) {
        dir(ctx).deleteRecursively()
    }

    companion object {
        /** Private to the app, not in backups, and gone when the app is uninstalled. */
        fun home(ctx: Context): File = File(ctx.noBackupFilesDir, "speech")

        fun sha256(f: File): String {
            val md = MessageDigest.getInstance("SHA-256")
            f.inputStream().use { s ->
                val b = ByteArray(1 shl 20)
                while (true) {
                    val n = s.read(b)
                    if (n < 0) break
                    md.update(b, 0, n)
                }
            }
            return md.digest().joinToString("") { "%02x".format(it) }
        }
    }
}
