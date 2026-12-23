package tech.datafying.localflow

import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min

/**
 * What the dot is doing at a given moment: which mark it shows, how far that mark has melted out of the
 * previous one, how far the pill is open and how loud the voice is. One of these is shared by the dot and
 * its pill, so both always show the same moment. Times are uptime milliseconds.
 *
 * [speed] is the system's animation scale: 0 means nothing moves by itself and every change is immediate.
 */
class DotMotion(var speed: Float = 1f) {

    var state = DotView.State.IDLE
        private set
    private var since = 0L

    /** The open pill has its tick where the dot was and the X at the far end; false: the other way round. */
    var tickAtHome = true

    // The mark that is melting away, as it looked when the state changed.
    private val fromStrokes = FloatArray(DotArt.STROKES * DotArt.FIELDS)
    private var fromColour = 0
    private var fromPlate = 0f
    private var fromTrack = 0f
    private var melting = false

    private var openTo = 0f
    private var openFrom = 0f
    private var openAt = 0L

    private var cancelTo = 0f
    private var cancelFrom = 0f
    private var cancelAt = 0L

    private var handTo = 0f
    private var handFrom = 0f
    private var handAt = 0L

    private var target = 0f                       // loudness of the last sample
    private val wave = FloatArray(DotArt.STROKES) // oldest first
    private var barAt = 0L
    private var levelAt = 0L

    // ---------------------------------------------------------------- the picture, filled in by [at]
    val strokes = FloatArray(DotArt.STROKES * DotArt.FIELDS)
    var colour = 0
        private set
    var plate = 0f
        private set
    var track = 0f
        private set
    var bloom = 0f
        private set
    var open = 0f
        private set
    /** How far the X is lit by a finger that would throw the recording away. */
    var cancel = 0f
        private set
    /**
     * How much of the shadow is the pill's; the dot has the rest. Where the two windows lie over each
     * other their surfaces look the same, but two shadows would be darker than one.
     */
    var hand = 0f
        private set
    /** Loudness on show: up at once, down slowly, like the needle of a level meter. */
    var level = 0f
        private set

    fun go(next: DotView.State, now: Long) {
        if (next == state) return
        at(now)
        strokes.copyInto(fromStrokes)
        fromColour = colour
        fromPlate = plate
        fromTrack = track
        melting = true
        state = next
        since = now
        if (next != DotView.State.LISTENING && next != DotView.State.HANDSFREE) target = 0f
    }

    fun open(yes: Boolean, now: Long) {
        val to = if (yes) 1f else 0f
        if (to == openTo) return
        openFrom = openAt(now)
        openTo = to
        openAt = now
        if (yes) {
            wave.fill(0f)
            target = 0f
            level = 0f
            barAt = now
        } else {
            overCancel(false, now)
        }
    }

    fun overCancel(yes: Boolean, now: Long) {
        val to = if (yes) 1f else 0f
        if (to == cancelTo) return
        cancelFrom = cancelAt(now)
        cancelTo = to
        cancelAt = now
    }

    fun handOver(toPill: Boolean, now: Long) {
        val to = if (toPill) 1f else 0f
        if (to == handTo) return
        handFrom = handAt(now)
        handTo = to
        handAt = now
    }

    /** One microphone level (RMS, 0..1). */
    fun hear(rms: Float, now: Long) {
        target = DotArt.loudness(rms)
        if (speed == 0f) {
            level = target
            if (now - barAt >= DotArt.BAR_MS) shift(now)
            wave[wave.size - 1] = max(wave[wave.size - 1], level)
        }
    }

    private fun shift(at: Long) {
        System.arraycopy(wave, 1, wave, 0, wave.size - 1)
        wave[wave.size - 1] = 0f
        barAt = at
    }

    private fun part(from: Long, ms: Float, now: Long): Float =
        if (speed == 0f) 1f else ((now - from) / (ms * speed)).coerceIn(0f, 1f)

