"""The call checks of the diagnostic report, without real devices."""
import pytest

np = pytest.importorskip("numpy")

from localflow import doctor, modelfetch, wasapi  # noqa: E402
from localflow.config import DEFAULTS  # noqa: E402


@pytest.fixture
def devices(monkeypatch):
    state = {"outputs": [wasapi.Endpoint("a", "Private Name One"), wasapi.Endpoint("b", "Private Name Two")],
             "mic": wasapi.Endpoint("m", "Private Mic"), "frames": 1600, "opened": [], "closed": 0}

    class Capture:
        def __init__(self, endpoint_id, loopback):
            if state.get("fail") == endpoint_id:
                raise wasapi.WasapiError(0x80070005, "open")
            state["opened"].append((endpoint_id, loopback))
            self.id = endpoint_id

        def read(self):
            return [(0, 0, np.zeros(state["frames"], np.float32))] if self.id == "m" else []

        def close(self):
            state["closed"] += 1

    monkeypatch.setattr(wasapi, "co_init", lambda: None)
    monkeypatch.setattr(wasapi, "outputs", lambda: state["outputs"])
    monkeypatch.setattr(wasapi, "default_input", lambda *a: state["mic"])
    monkeypatch.setattr(wasapi, "Capture", Capture)
    return state


def cfg(speaker=""):
    return {**DEFAULTS, "call": {**DEFAULTS["call"], "speaker": speaker}}


def test_one_output_and_the_microphone_are_opened_and_closed(devices):
    status, text = doctor._c_call_audio(cfg())
    assert status == doctor.OK and "all 2 outputs" in text and "Private" not in text
    assert devices["opened"] == [("a", True), ("m", False)] and devices["closed"] == 2


def test_the_chosen_speaker_is_the_one_tested(devices):
    assert "1 of 2 outputs" in doctor._c_call_audio(cfg("two"))[1]
    assert devices["opened"][0] == ("b", True)
    status, text = doctor._c_call_audio(cfg("unplugged"))
    assert status == doctor.WARN and "matches no output" in text


@pytest.mark.parametrize("change, status, words", [
    ({"outputs": []}, doctor.FAIL, "no active output"),
    ({"mic": None}, doctor.FAIL, "no active microphone"),
    ({"fail": "a"}, doctor.FAIL, "an output"),
    ({"fail": "m"}, doctor.FAIL, "the microphone"),
    ({"frames": 0}, doctor.WARN, "sent nothing"),
])
def test_problems_are_named(devices, change, status, words):
    devices.update(change)
    got, text = doctor._c_call_audio(cfg())
    assert got == status and words in text and "Private" not in text
    assert devices["closed"] == len(devices["opened"])


def test_where_the_live_captions_come_from(nvidia, monkeypatch):
    assert "NVIDIA" in doctor._c_captions(DEFAULTS)[1]
    nvidia(False)
    monkeypatch.setattr(modelfetch, "find", lambda cfg, model: None)
    assert doctor._c_captions(DEFAULTS)[0] == doctor.WARN
    monkeypatch.setattr(modelfetch, "find", lambda cfg, model: "somewhere")
    assert doctor._c_captions(DEFAULTS)[0] == doctor.OK


def test_saved_calls_are_counted_not_named(tmp_path):
    (tmp_path / "2030-01-01 10-00 call.txt").write_text("secret words")
    text = doctor._c_call_folder({"call": {"folder": str(tmp_path)}})[1]
    assert "(1 saved)" in text and "2030" not in text


@pytest.mark.parametrize("notes, own, says", [
    ("auto", True, "written by"), ("auto", False, "not set up"), (False, True, "switched off")])
def test_what_the_report_says_about_notes(monkeypatch, notes, own, says):
    from localflow import notesmodel

    monkeypatch.setattr(notesmodel, "installed", lambda: own)
    monkeypatch.setattr(notesmodel, "_ollama_models", lambda host: [])
    cfg = {**DEFAULTS, "call": {**DEFAULTS["call"], "notes": notes, "technician": "Alex Example"}}
    text = doctor._c_call_notes(cfg)[1]
    assert says in text and "Alex" not in text


def test_notes_are_not_counted_as_transcripts(tmp_path):
    for name in ("a.txt", "a - notes.txt", "b.txt"):
        (tmp_path / name).write_text("x")
    assert "(2 saved)" in doctor._c_call_folder({"call": {"folder": str(tmp_path)}})[1]
