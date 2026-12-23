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
}
