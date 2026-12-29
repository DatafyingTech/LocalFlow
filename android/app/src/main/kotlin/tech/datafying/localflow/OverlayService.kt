package tech.datafying.localflow

import android.Manifest
import android.animation.TimeInterpolator
import android.animation.ValueAnimator
import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.content.res.Configuration
import android.graphics.PixelFormat
import android.graphics.Point
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.SystemClock
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.provider.Settings as SysSettings
import android.util.Log
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import android.view.WindowInsets
import android.view.WindowManager
import android.widget.Toast
import androidx.annotation.RequiresApi
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import java.util.concurrent.Executors
import kotlin.math.hypot
import kotlin.math.roundToInt

/**
 * Foreground service that owns the floating dot: window, gestures, recording, the API call and
 * handing the text to InsertionService. All state lives on the main thread.
 *
 * Gestures on the compact dot:
 *   hold      -> push-to-talk; release = send (release over [x] = discard)
 *   tap       -> hands-free on; tap the waveform or [check] = send, [x] = discard
 *   drag      -> move; snaps to the nearest edge and remembers
 *   tap while the red mark stays (the recording did not get through) -> send the kept audio again
 *
 * While recording a second window, the pill, lies over the dot. The dot keeps its own small window all
 * the time: a window that changes size and place at once shows a frame where only one of them is done.
 */
class OverlayService : Service(), View.OnTouchListener {

