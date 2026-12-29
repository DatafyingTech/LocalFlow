package tech.datafying.localflow

import android.app.Activity
import android.os.Bundle
import android.os.Debug
import android.os.SystemClock
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * Plays the WAV files in files/test through the phone's speech engine as if somebody was dictating them, and
 * writes files/test/result.json. Extras: speed (how many times as fast as life), pause (seconds of quiet
 * after each, as when a finger goes to the tick), model, name. With "base" it only sets where the setup screen
 * downloads the models from until the app ends, for a try with a server of your own.
 */
class SelfTestActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        intent.getStringExtra("base")?.let {
            ModelDownload.base = it
            finish()
            return
        }
        val speed = intent.getFloatExtra("speed", 1f)
        val pause = intent.getFloatExtra("pause", 0.5f)
        val settings = Settings(this)
        intent.getStringExtra("model")?.let { settings.speechModel = SpeechModel.valueOf(it) }
        val dir = File(getExternalFilesDir(null), "test")
        val name = intent.getStringExtra("name") ?: "result"
        finish()                                                  // whatever was in front is in front again
        val app = applicationContext
        Thread {
            val out = JSONArray()
            val engine = PhoneEngine(app, settings)
            for (f in dir.listFiles { f -> f.extension == "wav" }.orEmpty().sortedBy { it.name }) {
                val o = JSONObject().put("clip", f.name)
                try {
                    val pcm = f.readBytes().let { it.copyOfRange(44, it.size) } + ByteArray((pause * 16000).toInt() * 2)
                    val audio = WavBuffer()
                    engine.begin(audio)
                    val began = SystemClock.elapsedRealtime()
                    var at = 0
                    while (at < pcm.size) {
                        val n = minOf(640, pcm.size - at)
                        audio.write(pcm, at, n)
                        at += n
                        val due = began + (at / 32f / speed).toLong()
                        (due - SystemClock.elapsedRealtime()).takeIf { it > 0 }?.let { Thread.sleep(it) }
                    }
                    audio.close()
                    val t = SystemClock.elapsedRealtime()
                    val r = engine.dictate(audio, "com.example.notes", true)
                    o.put("seconds", r.audioSeconds).put("ms", SystemClock.elapsedRealtime() - t).put("raw", r.raw).put("text", r.text)
                } catch (e: Exception) {
                    o.put("error", e.toString())
                }
                o.put("cores", File("/proc/self/cpuset").readText().trim())
                out.put(o)
                Log.i("LocalFlow.SelfTest", "${f.name}: ${o.optLong("ms")} ms ${o.optString("error")}")
            }
            val m = Debug.MemoryInfo().also { Debug.getMemoryInfo(it) }
            File(dir, "$name.part").writeText(JSONObject().put("clips", out).put("pssMb", m.totalPss / 1024).toString(1))
            File(dir, "$name.part").renameTo(File(dir, "$name.json"))
            engine.close()
        }.start()
    }
}
