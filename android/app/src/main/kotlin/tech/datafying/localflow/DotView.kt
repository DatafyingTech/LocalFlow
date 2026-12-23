package tech.datafying.localflow

import android.content.Context
import android.graphics.Canvas
import android.os.SystemClock
import android.provider.Settings as SysSettings
import android.util.AttributeSet
import android.view.View
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * The floating dot, or with [asPill] the recording pill that grows out of it: the X, the waveform and
 * the tick. Both draw the same [motion], so one can take over from the
 * other without a jump. On the app's own screens it is a picture of a state at whatever size it is given.
 *
 * The view only draws; OverlayService interprets the gestures.
 */
class DotView @JvmOverloads constructor(
    context: Context, attrs: AttributeSet? = null,
    val motion: DotMotion = DotMotion(), private val asPill: Boolean = false,
) : View(context, attrs) {

    enum class State { LOADING, IDLE, LISTENING, HANDSFREE, PROCESSING, DONE, ERROR, PAUSED }
    enum class Region { CANCEL, CONFIRM, DOT }

    companion object {
        /** The dot is a target for a finger; what shows is [FACE_DP] wide in the middle of it. */
        const val TOUCH_DP = 48f
        const val FACE_DP = 32f
        const val PILL_DP = 200f
        private const val UNIT_DP = FACE_DP / DotArt.SIZE
        /** Room for the dot and its shadow, in units, when the view decides how big the dot is. */
        private const val ROOM = 38f

        /** The system's animation scale: 0 when the user has switched animations off. */
        fun animationScale(context: Context): Float = try {
            SysSettings.Global.getFloat(context.contentResolver, SysSettings.Global.ANIMATOR_DURATION_SCALE, 1f).coerceIn(0f, 10f)
        } catch (e: Exception) {
            1f
        }

        /**
         * Which control of the open pill is [along] pixels from the middle of the dot, towards the
         * middle of the screen. [tickAtHome]: the tick is where the dot was, the X at the far end.
         */
        fun regionAt(along: Float, density: Float, tickAtHome: Boolean): Region = when {
            along > (PILL_DP - TOUCH_DP) * density - TOUCH_DP / 2 * density -> if (tickAtHome) Region.CANCEL else Region.CONFIRM
            along < TOUCH_DP / 2 * density -> if (tickAtHome) Region.CONFIRM else Region.CANCEL
            else -> Region.DOT
        }
    }

    private val painter = DotPainter()
    /** The dot leaves the drawing to the pill while the pill is on screen. */
    var covered = false
        set(value) {
            if (field != value) {
                field = value
                invalidate()
            }
        }

    /** The pill opens towards the middle of the screen: to the left when the dot is on the right. */
    var opensLeft = true

    /** Called once, when the pill has been drawn for the first time and is about to show. */
    var onFirstDraw: (() -> Unit)? = null

    /** The time, for drawing a given moment in tests. */
    var clock: () -> Long = SystemClock::uptimeMillis

    private fun px(dp: Float) = (dp * resources.displayMetrics.density).roundToInt()
    fun touchPx(): Int = px(TOUCH_DP)
    fun pillPx(): Int = px(PILL_DP)

    fun show(state: State) {
        motion.go(state, clock())
        invalidate()
    }

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        setMeasuredDimension(
            resolveSize(if (asPill) pillPx() else touchPx(), widthMeasureSpec), resolveSize(touchPx(), heightMeasureSpec),
        )
    }

    override fun onDraw(canvas: Canvas) {
        onFirstDraw?.let {
            onFirstDraw = null
            it()
        }
        if (covered) return
        val now = clock()
        motion.at(now)
        val h = height.toFloat()
        if (asPill) {
            val home = touchPx() / 2f
            painter.draw(
                canvas, motion, if (opensLeft) width - home else home, h / 2,
                UNIT_DP * resources.displayMetrics.density, if (opensLeft) -1 else 1,
            )
        } else {
            val unit = if (width == touchPx()) UNIT_DP * resources.displayMetrics.density else min(width, height) / ROOM
            painter.draw(canvas, motion, width / 2f, h / 2, unit, if (opensLeft) -1 else 1)
        }
        if (motion.moves(now)) postInvalidateOnAnimation()
    }
}
