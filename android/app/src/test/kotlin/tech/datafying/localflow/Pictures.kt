package tech.datafying.localflow

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.RadialGradient
import android.graphics.Shader
import android.view.View
import java.io.File
import java.io.FileOutputStream

/** Draws the real views into bitmaps; writes them to the folder LOCALFLOW_PICTURES when that is set. */
object Pictures {
    private val folder = System.getenv("LOCALFLOW_PICTURES")?.takeIf { it.isNotBlank() }?.let(::File)

    fun save(name: String, picture: Bitmap) {
        val dir = folder ?: return
        dir.mkdirs()
        FileOutputStream(File(dir, "$name.png")).use { picture.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    fun of(view: View, w: Int, h: Int): Bitmap {
        view.measure(
            View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(h, View.MeasureSpec.EXACTLY),
        )
        view.layout(0, 0, w, h)
        return Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888).also { view.draw(Canvas(it)) }
    }

    /** The backgrounds that a floating dot meets: white, black, and something like a photo. */
    val BACKGROUNDS: List<(Canvas) -> Unit> = listOf(
        { c -> c.drawColor(Color.WHITE) },
        { c -> c.drawColor(Color.BLACK) },
        ::photo,
    )

    private fun photo(c: Canvas) {
        val w = c.width.toFloat()
        val h = c.height.toFloat()
        val p = Paint()
        p.shader = LinearGradient(0f, 0f, w, h, intArrayOf(0xFF2E6F8E.toInt(), 0xFFE8B071.toInt(), 0xFF7A3B2E.toInt()), null, Shader.TileMode.CLAMP)
        c.drawRect(0f, 0f, w, h, p)
        val r = java.util.Random(4)
        repeat(60) {
            val x = r.nextFloat() * w
            val y = r.nextFloat() * h
            val size = (0.04f + 0.14f * r.nextFloat()) * maxOf(w, h)
            val tone = Color.HSVToColor(150, floatArrayOf(r.nextFloat() * 360, 0.5f, 0.3f + 0.7f * r.nextFloat()))
            p.shader = RadialGradient(x, y, size, tone, tone and 0xFFFFFF, Shader.TileMode.CLAMP)
            c.drawCircle(x, y, size, p)
        }
    }
}
