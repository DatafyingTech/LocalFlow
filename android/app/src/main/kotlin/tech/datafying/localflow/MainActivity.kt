package tech.datafying.localflow

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.net.ConnectivityManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings as SysSettings
import android.text.Editable
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.TextWatcher
import android.text.style.ForegroundColorSpan
import android.text.style.RelativeSizeSpan
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.widget.SwitchCompat
import androidx.core.app.ActivityCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.Executors

/** Setup screen: how things are, the dot switch, PC connection, permissions and a few preferences. */
class MainActivity : AppCompatActivity() {

    companion object {
        private const val REQ_MIC = 10
        private const val REQ_NOTIF = 11
        private const val HIGHLIGHT_MS = 2500L
        private const val MAX_WIDTH_DP = 600

        /** Boolean extra: scroll to and highlight the PC-connection card (the dot sends this when nothing is set up). */
        const val EXTRA_SHOW_CONNECTION = "tech.datafying.localflow.extra.SHOW_CONNECTION"
        /** The same for the card with the phone's own speech model. */
        const val EXTRA_SHOW_WHERE = "tech.datafying.localflow.extra.SHOW_WHERE"
        private const val MODEL_POLL_MS = 1000L
    }

    private lateinit var settings: Settings
    private val worker = Executors.newSingleThreadExecutor()

    /** The user flipped "Show the dot" while the microphone was still ungranted; start it once it is. */
    private var dotStartPending = false