    companion object {
        private const val TAG = "LocalFlow.Overlay"
        const val ACTION_STOP = "tech.datafying.localflow.action.STOP"
        private const val CHANNEL_ID = "localflow_dot"
        private const val NOTIF_ID = 1
        private const val HANDSFREE_MAX_MS = 20L * 60 * 1000
        private const val MIN_AUDIO_MS = 250L
        private const val DONE_MS = 700L
        private const val ERROR_MS = 2500L
        /** Focus hops between fields (and keyboard show/hide) within this window do not blink the dot. */
        private const val HIDE_DEBOUNCE_MS = 350L
        /** Minimum gap between focus-triggered /v1/warm calls (recording start is not limited). */
        private const val FOCUS_WARM_INTERVAL_MS = 60_000L
        /** While recording: keeps the connection, the tunnel and the PC's cleanup model awake. */
        private const val RECORDING_WARM_INTERVAL_MS = 30_000L
        /** How often to ask again while the dot shows that the PC is loading or paused. */
        private const val LOADING_POLL_MS = 3_000L
        private const val PAUSED_POLL_MS = 15_000L
        /** The PC counts as reachable for so long after it said that it is ready. */
        private const val PC_READY_MS = 90_000L
        private const val PC_PATIENCE_MS = 5_000L
        private const val SNAP_MS = 220L
        /** From the first frame of a new window to when Android has really put it on the screen. */
        private const val WINDOW_MS = 50L
        /** For when Android does not tell that a frame is done. */
        private const val FRAME_TIMEOUT_MS = 250L
        /** The second tap of a double tap must not end the hands-free recording that the first one began. */
        private const val DOUBLE_TAP_MS = 600L

        @Volatile
        var isRunning: Boolean = false
            private set

        fun start(context: Context) {
            ContextCompat.startForegroundService(context, Intent(context, OverlayService::class.java))
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, OverlayService::class.java))
        }
    }

    private lateinit var settings: Settings
    private lateinit var wm: WindowManager
    private lateinit var dot: DotView
    private lateinit var lp: WindowManager.LayoutParams
    private lateinit var api: ApiClient
    private lateinit var phone: PhoneSpeech
    /** When the PC last said that it is ready, for [Settings.Where.EITHER]. */
    private var pcReadyAt = -PC_READY_MS
    private val main = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor { r -> Thread(r, "localflow-net") }
    /** For /v1/warm and other small things, so that a dictation never waits behind them. */
    private val side = Executors.newSingleThreadExecutor { r -> Thread(r, "localflow-side") }

    private var recorder: Recorder? = null
    /** The recording that the phone itself writes down while it grows. */
    private var listeningTo: WavBuffer? = null
    private var currentMode: String = ApiClient.MODE_PTT
    private var pendingWav: WavBuffer? = null      // kept when it did not get through, so a tap can retry
    /** Last error toast, re-shown when the user taps the red mark to ask what happened. */
    private var lastErrorMessage: String? = null
    private var pendingMode: String = ApiClient.MODE_PTT
    private var lastResultHandsfree = false
    /** How the previous result was delivered, sent as `last_insert`; null until the first one. */
    private var lastInsert: String? = null
    private var resetJob: Runnable? = null
    /** The recording pill while it is on screen, closing included. */
    private var pill: DotView? = null
    private lateinit var pillLp: WindowManager.LayoutParams
    private var pillOpenedAt = 0L
    /** The pill's window has reached the screen, so what it draws is seen. */
    private var pillShown = false
    /** Goes up whenever the pill opens, closes or goes, so that whatever was under way for it before is void. */
    private var pillTurn = 0
    private var onRight = true                      // the edge the dot rests on
    private var snap: ValueAnimator? = null
    /** What the dot shows while nothing is going on: ready, or that the PC is still loading or paused. */
    private var resting = DotView.State.IDLE
    /** The field the user started to dictate into. */
    @Volatile private var target: InsertionService.Field? = null
    private var toneGen: ToneGenerator? = null
    /** Foreground-service type we are currently running as (0 below Android 10). */
    private var fgType = 0

    // visibility: "show only when typing" (see DotVisibility)
    private var canType = false
    private val hideJob = Runnable { applyVisibility() }
    private val canTypeListener: (Boolean) -> Unit = { v -> main.post { onCanType(v) } }
    private val prefsListener = android.content.SharedPreferences.OnSharedPreferenceChangeListener { _, key ->
        when (key) {
            Settings.KEY_SHOW_ONLY_WHEN_TYPING -> reevaluateVisibility()
            Settings.KEY_WHERE, Settings.KEY_MODEL -> main.post { getReady(force = true) }
        }
    }

    // gesture bookkeeping
    private var downRawX = 0f
    private var downRawY = 0f
    private var startX = 0
    private var startY = 0
    private var moved = false
    private var pttFired = false
    private var overCancel = false                  // the finger is on the X: releasing throws it away
    private var touchSlop = 8f
    private val longPress = Runnable {
        pttFired = true
        startRecording(ApiClient.MODE_PTT)
    }
    private val keepWarm = object : Runnable {
        override fun run() {
            if (recorder == null) return
            warmPc(force = true)
            if (settings.where != Settings.Where.PHONE) main.postDelayed(this, RECORDING_WARM_INTERVAL_MS)
        }
    }
    private val pollPc = Runnable { if (dot.visibility == View.VISIBLE && state == resting) warmPc(force = true) }

    private var ended = false

    private val state: DotView.State get() = dot.motion.state

    // ------------------------------------------------------------------ lifecycle
    override fun onCreate() {
        super.onCreate()
        settings = Settings(this)
        api = ApiClient(settings)
        phone = PhoneEngine.of(this, settings)
        settings.keepWhere()
        wm = getSystemService(Context.WINDOW_SERVICE) as WindowManager
        touchSlop = ViewConfiguration.get(this).scaledTouchSlop.toFloat()

        if (!startInForeground()) {
            // Not a "mic refused" case: Android would not let us be a foreground service at all
            // (started from the background on 12+, say). Staying alive would earn an ANR in ~10 s.
            stopSelf()
            return
        }
        if (!SysSettings.canDrawOverlays(this)) {
            toast("LocalFlow needs “Display over other apps” to show the dot")
            stopSelf()
            return
        }
        addDot()
        isRunning = true

        canType = InsertionService.canType
        InsertionService.canTypeListener = canTypeListener
        // Samsung switches accessibility services off after updates and restarts: say so now
        // rather than when the first dictation lands on the clipboard.
        AccessPrompt.checkOnStart(this)
        settings.addListener(prefsListener)
        reevaluateVisibility()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            settings.showDot = false
            stopSelf()
            return START_NOT_STICKY
        }
        return START_STICKY
    }

    override fun onDestroy() {
        isRunning = false
        if (InsertionService.canTypeListener === canTypeListener) InsertionService.canTypeListener = null
        if (::settings.isInitialized) settings.removeListener(prefsListener)
        snap?.cancel()
        recorder?.discard()
        recorder = null
        removePill()
        if (::dot.isInitialized && dot.isAttachedToWindow) {
            try { wm.removeView(dot) } catch (e: Exception) { Log.w(TAG, "removeView", e) }
        }
        main.removeCallbacksAndMessages(null)
        ended = true
        worker.shutdown()                                      // what is being written down is still finished, see afterTheEnd
        side.shutdownNow()
        if (::phone.isInitialized) phone.close()
        toneGen?.release()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        if (::dot.isInitialized && dot.isAttachedToWindow) place()      // turned, or another screen resolution
    }

    private fun micGranted(): Boolean =
        ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    private fun buildNotification(): Notification {
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channel = NotificationChannel(CHANNEL_ID, getString(R.string.notif_channel), NotificationManager.IMPORTANCE_LOW)
        channel.setShowBadge(false)
        nm.createNotificationChannel(channel)

        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val stop = PendingIntent.getService(
            this, 1, Intent(this, OverlayService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_dot)
            .setContentTitle(getString(R.string.notif_title))
            .setContentText(getString(R.string.notif_text))
            .setContentIntent(open)
            .addAction(0, getString(R.string.notif_stop), stop)
            .setOngoing(true)
            .setSilent(true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .build()
    }

    /**
     * Promote to a foreground service. Android 14+ refuses the MICROPHONE type until RECORD_AUDIO
     * is granted, so without the permission we start as SPECIAL_USE (declared in the manifest)
     * so the dot still appears and can send the user to the permission. [ensureMicType] upgrades
     * later. Returns false only when Android refused to make us a foreground service at all.
     */
    private fun startInForeground(): Boolean {
        val notif = buildNotification()
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) {
            return try {
                startForeground(NOTIF_ID, notif)
                true
            } catch (e: Exception) {
                Log.e(TAG, "startForeground refused", e)
                toast("LocalFlow could not start the dot: ${e.message}")
                false
            }
        }
        val wantMic = Build.VERSION.SDK_INT < Build.VERSION_CODES.UPSIDE_DOWN_CAKE || micGranted()
        if (wantMic && tryForeground(notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)) return true
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            if (!wantMic) Log.i(TAG, "RECORD_AUDIO not granted yet; starting as SPECIAL_USE")
            if (tryForeground(notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)) {
                if (!wantMic) toast("LocalFlow needs the microphone: grant it in the app before dictating")
                return true
            }
        }
        toast("LocalFlow could not start the dot; open the app and try the switch again")
        return false
    }

    @RequiresApi(Build.VERSION_CODES.Q)
    private fun tryForeground(notif: Notification, type: Int): Boolean = try {
        startForeground(NOTIF_ID, notif, type)
        fgType = type
        true
    } catch (e: Exception) {
        // SecurityException (permission for the type missing), ForegroundServiceStartNotAllowed...
        Log.e(TAG, "startForeground(type=$type) refused", e)
        false
    }

    /**
     * Android 14+: we may be running as SPECIAL_USE because the mic permission arrived after the
     * dot did. Re-call startForeground with the MICROPHONE type before recording; the visible
     * overlay window is one of the documented exemptions for that while-in-use upgrade.
     */
    private fun ensureMicType() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.UPSIDE_DOWN_CAKE) return
        if (fgType == ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE) return
        if (!micGranted()) return
        if (!tryForeground(buildNotification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)) {
            // Keep going: the dot is still alive, the recording may still work, and the user
            // gets told rather than nothing happening.
            toast("Android refused microphone access for the dot; try again from the app")
        }
    }

    // ------------------------------------------------------------------ window
    @SuppressLint("ClickableViewAccessibility")
    private fun addDot() {
        dot = DotView(this)
        dot.setOnTouchListener(this)
        dot.setOnClickListener { onTap(DotView.Region.DOT) }     // for TalkBack; a finger is handled in onTouch
        dot.motion.speed = DotView.animationScale(this)
        describe()
        lp = overlayParams(dot.touchPx(), "LocalFlow dot")
        val a = area()
        onRight = settings.dotOnRight ?: (settings.dotX < 0 || settings.dotX + dot.touchPx() / 2 > a.x / 2)
        place(update = false)
        wm.addView(dot, lp)
    }

    private fun overlayParams(width: Int, name: String) = WindowManager.LayoutParams(
        width, dot.touchPx(),
        WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
        WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
        PixelFormat.TRANSLUCENT,
    ).apply {
        gravity = Gravity.TOP or Gravity.START
        title = name
    }

    /** The part of the screen that overlay windows are placed in: without the system bars and the cut-out. */
    private fun area(): Point {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val m = wm.currentWindowMetrics
            val i = m.windowInsets.getInsetsIgnoringVisibility(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
            Point(m.bounds.width() - i.left - i.right, m.bounds.height() - i.top - i.bottom)
        } else {
            @Suppress("DEPRECATION")
            Point().also { wm.defaultDisplay.getSize(it) }
        }
    }

    /** Puts the dot on its edge at the height the user chose, as far as this screen allows. */
    private fun place(update: Boolean = true) {
        val a = area()
        val size = dot.touchPx()
        snap?.cancel()
        lp.width = size
        lp.height = size
        lp.x = if (onRight) a.x - size else 0
        lp.y = (if (settings.dotY < 0) (a.y * 0.6f).toInt() else settings.dotY).coerceIn(0, maxOf(0, a.y - size))
        if (update) updateWindow(dot, lp)
        pill?.let {
            placePill()
            updateWindow(it, pillLp)
        }
    }

    private fun updateWindow(view: View, params: WindowManager.LayoutParams) {
        if (view.isAttachedToWindow) {
            try { wm.updateViewLayout(view, params) } catch (e: Exception) { Log.w(TAG, "updateViewLayout", e) }
        }
    }

    /** After a drag: glide to the nearest edge and remember it. */
    private fun snapToEdge() {
        val a = area()
        val size = dot.touchPx()
        onRight = lp.x + size / 2 >= a.x / 2
        lp.y = lp.y.coerceIn(0, maxOf(0, a.y - size))
        val from = lp.x.coerceIn(0, maxOf(0, a.x - size))
        val to = if (onRight) a.x - size else 0
        settings.dotOnRight = onRight
        settings.dotX = to
        settings.dotY = lp.y
        snap = ValueAnimator.ofFloat(0f, 1f).apply {
            duration = SNAP_MS
            interpolator = TimeInterpolator { DotArt.ease(it) }
            addUpdateListener {
                lp.x = (from + (to - from) * it.animatedValue as Float).roundToInt()
                updateWindow(dot, lp)
            }
            start()
        }
    }

    /** A dot that is touched while it glides is on its edge at once. */
    private fun landOnEdge() {
        snap?.takeIf { it.isRunning }?.end()
    }

    // ------------------------------------------------------------------ the recording pill
    private fun placePill() {
        val p = pill ?: return
        p.opensLeft = onRight
        pillLp.width = p.pillPx()
        pillLp.height = p.touchPx()
        pillLp.x = if (onRight) lp.x + lp.width - pillLp.width else lp.x
        pillLp.y = lp.y
    }

    /**
     * Adds the pill's window, still blank. Android needs a few frames to bring a new window to the screen,
     * so this happens as soon as a finger lands on the dot; when it turns out to be a drag it goes again.
     */
    private fun addPill() {
        val p = DotView(this, motion = dot.motion, asPill = true)
        p.setOnTouchListener(this)
        p.setOnClickListener { onTap(DotView.Region.CONFIRM) }
        pill = p
        pillShown = false
        pillLp = overlayParams(p.pillPx(), "LocalFlow recording")
        landOnEdge()
        placePill()
        try {
            wm.addView(p, pillLp)
        } catch (e: Exception) {
            Log.w(TAG, "could not show the pill", e)             // recording goes on; the dot shows it
            pill = null
            return
        }
        whenDrawn(p, WINDOW_MS) {
            if (pill === p) {
                pillShown = true
                if (!p.blank && recorder != null) unfold(p)
            }
        }
    }

    private fun openPill() {
        landOnEdge()
        dot.motion.speed = DotView.animationScale(this)
        // Holding: letting go where the finger rests always sends. Tapping: the X is on the left and the
        // tick on the right, on either edge of the screen.
        dot.motion.tickAtHome = currentMode == ApiClient.MODE_PTT || onRight
        pillOpenedAt = SystemClock.uptimeMillis()
        pillTurn++
        if (pill == null) addPill()
        val p = pill ?: return
        describe()
        p.blank = false                                          // for now the same picture as the dot
        if (pillShown) unfold(p)
    }

    /** The pill is on the screen: it takes over the shadow and opens; the dot stays until that is seen. */
    private fun unfold(p: DotView) {
        val now = SystemClock.uptimeMillis()
        val turn = pillTurn
        pillOpenedAt = now
        dot.motion.handOver(true, now)
        dot.motion.open(true, now)
        dot.invalidate()
        whenDrawn(p, handMs()) { if (turn == pillTurn) dot.blank = true }
    }

    /** The same way back: close, let the dot draw itself underneath, pass the shadow on, then go. */
    private fun closePill() {
        val p = pill ?: return
        val turn = ++pillTurn
        dot.motion.open(false, SystemClock.uptimeMillis())
        p.invalidate()
        main.postDelayed({
            if (turn == pillTurn) {
                dot.blank = false
                whenDrawn(dot, 0) {
                    if (turn == pillTurn) {
                        dot.motion.handOver(false, SystemClock.uptimeMillis())
                        p.invalidate()
                        whenDrawn(dot, handMs()) { if (turn == pillTurn) removePill() }
                    }
                }
            }
        }, (DotArt.CLOSE_MS * dot.motion.speed).toLong() + 20)
    }

    private fun handMs() = (DotArt.HAND_MS * dot.motion.speed).toLong() + 20

    private fun removePill() {
        val p = pill ?: return
        pill = null
        pillTurn++
        dot.motion.handOver(false, SystemClock.uptimeMillis())
        dot.blank = false
        try { wm.removeView(p) } catch (e: Exception) { Log.w(TAG, "removeView", e) }
    }

    /** The finger has gone and nothing was recorded. */
    private fun dropUnusedPill() {
        if (recorder == null && pill?.blank == true) removePill()
    }

    /** Runs [then] on the main thread, [extraMs] after the next frame of [view] has been handed to the screen. */
    private fun whenDrawn(view: View, extraMs: Long, then: () -> Unit) {
        var done = false
        val once = Runnable {
            if (!done) {
                done = true
                then()
            }
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            view.viewTreeObserver.registerFrameCommitCallback { main.postDelayed(once, extraMs) }
        } else {
            view.postOnAnimation { view.postOnAnimation { main.postDelayed(once, extraMs) } }
        }
        main.postDelayed(once, FRAME_TIMEOUT_MS + extraMs)
        view.invalidate()
    }

    // ------------------------------------------------------------------ visibility
    private fun onCanType(v: Boolean) {
        val gainedFocus = v && !canType
        canType = v
        reevaluateVisibility()
        // A text field just gained focus: the user is likely about to dictate, so have the speech model
        // ready, here or on the PC (rate-limited there; harmless when already loaded).
        if (gainedFocus) getReady(force = false)
    }

    private fun getReady(force: Boolean) {
        if (settings.where != Settings.Where.PC) phone.warm()
        warmPc(force)
        if (settings.where == Settings.Where.PHONE && resting != DotView.State.IDLE) onPcState(ApiClient.PcState.READY)
    }

    // ------------------------------------------------------------------ pre-warm
    private var lastFocusWarmMs = 0L

    /**
     * Fire-and-forget POST /v1/warm on the network thread. [force] skips the 60 s rate limit
     * (used when recording actually starts). Silent when the app is not connected yet.
     */
    private fun warmPc(force: Boolean) {
        if (settings.where == Settings.Where.PHONE || !settings.hasPc) return
        if (!force) {
            val now = SystemClock.elapsedRealtime()
            if (now - lastFocusWarmMs < FOCUS_WARM_INTERVAL_MS) return
            lastFocusWarmMs = now
        }
        if (!::api.isInitialized) return
        side.execute {
            val answer = api.warm()
            main.post { onPcAnswer(answer) }
        }
    }

    private fun onPcAnswer(pc: ApiClient.PcState?) {
        pcReadyAt = if (pc == ApiClient.PcState.READY) SystemClock.elapsedRealtime() else -PC_READY_MS
        when (settings.where) {
            Settings.Where.PC -> pc?.let(::onPcState)
            else -> onPcState(ApiClient.PcState.READY)          // the phone steps in, so there is nothing to wait for
        }
    }

    private fun pcIsReady() = SystemClock.elapsedRealtime() - pcReadyAt < PC_READY_MS

    /** A dot at rest shows whether the PC is still loading or paused, and keeps asking until it is ready. */
    private fun onPcState(pc: ApiClient.PcState) {
        if (!isRunning) return
        val was = resting
        resting = when (pc) {
            ApiClient.PcState.READY -> DotView.State.IDLE
            ApiClient.PcState.LOADING -> DotView.State.LOADING
            ApiClient.PcState.PAUSED -> DotView.State.PAUSED
        }
        if (state == was && resting != was) setState(resting)
        askAgain()
    }

    private fun askAgain() {
        main.removeCallbacks(pollPc)
        when (resting) {
            DotView.State.LOADING -> main.postDelayed(pollPc, LOADING_POLL_MS)
            DotView.State.PAUSED -> main.postDelayed(pollPc, PAUSED_POLL_MS)
            else -> {}
        }
    }

    private fun wantVisible(): Boolean = DotVisibility.decide(
        canType = canType,
        state = state,
        showOnlyWhenTyping = settings.showOnlyWhenTyping,
        serviceEnabled = InsertionService.instance != null,
    )

    /** Show immediately; hide after [HIDE_DEBOUNCE_MS] unless something makes it wanted again. */
    private fun reevaluateVisibility() {
        if (!::dot.isInitialized) return
        if (wantVisible()) {
            main.removeCallbacks(hideJob)
            setDotVisible(true)
        } else if (dot.visibility == View.VISIBLE) {
            main.removeCallbacks(hideJob)
            main.postDelayed(hideJob, HIDE_DEBOUNCE_MS)
        }
    }

    private fun applyVisibility() {
        if (!::dot.isInitialized) return
        setDotVisible(wantVisible())
    }

    /**
     * INVISIBLE (not removing the window) keeps the position and the layout params; the window
     * manager stops routing touches to a window whose root view is not VISIBLE.
     */
    private fun setDotVisible(visible: Boolean) {
        val target = if (visible) View.VISIBLE else View.INVISIBLE
        if (dot.visibility == target) return
        if (!visible) {
            // A finger may be resting on the dot: drop the pending long-press so it cannot start
            // a recording from a dot that is no longer on screen.
            main.removeCallbacks(longPress)
            moved = false
            removePill()
        }
        if (visible) {
            dot.motion.speed = DotView.animationScale(this)
            askAgain()
        }
        dot.visibility = target
    }

    // ------------------------------------------------------------------ gestures
    override fun onTouch(v: View, ev: MotionEvent): Boolean {
        if (dot.visibility != View.VISIBLE) return false   // a hidden dot never intercepts touches
        val now = SystemClock.uptimeMillis()
        when (ev.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                landOnEdge()
                downRawX = ev.rawX
                downRawY = ev.rawY
                startX = lp.x
                startY = lp.y
                moved = false
                pttFired = false
                if (recorder == null && state != DotView.State.PROCESSING) {
                    main.postDelayed(longPress, ViewConfiguration.getLongPressTimeout().toLong())
                    if (pill == null) addPill()
                }
            }
            MotionEvent.ACTION_MOVE -> {
                if (pttFired) {
                    val over = recorder != null && region(ev) == DotView.Region.CANCEL
                    if (over != overCancel) {
                        overCancel = over
                        dot.motion.overCancel(over, now)
                        pill?.invalidate()
                        haptic()
                    }
                    return true
                }
                val dx = ev.rawX - downRawX
                val dy = ev.rawY - downRawY
                if (!moved && recorder == null && hypot(dx, dy) > touchSlop) {
                    moved = true
                    main.removeCallbacks(longPress)
                    removePill()
                }
                if (moved) {
                    lp.x = (startX + dx).toInt()
                    lp.y = (startY + dy).toInt()
                    updateWindow(dot, lp)
                }
            }
            MotionEvent.ACTION_UP -> {
                main.removeCallbacks(longPress)
                when {
                    pttFired -> if (region(ev) == DotView.Region.CANCEL) discard() else stopAndSend()
                    moved -> snapToEdge()
                    state == DotView.State.HANDSFREE && ev.downTime - pillOpenedAt < DOUBLE_TAP_MS -> {}
                    else -> onTap(region(ev))
                }
                dropUnusedPill()
            }
            MotionEvent.ACTION_CANCEL -> {
                main.removeCallbacks(longPress)
                if (pttFired) stopAndSend() else if (moved) snapToEdge()
                dropUnusedPill()
            }
        }
        return true
    }

    /** The control under the finger. */
    private fun region(ev: MotionEvent): DotView.Region {
        if (pill == null || recorder == null) return DotView.Region.DOT
        val at = IntArray(2)
        dot.getLocationOnScreen(at)
        val along = ev.rawX - (at[0] + dot.width / 2f)
        return DotView.regionAt(if (onRight) -along else along, resources.displayMetrics.density, dot.motion.tickAtHome)
    }

    private fun onTap(region: DotView.Region) {
        when (state) {
            DotView.State.IDLE, DotView.State.LOADING, DotView.State.PAUSED, DotView.State.DONE ->
                startRecording(ApiClient.MODE_HANDSFREE)
            DotView.State.HANDSFREE -> if (region == DotView.Region.CANCEL) discard() else stopAndSend()
            DotView.State.ERROR -> {
                val wav = pendingWav
                if (wav != null) {
                    toast("Sending your last recording again…")
                    target = null                            // it goes to the field that is focused now
                    send(wav, pendingMode)
                } else {
                    // The toast that explained the error is long gone by the time anyone looks at the
                    // red mark, so say it again on the tap that asks about it.
                    lastErrorMessage?.let { toast(it) }
                    setState(resting)
                }
            }
            DotView.State.LISTENING, DotView.State.PROCESSING -> {}
        }
    }

    // ------------------------------------------------------------------ recording
    private fun startRecording(mode: String) {
        if (recorder != null) return
        if (!micGranted()) {
            toast("LocalFlow needs the microphone. Opening settings…")
            startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            return
        }
        val where = settings.where
        if (!(where != Settings.Where.PHONE && settings.hasPc) && !(where != Settings.Where.PC && phone.available())) {
            // Nobody to write it down. Do not record; take the user to the card where that is set up.
            fail(getString(if (where == Settings.Where.PC) R.string.no_pc_yet else R.string.no_model_yet))
            startActivity(
                Intent(this, MainActivity::class.java)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    .putExtra(if (where == Settings.Where.PC) MainActivity.EXTRA_SHOW_CONNECTION else MainActivity.EXTRA_SHOW_WHERE, true),
            )
            return
        }
        ensureMicType()
        lateinit var rec: Recorder
        rec = Recorder(
            maxMillis = HANDSFREE_MAX_MS,
            onLevel = { rms -> main.post { if (recorder === rec) hear(rms) } },
            onLimit = { main.post { if (recorder === rec) stopAndSend() } },
            onFail = { midway -> main.post { if (recorder === rec) onMicFailed(midway) } },
        )
        recorder = rec
        rec.start()
        listeningTo?.let(phone::drop)                          // an earlier recording that nobody sent again
        listeningTo = rec.audio.takeIf { where != Settings.Where.PC }?.also(phone::begin)
        currentMode = mode
        overCancel = false
        target = null
        side.execute { target = InsertionService.instance?.focusedField() }
        // Hide the PC's model reload and the opening of the connection behind the user speaking.
        main.removeCallbacks(keepWarm)
        keepWarm.run()
        setState(if (mode == ApiClient.MODE_PTT) DotView.State.LISTENING else DotView.State.HANDSFREE)
        openPill()
        haptic()
        tone(if (mode == ApiClient.MODE_PTT) ToneGenerator.TONE_PROP_BEEP else ToneGenerator.TONE_PROP_BEEP2)
    }

    private fun hear(rms: Float) {
        dot.motion.hear(rms, SystemClock.uptimeMillis())
        // With animations switched off nothing redraws by itself; the waveform still follows the voice.
        if (dot.motion.speed == 0f) (pill ?: dot).invalidate()
    }

    private fun onMicFailed(midway: Boolean) {
        if (midway) {
            toast("The microphone stopped. Sending what it heard so far")
            stopAndSend()
            return
        }
        recorder = null
        forgetListening()
        closePill()
        fail("Microphone is busy or unavailable")
    }

    private fun stopAndSend() {
        val rec = recorder ?: return
        recorder = null
        val wav = rec.stop()
        if (wav.seconds * 1000 < MIN_AUDIO_MS) {
            forgetListening()
            setState(if (pendingWav != null) DotView.State.ERROR else resting)
        } else {
            send(wav, currentMode)
        }
        closePill()
        haptic()
    }

    private fun forgetListening() {
        listeningTo?.let(phone::drop)
        listeningTo = null
    }

    private fun discard() {
        recorder?.discard()
        recorder = null
        forgetListening()
        pendingWav = null
        closePill()
        setState(resting)
        haptic()
        tone(ToneGenerator.TONE_PROP_NACK)
    }

    // ------------------------------------------------------------------ network + insertion
    private fun send(wav: WavBuffer, mode: String) {
        pendingWav = wav
        pendingMode = mode
        val previous = lastInsert
        val where = settings.where
        val askPc = where == Settings.Where.PC || where == Settings.Where.EITHER && settings.hasPc && (pcIsReady() || !phone.available())
        worker.execute {
            try {
                // During a long hands-free speech the user may have gone to another app.
                val field = target.takeIf { mode == ApiClient.MODE_PTT } ?: InsertionService.instance?.focusedField()
                val here = { phone.dictate(wav, field?.pkg, field?.multiline != false) }
                val result = if (!askPc) here() else try {
                    // With the phone as a stand-in nobody waits long for a PC that has gone to sleep.
                    val withinMs = if (where == Settings.Where.EITHER && phone.available()) (PC_PATIENCE_MS + 300 * wav.seconds).toLong() else 0L
                    api.dictate(wav.bytes, mode, field?.pkg, previous, wav.size(), field?.multiline, withinMs)
                } catch (e: ApiClient.ApiException) {
                    if (where != Settings.Where.EITHER || !phone.available()) throw e
                    Log.i(TAG, "the PC did not do it (${e.kind}), so the phone does")
                    main.post { pcReadyAt = -PC_READY_MS }
                    here()
                }
                main.post { onResult(result, mode) }
            } catch (e: ApiClient.ApiException) {
                main.post { onError(e) }
            } catch (e: Exception) {
                Log.e(TAG, "dictate failed", e)
                main.post { onError(ApiClient.ApiException(ApiClient.Kind.SERVER, e.message ?: "Unexpected error")) }
            }
        }
        setState(DotView.State.PROCESSING)
    }

    /** The dot was switched off while this was being written down: nobody types it any more, but it is not lost. */
    private fun afterTheEnd(text: String): Boolean {
        if (!ended) return false
        if (text.isNotEmpty()) {
            copyToClipboard(text)
            toast(getString(R.string.copied_dot_off))
        }
        return true
    }

    private fun onResult(r: ApiClient.Dictation, mode: String) {
        if (afterTheEnd(r.text)) return
        if (r.incomplete) toast(getString(R.string.part_not_understood))
        pendingWav = null
        forgetListening()
        lastErrorMessage = null
        resting = DotView.State.IDLE                 // whatever the PC said before, it works now
        if (r.empty || r.text.isEmpty()) {
            lastInsert = InsertPolicy.WIRE_NONE
            setState(resting)
            return
        }
        val handsfree = mode == ApiClient.MODE_HANDSFREE
        val separate = handsfree && lastResultHandsfree
        lastResultHandsfree = handsfree
        val pressEnter = r.pressEnter && settings.pressEnter

        val svc = InsertionService.instance
        if (svc == null) {
            copyToClipboard(r.text)
            lastInsert = InsertPolicy.Method.CLIPBOARD.wire
            InsertionService.record(
                this, System.currentTimeMillis(), null, InsertPolicy.Method.CLIPBOARD,
                if (InsertionService.isEnabled(this)) "accessibility service on but not running" else "accessibility service off",
            )
            AccessPrompt.show(this, getString(R.string.notif_typing_text_off))
            notTyped(getString(R.string.copied_service_off))
            return
        }
        // The dot goes on showing that it is at work until the text has been seen in the field.
        worker.execute {
            val res = try {
                svc.insert(r.text, separate, pressEnter)
            } catch (e: Exception) {
                Log.e(TAG, "insert failed", e)
                null
            }
            main.post { onInserted(r.text, res) }
        }
    }

    private fun onInserted(text: String, res: InsertionService.Result?) {
        if (afterTheEnd(if (res?.confirmed == true) "" else text)) return
        lastInsert = when {
            res == null -> InsertPolicy.Method.CLIPBOARD.wire
            res.confirmed -> res.method.wire
            else -> InsertPolicy.WIRE_UNCONFIRMED
        }
        if (res == null) copyToClipboard(text)
        if (res == null || res.method == InsertPolicy.Method.CLIPBOARD) {
            notTyped(getString(R.string.copied_not_typed))
            return
        }
        if (!res.confirmed) {                         // most likely it is there, but the tick is a promise
            toast(getString(R.string.copied_unconfirmed))
            setState(resting)
            haptic()
            return
        }
        setState(DotView.State.DONE, DONE_MS)
        haptic()
        tone(ToneGenerator.TONE_PROP_ACK)
    }

    /** The text is only on the clipboard: never the tick, which means that it is in the field. */
    private fun notTyped(message: String) {
        fail(message)
        haptic()
        tone(ToneGenerator.TONE_PROP_NACK)
    }

    private fun onError(e: ApiClient.ApiException) {
        if (ended) return
        Log.w(TAG, "API error ${e.kind} (${e.causeName}): ${e.message}")
        lastInsert = InsertPolicy.WIRE_NONE   // nothing was delivered for this one
        // When sending it again may work, the audio stays until the user taps (retry) or holds (new recording).
        if (!e.retryable) pendingWav = null
        val why = e.message ?: ApiClient.messageFor(e.kind)
        fail(if (pendingWav == null || why.contains("tap to retry")) why else "$why. Tap the dot to retry")
        haptic()
        tone(ToneGenerator.TONE_PROP_NACK)
    }

    /** The red mark and a word about it. It stays for as long as there is a recording to send again. */
    private fun fail(message: String) {
        lastErrorMessage = message
        toast(message)
        setState(DotView.State.ERROR, if (pendingWav == null) ERROR_MS else 0)
    }

    private fun copyToClipboard(text: String) {
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        cm.setPrimaryClip(ClipData.newPlainText("LocalFlow", text))
    }

    // ------------------------------------------------------------------ feedback
    private fun setState(s: DotView.State, autoResetMs: Long = 0) {
        resetJob?.let { main.removeCallbacks(it) }
        resetJob = null
        dot.show(s)
        pill?.invalidate()
        describe()
        reevaluateVisibility()
        if (autoResetMs > 0) {
            val job = Runnable {
                resetJob = null
                // The tick or the red mark has had its time; whatever visibility is pending applies again.
                if (state == s) setState(resting)
            }
            resetJob = job
            main.postDelayed(job, autoResetMs)
        }
    }

    /** What TalkBack says about the dot. */
    private fun describe() {
        val text = getString(
            when (state) {
                DotView.State.LOADING -> R.string.dot_loading
                DotView.State.IDLE -> R.string.dot_ready
                DotView.State.LISTENING -> R.string.dot_listening
                DotView.State.HANDSFREE -> R.string.dot_handsfree
                DotView.State.PROCESSING -> R.string.dot_thinking
                DotView.State.DONE -> R.string.dot_done
                DotView.State.ERROR -> R.string.dot_error
                DotView.State.PAUSED -> R.string.dot_paused
            },
        )
        dot.contentDescription = text
        pill?.contentDescription = text
    }

    private fun haptic() {
        if (!settings.haptics) return
        try {
            val vib: Vibrator = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                (getSystemService(Context.VIBRATOR_MANAGER_SERVICE) as VibratorManager).defaultVibrator
            } else {
                @Suppress("DEPRECATION")
                getSystemService(Context.VIBRATOR_SERVICE) as Vibrator
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                vib.vibrate(VibrationEffect.createPredefined(VibrationEffect.EFFECT_TICK))
            } else {
                vib.vibrate(VibrationEffect.createOneShot(20, VibrationEffect.DEFAULT_AMPLITUDE))
            }
        } catch (e: Exception) {
            Log.d(TAG, "haptic", e)
        }
    }

    private fun tone(type: Int) {
        if (!settings.sounds) return
        try {
            val tg = toneGen ?: ToneGenerator(AudioManager.STREAM_NOTIFICATION, 60).also { toneGen = it }
            tg.startTone(type, 80)
        } catch (e: Exception) {
            Log.d(TAG, "tone", e)
        }
    }

    private fun toast(msg: String) {
        Toast.makeText(applicationContext, msg, Toast.LENGTH_SHORT).show()
    }
}
