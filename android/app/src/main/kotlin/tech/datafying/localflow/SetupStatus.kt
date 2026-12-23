package tech.datafying.localflow

/** The headline of the setup screen: the one thing that is worth knowing now. Pure, so it can be tested. */
object SetupStatus {

    sealed interface Pc {
        data object Unknown : Pc
        data object Checking : Pc
        data class Answered(val health: ApiClient.Health) : Pc
        data class Failed(val message: String) : Pc
    }

    data class Headline(val mark: DotView.State, val title: String, val detail: String)

    /** [missing]: names of the permissions that dictating cannot do without and that are not granted. */
    fun of(connected: Boolean, missing: List<String>, dotOn: Boolean, pc: Pc): Headline = when {
        !connected -> Headline(DotView.State.IDLE, "Connect your PC", "Paste the setup line from LocalFlow on your PC")
        missing.isNotEmpty() -> Headline(
            DotView.State.IDLE,
            if (missing.size == 1) "One permission to go" else "${missing.size} permissions to go",
            "Still needed: " + missing.joinToString(", "),
        )
        pc is Pc.Failed -> Headline(DotView.State.ERROR, "Not connected", pc.message)
        pc is Pc.Checking -> Headline(DotView.State.LOADING, "Connecting", "Looking for your PC")
        pc is Pc.Answered && pc.health.error.isNotBlank() -> Headline(DotView.State.ERROR, "The PC has a problem", pc.health.error)
        pc is Pc.Answered && !pc.health.ready ->
            Headline(DotView.State.LOADING, "Almost there", "The PC is warming up, or paused from its tray menu")
        !dotOn -> Headline(DotView.State.PAUSED, "The dot is off", "Switch it on to dictate into any app")
        else -> Headline(DotView.State.IDLE, "Ready", "Tap into a text field and the dot appears")
    }

    /** One line about the PC, for the connection card. */
    fun describe(h: ApiClient.Health, hasToken: Boolean): String = buildString {
        append("Connected: LocalFlow ").append(h.version)
        append(" · ").append(h.engine)
        append(if (h.gpu) " on GPU" else " on CPU")
        if (h.llm.isNotBlank()) append(" · ").append(h.llm).append(if (h.llmOk) "" else " (LLM down)")
        append(
            when {
                h.ready -> " · ready"
                h.error.isNotBlank() -> "\n" + h.error
                else -> " · PC is warming up, try again in a minute"
            },
        )
        if (!hasToken) append("\nNo token yet: dictation will get 401 until you paste one.")
    }
}
