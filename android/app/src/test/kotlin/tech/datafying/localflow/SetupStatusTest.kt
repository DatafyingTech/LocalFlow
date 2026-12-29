package tech.datafying.localflow

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import tech.datafying.localflow.DotView.State
import tech.datafying.localflow.SetupStatus.Pc

class SetupStatusTest {
    private val well = ApiClient.Health(true, "0.5.1", "parakeet", true, "gemma3:4b", true, true)

    private fun of(connected: Boolean = true, missing: List<String> = emptyList(), dotOn: Boolean = true, pc: Pc = Pc.Answered(well)) =
        SetupStatus.of(connected, missing, dotOn, pc)

    @Test
    fun `says the first thing that is in the way`() {
        assertEquals("Connect your PC", of(connected = false, missing = listOf("microphone")).title)
        assertEquals("One permission to go", of(missing = listOf("microphone"), pc = Pc.Failed("x")).title)
        assertEquals("2 permissions to go", of(missing = listOf("microphone", "accessibility service")).title)
        assertEquals("Not connected", of(pc = Pc.Failed("x")).title)
        assertEquals("The dot is off", of(dotOn = false).title)
        assertEquals("Ready", of().title)
    }

    @Test
    fun `a PC that will not become ready by itself says why`() {
        assertEquals(State.LOADING, of(pc = Pc.Answered(well.copy(ready = false))).mark)
        val broken = well.copy(ready = false, error = "The disk is full")
        assertEquals(State.ERROR, of(pc = Pc.Answered(broken)).mark)
        assertTrue(SetupStatus.describe(broken, true).endsWith("\nThe disk is full"))
    }

    @Test
    fun `describes the PC in one line`() {
        assertEquals("Connected: LocalFlow 0.5.1 · parakeet on GPU · gemma3:4b · ready", SetupStatus.describe(well, true))
        assertTrue(SetupStatus.describe(well, false).contains("401"))
    }

    private fun phone(model: ModelDownload.State, missing: List<String> = emptyList(), dotOn: Boolean = true) =
        SetupStatus.of(false, missing, dotOn, Pc.Unknown, Settings.Where.PHONE, model)

    @Test
    fun `on the phone alone it is about the speech model and never about a PC`() {
        assertEquals("Download the speech model", phone(ModelDownload.State.Missing, listOf("microphone")).title)
        assertTrue(phone(ModelDownload.State.Loading(250, 1000, false)).detail.startsWith("25 %"))
        assertEquals("Waiting for Wi-Fi", phone(ModelDownload.State.Loading(250, 1000, true)).title)
        assertEquals(State.ERROR, phone(ModelDownload.State.Failed("No room")).mark)
        assertEquals("One permission to go", phone(ModelDownload.State.Ready, listOf("microphone")).title)
        assertEquals("The dot is off", phone(ModelDownload.State.Ready, dotOn = false).title)
        assertEquals("Ready", phone(ModelDownload.State.Ready).title)
    }

    @Test
    fun `with both a PC that is away is no problem`() {
        assertEquals("Ready", SetupStatus.of(true, emptyList(), true, Pc.Failed("x"), Settings.Where.EITHER, ModelDownload.State.Ready).title)
        assertEquals("Not connected", SetupStatus.of(true, emptyList(), true, Pc.Failed("x"), Settings.Where.EITHER, ModelDownload.State.Missing).title)
    }
}