    private fun openAt(now: Long) =
        DotArt.mix(openFrom, openTo, DotArt.ease(part(openAt, if (openTo > 0) DotArt.OPEN_MS else DotArt.CLOSE_MS, now)))

    private fun cancelAt(now: Long) = DotArt.mix(cancelFrom, cancelTo, part(cancelAt, DotArt.LIGHT_MS, now))

    private fun handAt(now: Long) = DotArt.mix(handFrom, handTo, part(handAt, DotArt.HAND_MS, now))

    private val voice get() = state == DotView.State.LISTENING || state == DotView.State.HANDSFREE

    /** False once the picture stays as it is: a dot that does not move costs nothing. */
    fun moves(now: Long): Boolean {
        if (speed == 0f) return false
        if (part(openAt, DotArt.OPEN_MS, now) < 1 || part(cancelAt, DotArt.LIGHT_MS, now) < 1 ||
            part(handAt, DotArt.HAND_MS, now) < 1
        ) return true
        return when (state) {
            DotView.State.LOADING, DotView.State.LISTENING, DotView.State.HANDSFREE, DotView.State.PROCESSING -> true
            DotView.State.DONE -> now - since < DotArt.FLASH_MS + 50
            DotView.State.ERROR -> now - since < DotArt.ALERT_MS + 50
            DotView.State.IDLE, DotView.State.PAUSED -> melting && part(since, DotArt.MORPH_MS, now) < 1
        }
    }

    /** Works out the picture for the moment [now]. */
    fun at(now: Long) {
        val still = speed == 0f
        val t = max(0L, now - since)
        open = openAt(now)
        cancel = cancelAt(now)
        hand = handAt(now)
        if (!still) {
            val step = min(100L, max(0L, now - levelAt)) / 1000f
            level += (target - level) * min(1f, step * if (target > level) 30 else 9)
            levelAt = now
            if (now - barAt > DotArt.BAR_MS * wave.size) {
                wave.fill(0f)
                barAt = now
            }
            while (now - barAt >= DotArt.BAR_MS) shift(barAt + DotArt.BAR_MS.toLong())
            if (voice) wave[wave.size - 1] = max(wave[wave.size - 1], level)
        }
        val moved = if (still) 0.5f else ((now - barAt) / DotArt.BAR_MS).coerceIn(0f, 1f)

        DotArt.mark(strokes, state, t / 1000f, level, open, wave, moved, still)
        colour = DotArt.colour(state)
        plate = if (state == DotView.State.HANDSFREE) 1f else 0f
        track = if (state == DotView.State.LOADING) 1f else 0f

        val p = part(since, DotArt.MORPH_MS, now)
        if (p >= 1) melting = false
        if (melting) {
            val k = 1 - (1 - p) * (1 - p) * (1 - p)
            for (i in strokes.indices) {
                val a = fromStrokes[i]
                val b = strokes[i]
                // Strokes get thin at once and thick only at the end, so they never clump on the way.
                val thick = i % DotArt.FIELDS >= 4
                strokes[i] = DotArt.mix(a, b, if (!thick) k else if (b > a) k * k * k else 1 - (1 - k) * (1 - k) * (1 - k))
            }
            colour = DotArt.mixColour(fromColour, colour, k)
            plate = fromPlate * (1 - k) * (1 - k) + plate * k
            track = fromTrack * (1 - k) + track * k
        }

        bloom = when {
            voice -> 0.2f + 0.22f * level
            state == DotView.State.PAUSED -> 0f
            else -> 0.32f
        }
        if (!still && state == DotView.State.DONE && t < DotArt.FLASH_MS) {
            val flash = (1 - t / DotArt.FLASH_MS).let { it * it }
            colour = DotArt.mixColour(colour, -1, 0.6f * flash)
            bloom += 0.4f * flash
        }
        if (!still && state == DotView.State.ERROR && t < DotArt.ALERT_MS) {
            bloom += 0.4f * (0.5f - 0.5f * cos(4 * PI.toFloat() * t / DotArt.ALERT_MS))
        }
    }
}