    private lateinit var serverUrl: EditText
    private lateinit var token: EditText
    private lateinit var urlHint: TextView
    private lateinit var connectionCard: View
    private lateinit var connectionStatus: TextView
    private lateinit var showDot: SwitchCompat
    private lateinit var showOnlyNote: TextView
    private lateinit var recentInsertions: LinearLayout
    private var pc: SetupStatus.Pc = SetupStatus.Pc.Unknown
    private lateinit var download: ModelDownload
    private var model: ModelDownload.State = ModelDownload.State.Missing
    private val pollModel = Runnable { refreshModel() }
    /** All permissions are granted, but the user wants to see the list. */
    private var showPermissions = false
    /** The same for the address and the token once the PC answers. */
    private var showConnection = false
    /** Refreshes Recent insertions while the screen is open (a dictation into this app's own fields). */
    private val prefsListener = android.content.SharedPreferences.OnSharedPreferenceChangeListener { _, key ->
        if (key == Settings.KEY_RECENT_INSERTIONS) runOnUiThread { refreshInsertions() }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        keepClearOfSystemBars()
        settings = Settings(this)
        download = ModelDownload(applicationContext, settings)
        settings.keepWhere()

        serverUrl = findViewById(R.id.serverUrl)
        token = findViewById(R.id.token)
        connectionStatus = findViewById(R.id.connectionStatus)
        urlHint = findViewById(R.id.urlHint)
        connectionCard = findViewById(R.id.connectionCard)
        showDot = findViewById(R.id.showDot)
        showOnlyNote = findViewById(R.id.showOnlyNote)
        recentInsertions = findViewById(R.id.recentInsertions)

        copyOnHold(connectionStatus)
        serverUrl.setText(settings.serverUrl)
        token.setText(settings.token)
        updateUrlHint(settings.serverUrl)
        serverUrl.addTextChangedListener(afterChange {
            settings.serverUrl = it
            updateUrlHint(it)
            refreshHeadline()
        })
        token.addTextChangedListener(afterChange {
            settings.token = it
            refreshHeadline()
        })

        findViewById<Button>(R.id.pasteSetup).setOnClickListener { pasteSetupLine() }
        findViewById<Button>(R.id.testConnection).setOnClickListener { testConnection() }
        findViewById<Button>(R.id.diagnose).setOnClickListener { diagnose() }

        openButton(R.id.permMic).setOnClickListener { requestMic() }
        openButton(R.id.permOverlay).setOnClickListener {
            open(Intent(SysSettings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
        }
        openButton(R.id.permAccess).setOnClickListener { openAccessibilitySettings() }
        openButton(R.id.permNotif).setOnClickListener { requestNotifications() }
        openButton(R.id.permBattery).setOnClickListener {
            open(Intent(SysSettings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
        }

        findViewById<Button>(R.id.connectionToggle).setOnClickListener {
            showConnection = !showConnection
            foldConnection()
        }
        findViewById<Button>(R.id.permissionsToggle).setOnClickListener {
            showPermissions = !showPermissions
            refreshPermissions()
        }

        setUpWhere()

        showDot.setOnCheckedChangeListener { _, on -> onShowDotToggled(on) }
        // OverlayService listens to the preference and re-evaluates the dot at once.
        bindSwitch(R.id.showOnlyWhenTyping, settings.showOnlyWhenTyping) { settings.showOnlyWhenTyping = it }
        bindSwitch(R.id.pressEnter, settings.pressEnter) { settings.pressEnter = it }
        bindSwitch(R.id.haptics, settings.haptics) { settings.haptics = it }
        bindSwitch(R.id.sounds, settings.sounds) { settings.sounds = it }

        findViewById<Button>(R.id.testTyping).setOnClickListener {
            // Copies nothing: the point is to try the real path in a real app.
            findViewById<TextView>(R.id.testTypingText).visibility = View.VISIBLE
            toast(getString(R.string.test_typing_text))
        }
        findViewById<Button>(R.id.clearInsertions).setOnClickListener {
            settings.recentInsertions = ""
            refreshInsertions()
        }
        settings.addListener(prefsListener)
        fillLegend()

        // Samsung switches accessibility services off after updates and restarts.
        AccessPrompt.checkOnStart(this)

        findViewById<TextView>(R.id.versionText).text =
            "LocalFlow for Android ${BuildConfig.VERSION_NAME} · API contract v1"

        if (intent?.getBooleanExtra(EXTRA_SHOW_CONNECTION, false) == true) highlightConnection()
        if (intent?.getBooleanExtra(EXTRA_SHOW_WHERE, false) == true) highlight(findViewById(R.id.whereCard)) {}
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        if (intent.getBooleanExtra(EXTRA_SHOW_CONNECTION, false)) highlightConnection()
        if (intent.getBooleanExtra(EXTRA_SHOW_WHERE, false)) highlight(findViewById(R.id.whereCard)) {}
    }

    /** Scroll the connection card into view, flash it, and put the caret in the empty field. */
    private fun highlightConnection() {
        showConnection = true
        foldConnection()
        highlight(connectionCard) {
            if (serverUrl.text.isNullOrBlank()) serverUrl.requestFocus() else if (token.text.isNullOrBlank()) token.requestFocus()
        }
    }

    private fun highlight(card: View, then: () -> Unit) = card.post {
        var p = card.parent
        while (p != null && p !is ScrollView) p = p.parent
        (p as? ScrollView)?.smoothScrollTo(0, card.top - p.paddingTop / 2)
        card.foreground = ContextCompat.getDrawable(this, R.drawable.card_highlight)
        card.postDelayed({ card.foreground = null }, HIGHLIGHT_MS)
        then()
    }

    // ------------------------------------------------------------------ who writes it down
    private fun setUpWhere() {
        findViewById<RadioButton>(R.id.modelAccurate).text = getString(R.string.model_accurate, ModelDownload.gigabytes(SpeechModel.ACCURATE.bytes))
        findViewById<RadioButton>(R.id.modelFast).text = getString(R.string.model_fast, ModelDownload.gigabytes(SpeechModel.FAST.bytes))
        findViewById<RadioGroup>(R.id.where).apply {
            check(when (settings.where) {
                Settings.Where.PHONE -> R.id.wherePhone
                Settings.Where.PC -> R.id.wherePc
                Settings.Where.EITHER -> R.id.whereEither
            })
            setOnCheckedChangeListener { _, id ->
                settings.where = when (id) {
                    R.id.wherePhone -> Settings.Where.PHONE
                    R.id.wherePc -> Settings.Where.PC
                    else -> Settings.Where.EITHER
                }
                refreshModel()
                if (settings.where != Settings.Where.PHONE && settings.serverUrl.isNotBlank()) askPc()
            }
        }
        findViewById<RadioGroup>(R.id.model).apply {
            check(if (settings.speechModel == SpeechModel.FAST) R.id.modelFast else R.id.modelAccurate)
            setOnCheckedChangeListener { _, id ->
                settings.speechModel = if (id == R.id.modelFast) SpeechModel.FAST else SpeechModel.ACCURATE
                refreshModel()
            }
        }
        findViewById<Button>(R.id.modelButton).setOnClickListener { onModelButton() }
        findViewById<Button>(R.id.modelDelete).setOnClickListener {
            val which = settings.speechModel
            AlertDialog.Builder(this).setMessage(getString(R.string.model_delete_ask, ModelDownload.gigabytes(which.bytes)))
                .setPositiveButton(R.string.btn_delete_model) { _, _ -> which.delete(this); refreshModel() }
                .setNegativeButton(android.R.string.cancel, null).show()
        }
    }

    private fun onModelButton() {
        val which = settings.speechModel
        if (model is ModelDownload.State.Loading) {
            download.cancel(which)
            refreshModel()
            return
        }
        fun begin(mobileData: Boolean) {
            download.start(which, mobileData)?.let(::toast)
            refreshModel()
        }
        val network = getSystemService(ConnectivityManager::class.java).activeNetwork
        if (network == null || download.onWifi()) {
            begin(false)
            return
        }
        AlertDialog.Builder(this).setTitle(R.string.mobile_title)
            .setMessage(getString(R.string.mobile_text, ModelDownload.gigabytes(which.bytes)))
            .setPositiveButton(R.string.mobile_wait) { _, _ -> begin(false) }
            .setNegativeButton(R.string.mobile_yes) { _, _ -> begin(true) }.show()
    }

    /** Shows how the chosen model stands, and looks again while something is going on. */
    private fun refreshModel() {
        val where = settings.where
        val which = settings.speechModel
        connectionCard.removeCallbacks(pollModel)
        model = download.state(which)
        val now = model
        findViewById<View>(R.id.modelBody).visibility = if (where == Settings.Where.PC) View.GONE else View.VISIBLE
        connectionCard.visibility = if (where == Settings.Where.PHONE) View.GONE else View.VISIBLE
        findViewById<TextView>(R.id.whereNote).setText(when (where) {
            Settings.Where.PHONE -> R.string.where_phone_note
            Settings.Where.PC -> R.string.where_pc_note
            Settings.Where.EITHER -> R.string.where_either_note
        })
        findViewById<TextView>(R.id.modelStatus).text = when (now) {
            is ModelDownload.State.Loading -> getString(
                if (now.waiting) R.string.model_waiting else R.string.model_loading,
                ModelDownload.gigabytes(now.done), ModelDownload.gigabytes(now.total),
            )
            is ModelDownload.State.Failed -> now.message
            ModelDownload.State.Checking -> getString(R.string.model_checking)
            ModelDownload.State.Ready -> getString(R.string.model_ready)
            ModelDownload.State.Missing -> getString(R.string.model_missing_note)
        }
        findViewById<ProgressBar>(R.id.modelProgress).apply {
            visibility = if (now is ModelDownload.State.Loading) View.VISIBLE else View.GONE
            if (now is ModelDownload.State.Loading) progress = (1000 * now.done / maxOf(1, now.total)).toInt()
        }
        findViewById<Button>(R.id.modelButton).apply {
            visibility = if (now == ModelDownload.State.Ready || now == ModelDownload.State.Checking) View.GONE else View.VISIBLE
            setText(if (now is ModelDownload.State.Loading) R.string.btn_cancel_download else R.string.btn_download)
        }
        findViewById<View>(R.id.modelDelete).visibility = if (now == ModelDownload.State.Ready) View.VISIBLE else View.GONE
        if (now is ModelDownload.State.Loading || now == ModelDownload.State.Checking) connectionCard.postDelayed(pollModel, MODEL_POLL_MS)
        refreshHeadline()
    }
    /** The page scrolls under the bars; its first and last lines, and the keyboard, stay clear of them. */
    private fun keepClearOfSystemBars() {
        WindowCompat.setDecorFitsSystemWindows(window, false)
        val night = resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK == Configuration.UI_MODE_NIGHT_YES
        WindowCompat.getInsetsController(window, window.decorView).apply {
            isAppearanceLightStatusBars = !night
            isAppearanceLightNavigationBars = !night
        }
        val scroll = findViewById<ScrollView>(R.id.scroll)
        val scrim = findViewById<View>(R.id.statusBarScrim)
        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.root)) { root, insets ->
            val i = insets.getInsets(
                WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime(),
            )
            val spare = resources.displayMetrics.run { (widthPixels - (MAX_WIDTH_DP * density).toInt()) / 2 }
            scroll.setPadding(maxOf(i.left, spare), i.top, maxOf(i.right, spare), i.bottom)
            scrim.layoutParams = scrim.layoutParams.apply { height = i.top }
            root.requestLayout()
            WindowInsetsCompat.CONSUMED
        }
    }

    /** While the connection works, one line about it is enough. */
    private fun foldConnection() {
        val works = (pc as? SetupStatus.Pc.Answered)?.health?.ready == true && settings.token.isNotBlank()
        findViewById<View>(R.id.connectionBody).visibility = if (works && !showConnection) View.GONE else View.VISIBLE
        findViewById<Button>(R.id.connectionToggle).apply {
            visibility = if (works) View.VISIBLE else View.GONE
            setText(if (showConnection) R.string.btn_hide else R.string.btn_show)
        }
    }

    /** What every mark of the dot means, drawn by the dot itself. */
    private fun fillLegend() {
        val legend = findViewById<LinearLayout>(R.id.legend)
        for ((state, text) in listOf(
            DotView.State.IDLE to R.string.legend_ready,
            DotView.State.LISTENING to R.string.legend_listening,
            DotView.State.HANDSFREE to R.string.legend_handsfree,
            DotView.State.PROCESSING to R.string.legend_thinking,
            DotView.State.DONE to R.string.legend_done,
            DotView.State.ERROR to R.string.legend_error,
            DotView.State.LOADING to R.string.legend_loading,
            DotView.State.PAUSED to R.string.legend_paused,
        )) {
            val row = layoutInflater.inflate(R.layout.row_legend, legend, false)
            row.findViewById<DotView>(R.id.dot).apply {
                motion.speed = 0f
                motion.hear(0.06f, 0)
                show(state)
            }
            row.findViewById<TextView>(R.id.title).setText(text)
            legend.addView(row)
        }
    }

    private fun refreshHeadline() {
        val missing = buildList {
            if (!micGranted()) add("microphone")
            if (!SysSettings.canDrawOverlays(this@MainActivity)) add("display over other apps")
            if (!InsertionService.isEnabled(this@MainActivity)) add("accessibility service")
        }
        val h = SetupStatus.of(settings.hasPc, missing, showDot.isChecked, pc, settings.where, model)
        findViewById<DotView>(R.id.statusDot).apply {
            motion.speed = DotView.animationScale(context)
            show(h.mark)
        }
        findViewById<TextView>(R.id.statusTitle).text = h.title
        findViewById<TextView>(R.id.statusDetail).text = h.detail
    }

    private fun updateUrlHint(url: String) {
        urlHint.visibility = if (url.isBlank()) View.VISIBLE else View.GONE
    }

    override fun onResume() {
        super.onResume()
        refreshPermissions()
        refreshInsertions()
        // The mic prompt was answered on the system page (after two denials Android sends the
        // user there instead of showing a dialog): pick the pending switch up here.
        if (dotStartPending && micGranted()) {
            dotStartPending = false
            settings.showDot = true
        }
        // Keep the switch honest and (re)start the dot once the overlay permission arrives.
        val canShow = settings.showDot && SysSettings.canDrawOverlays(this)
        if (canShow && !OverlayService.isRunning) OverlayService.start(this)
        setDotSwitch(canShow)
        refreshModel()
        if (settings.where != Settings.Where.PHONE && settings.serverUrl.isNotBlank()) askPc()
        refreshHeadline()
    }

    override fun onPause() {
        connectionCard.removeCallbacks(pollModel)
        super.onPause()
    }

    /** Sets the switch without firing [onShowDotToggled]. */
    private fun setDotSwitch(on: Boolean) {
        showDot.setOnCheckedChangeListener(null)
        showDot.isChecked = on
        showDot.setOnCheckedChangeListener { _, checked -> onShowDotToggled(checked) }
    }

    private fun micGranted(): Boolean =
        ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    override fun onDestroy() {
        settings.removeListener(prefsListener)
        worker.shutdownNow()
        super.onDestroy()
    }

    // ------------------------------------------------------------------ connection
    private fun pasteSetupLine() {
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        val text = cm.primaryClip?.getItemAt(0)?.coerceToText(this)?.toString()
        val parsed = Settings.parseSetupLine(text)
        if (parsed == null) {
            toast("Clipboard does not contain a URL|TOKEN line. On the PC: tray icon → Phone setup → Copy.")
            return
        }
        serverUrl.setText(parsed.first)
        token.setText(parsed.second)
        // Echo the host so the user can see the right PC was picked up; never the token.
        val host = Uri.parse(parsed.first).host ?: parsed.first
        toast("Setup line pasted: PC is $host. Testing the connection…")
        testConnection()
    }

    private fun testConnection() {
        settings.serverUrl = serverUrl.text.toString()
        settings.token = token.text.toString()
        showConnection = true                         // do not fold it away under the user's hands
        connectionStatus.text = "Testing ${settings.serverUrl} …"
        askPc()
    }

    /** Asks the PC how it is and shows the answer in the headline and on the connection card. */
    private fun askPc() {
        if (pc !is SetupStatus.Pc.Answered) pc = SetupStatus.Pc.Checking
        refreshHeadline()
        val api = ApiClient(settings)
        worker.execute {
            val answer = try {
                SetupStatus.Pc.Answered(api.health())
            } catch (e: ApiClient.ApiException) {
                SetupStatus.Pc.Failed(
                    when (e.kind) {
                        ApiClient.Kind.NO_DNS -> ApiClient.MSG_NO_DNS
                        ApiClient.Kind.REFUSED -> ApiClient.MSG_REFUSED
                        ApiClient.Kind.UNREACHABLE -> ApiClient.MSG_UNREACHABLE
                        ApiClient.Kind.NETWORK -> "${ApiClient.MSG_NETWORK}. Is Tailscale on (phone and PC), and is phone access enabled in the PC tray?"
                        ApiClient.Kind.BAD_URL -> e.message ?: ApiClient.MSG_URL_MALFORMED   // blank vs malformed
                        else -> "Error: ${e.message}"
                    },
                )
            } catch (e: Exception) {
                SetupStatus.Pc.Failed("Error: ${e.message}")
            }
            runOnUiThread {
                if (isFinishing) return@runOnUiThread
                pc = answer
                connectionStatus.text = when (answer) {
                    is SetupStatus.Pc.Answered -> SetupStatus.describe(answer.health, settings.token.isNotBlank())
                    is SetupStatus.Pc.Failed -> answer.message
                    else -> ""
                }
                foldConnection()
                refreshHeadline()
            }
        }
    }

    /**
     * "It says PC not reachable" is three different problems with three different fixes, and the
     * toast the dot shows is gone in two seconds. This runs the same health call and writes down
     * which of the three it was, plus the raw exception class, so it can go into a bug report.
     */
    private fun diagnose() {
        settings.serverUrl = serverUrl.text.toString()
        settings.token = token.text.toString()
        connectionStatus.text = getString(R.string.diagnose_running)
        val api = ApiClient(settings)
        worker.execute {
            val msg = try {
                val h = api.health()
                "Reachable. LocalFlow ${h.version} on the PC, " +
                    (if (h.ready) "ready" else "not ready yet") +
                    (if (h.llmOk) ", cleanup LLM up" else ", cleanup LLM down (rules-only)") +
                    "\nNothing to diagnose: the network path is fine."
            } catch (e: ApiClient.ApiException) {
                val verdict = when (e.kind) {
                    ApiClient.Kind.NO_DNS -> "Name does not resolve → ${ApiClient.MSG_NO_DNS}"
                    ApiClient.Kind.REFUSED -> "Connection refused → ${ApiClient.MSG_REFUSED}"
                    ApiClient.Kind.UNREACHABLE -> "No answer / no route → ${ApiClient.MSG_UNREACHABLE}"
                    ApiClient.Kind.BAD_URL -> "Address problem → ${e.message}"
                    else -> "${e.kind}: ${e.message}"
                }
                val cause = if (e.causeName.isNotBlank()) e.causeName else e.javaClass.simpleName
                "$verdict\n\nkind=${e.kind}  exception=$cause" +
                    (if (e.status != 0) "  http=${e.status}" else "")
            } catch (e: Exception) {
                "Unexpected: ${e.javaClass.simpleName}: ${e.message}"
            }
            runOnUiThread { if (!isFinishing) connectionStatus.text = msg }
        }
    }

    // ------------------------------------------------------------------ permissions
    private fun refreshPermissions() {
        val mic = micGranted()
        val overlay = SysSettings.canDrawOverlays(this)
        val access = InsertionService.isEnabled(this)
        val notif = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
        } else {
            NotificationManagerCompat.from(this).areNotificationsEnabled()
        }
        val battery = (getSystemService(Context.POWER_SERVICE) as PowerManager).isIgnoringBatteryOptimizations(packageName)

        setPerm(R.id.permMic, mic, "Microphone", "Records your voice")
        setPerm(R.id.permOverlay, overlay, "Display over other apps", "Shows the dot")
        setPerm(R.id.permAccess, access, "Accessibility service", "Types the text into the focused field")
        setPerm(R.id.permNotif, notif, "Notifications", "Keeps the dot alive in the background")
        setPerm(R.id.permBattery, battery, "Battery: unrestricted", "Stops Android killing the dot")

        // Five ticks say nothing new every day: once all is granted the list folds away.
        val all = mic && overlay && access && notif && battery
        findViewById<View>(R.id.permissionRows).visibility = if (all && !showPermissions) View.GONE else View.VISIBLE
        findViewById<TextView>(R.id.permissionsSummary).setText(if (all) R.string.permissions_all else R.string.permissions_help)
        findViewById<Button>(R.id.permissionsToggle).apply {
            visibility = if (all) View.VISIBLE else View.GONE
            setText(if (showPermissions) R.string.btn_hide else R.string.btn_show)
        }

        // Without the accessibility service the app cannot tell when typing is possible.
        showOnlyNote.visibility = if (access) View.GONE else View.VISIBLE
    }

    /** The app, then "14:02:31 · commit" and, on a fallback, the short reason underneath. */
    private fun refreshInsertions() {
        val entries = InsertLog.parse(settings.recentInsertions)
        findViewById<View>(R.id.recentEmpty).visibility = if (entries.isEmpty()) View.VISIBLE else View.GONE
        findViewById<View>(R.id.clearInsertions).visibility = if (entries.isEmpty()) View.GONE else View.VISIBLE
        recentInsertions.removeAllViews()
        val fmt = SimpleDateFormat("HH:mm:ss", Locale.getDefault())
        val soft = ContextCompat.getColor(this, R.color.text_soft)
        for (e in entries) {
            val row = layoutInflater.inflate(R.layout.row_insertion, recentInsertions, false)
            val typed = e.outcome != InsertPolicy.Method.CLIPBOARD.wire
            row.findViewById<ImageView>(R.id.mark).apply {
                setImageResource(if (typed) R.drawable.ic_ok else R.drawable.ic_missed)
                contentDescription = getString(if (typed) R.string.insertion_typed else R.string.insertion_copied)
            }
            row.findViewById<TextView>(R.id.title).text = SpannableStringBuilder(e.pkg.ifBlank { "?" }).apply {
                val from = length
                append("\n${fmt.format(Date(e.timeMs))} · ${e.outcome}")
                if (e.reason.isNotBlank()) append("\n${e.reason}")
                setSpan(ForegroundColorSpan(soft), from, length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                setSpan(RelativeSizeSpan(0.87f), from, length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            }
            copyOnHold(row.findViewById(R.id.title))
            recentInsertions.addView(row)
        }
    }

    /** For bug reports. (Selectable text would scroll the page to itself whenever the layout changes.) */
    private fun copyOnHold(view: TextView) = view.setOnLongClickListener {
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        cm.setPrimaryClip(ClipData.newPlainText("LocalFlow", view.text.toString()))
        toast(getString(R.string.copied))
        true
    }

    private fun openButton(row: Int): Button = findViewById<View>(row).findViewById(R.id.open)

    private fun setPerm(id: Int, ok: Boolean, name: String, why: String) {
        val row = findViewById<View>(id)
        row.findViewById<ImageView>(R.id.mark).apply {
            setImageResource(if (ok) R.drawable.ic_ok else R.drawable.ic_todo)
            contentDescription = getString(if (ok) R.string.permission_granted else R.string.permission_missing)
        }
        row.findViewById<TextView>(R.id.title).text = name
        row.findViewById<TextView>(R.id.detail).text = why
        openButton(id).apply {
            visibility = if (ok) View.GONE else View.VISIBLE
            contentDescription = "${getString(R.string.btn_open)}: $name"
        }
    }

    private fun requestMic() {
        if (ActivityCompat.shouldShowRequestPermissionRationale(this, Manifest.permission.RECORD_AUDIO) ||
            !settings.micAsked
        ) {
            settings.micAsked = true
            ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.RECORD_AUDIO), REQ_MIC)
        } else {
            // Denied twice: only the system page can flip it now.
            openAppDetails()
        }
    }

    private fun requestNotifications() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), REQ_NOTIF)
        } else {
            open(Intent(SysSettings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(SysSettings.EXTRA_APP_PACKAGE, packageName))
        }
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        refreshPermissions()
        refreshHeadline()
        if (requestCode == REQ_NOTIF && grantResults.firstOrNull() == PackageManager.PERMISSION_DENIED) {
            open(Intent(SysSettings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(SysSettings.EXTRA_APP_PACKAGE, packageName))
        }
        if (requestCode == REQ_MIC && dotStartPending) {
            dotStartPending = false
            if (grantResults.firstOrNull() == PackageManager.PERMISSION_GRANTED) {
                // Now the service can start straight away as a MICROPHONE foreground service.
                settings.showDot = true
                setDotSwitch(true)
                OverlayService.start(this)
            } else {
                settings.showDot = false
                setDotSwitch(false)
                toast("The dot needs the microphone to record. Allow it (Permissions → Microphone), then switch the dot on again.")
            }
        }
    }

    private fun openAccessibilitySettings() {
        // Some OEM builds honour the fragment-args hint and land on our service directly;
        // everyone else gets the Accessibility list, where LocalFlow is under Installed apps.
        val component = "$packageName/${InsertionService::class.java.name}"
        val intent = Intent(SysSettings.ACTION_ACCESSIBILITY_SETTINGS)
        val args = Bundle().apply { putString(":settings:fragment_args_key", component) }
        intent.putExtra(":settings:fragment_args_key", component)
        intent.putExtra(":settings:show_fragment_args", args)
        toast("Find LocalFlow under Installed apps and switch it on")
        open(intent)
    }

    private fun openAppDetails() {
        open(Intent(SysSettings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName")))
    }

    private fun open(intent: Intent) {
        try {
            startActivity(intent)
        } catch (e: Exception) {
            toast("This phone has no page for that; look for it under Settings → Apps → LocalFlow")
        }
    }

    // ------------------------------------------------------------------ dot + switches
    private fun onShowDotToggled(on: Boolean) {
        if (on) {
            if (!SysSettings.canDrawOverlays(this)) {
                toast("Allow “Display over other apps” first")
                showDot.isChecked = false
                open(Intent(SysSettings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
                return
            }
            if (!micGranted()) {
                // Android 14+ refuses a microphone foreground service until RECORD_AUDIO is
                // granted, so ask first and start from onRequestPermissionsResult / onResume.
                dotStartPending = true
                setDotSwitch(false)
                toast("Allow the microphone first; the dot starts as soon as it is granted")
                requestMic()
                return
            }
            settings.showDot = true
            OverlayService.start(this)
        } else {
            settings.showDot = false
            OverlayService.stop(this)
        }
        refreshHeadline()
    }

    private fun bindSwitch(id: Int, initial: Boolean, onChange: (Boolean) -> Unit) {
        findViewById<SwitchCompat>(id).apply {
            isChecked = initial
            setOnCheckedChangeListener { _, on -> onChange(on) }
        }
    }

    private fun afterChange(fn: (String) -> Unit) = object : TextWatcher {
        override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
        override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {}
        override fun afterTextChanged(s: Editable?) = fn(s?.toString() ?: "")
    }

    private fun toast(msg: String) = Toast.makeText(this, msg, Toast.LENGTH_LONG).show()
}
