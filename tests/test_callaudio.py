"""Segments and timeline of a call, with a loudness detector in place of the real one."""
import pytest

np = pytest.importorskip("numpy")

from localflow import callaudio as ca  # noqa: E402

RATE = ca.RATE
rng = np.random.default_rng(1)


def voice(seconds, level=0.1):
    return rng.normal(0, level, int(seconds * RATE)).astype(np.float32)


def quiet(seconds):
    return np.zeros(int(seconds * RATE), np.float32)


def source(**kw):
    return ca.Source("caller", "s", ca.energy_detector, **kw)


def play(src, audio, t=0.0, packet=160):
    """Feed audio in 10 ms packets with their timestamps."""
    out = []
    for i in range(0, audio.size, packet):
        out += src.add(t + i / RATE, audio[i : i + packet])
    return out


def test_a_pause_closes_a_segment_with_its_preroll():
    segs = play(source(), np.concatenate([quiet(1), voice(2), quiet(1.5)]))
    assert [s.id for s in segs] == ["s-1"]
    assert segs[0].t0 == pytest.approx(0.7, abs=0.05)
    assert segs[0].t1 == pytest.approx(3.0, abs=0.05)
    assert segs[0].audio.dtype == np.int16 and not segs[0].noise


def test_no_packets_after_speech_still_closes_the_segment():
    src = source()
    assert play(src, voice(1.5)) == []
    closed, t = [], 1.5
    while not closed and t < 4:
        t += 0.05
        closed = src.fill_silence(t - 0.2)
    assert len(closed) == 1 and t < 3.2
    before = src._end
    assert src.fill_silence(60) == [] and src._end == before


def test_a_word_too_short_to_open_a_segment_yet_is_found_when_the_sound_stops():
    src = source()
    play(src, voice(0.3))
    assert src.open_segment() is None
    assert src.fill_silence(0.7) == [] and src.open_segment() is not None


def test_a_long_segment_is_cut_at_a_pause_and_loses_no_samples():
    parts = [voice(8), quiet(0.4), voice(9), quiet(0.4), voice(4)]
    audio = np.concatenate(parts)
    src = source()
    segs = play(src, np.concatenate([audio, quiet(1.5)]))
    assert len(segs) == 3
    assert segs[0].t0 + segs[0].audio.size / RATE == pytest.approx(8.2, abs=0.2)
    joined = np.concatenate([s.audio for s in segs])[: audio.size]
    assert np.array_equal(joined, (np.clip(audio, -1, 1) * 32767).astype(np.int16))


def test_the_tail_of_a_cut_segment_is_kept_even_when_it_is_short():
    segs = play(source(), np.concatenate([voice(11.7), quiet(0.2), voice(0.15), quiet(1.5)]))
    assert [s.noise for s in segs] == [False, False]


def test_a_click_is_marked_as_noise():
    segs = play(source(), np.concatenate([quiet(0.5), voice(0.1), quiet(1.5)]))
    assert [s.noise for s in segs] == [True]


def test_a_short_gap_becomes_silence_and_a_long_one_closes():
    src = source()
    play(src, voice(1))
    play(src, voice(1), t=1.5)
    _, t0, audio = src.open_segment()
    assert t0 == 0 and audio.size == pytest.approx(2.5 * RATE, abs=1)
    assert not audio[int(1.01 * RATE) : int(1.49 * RATE)].any()
    closed = play(src, voice(1), t=10)
    assert len(closed) == 1 and closed[0].t1 < 2.7
    assert src.open_segment()[1] == pytest.approx(10, abs=0.05)


@pytest.mark.parametrize("lag", [0.1, 0.35, 0.6, 0.9, 1.1])
def test_audio_that_comes_late_is_kept(lag):
    said = np.concatenate([quiet(1), voice(4), quiet(2), voice(3), quiet(2)])
    src, segs, sent = source(), [], 0
    for i in range(1, 300):
        now = i * 0.05
        due = max(sent, min(said.size, int((now - lag) * RATE) // 160 * 160))
        segs += play(src, said[sent:due], t=sent / RATE)
        sent = due
        segs += src.fill_silence(now - 0.2)
    kept = sum(np.count_nonzero(s.audio) for s in segs)
    assert kept > 0.98 * 7 * RATE
    assert [round(s.t0 + 0.3) for s in segs if not s.noise][-1] == 7 and len(segs) <= 3


def test_a_device_clock_that_runs_ahead_does_not_shift_the_timeline():
    src = source()
    for i in range(6000):  # one minute, 0.5% too many samples
        src.add(i / 100, voice(0.01005, 0.0001))
    assert abs(src._end / RATE - 60) < 0.12


def test_loudness_follows_the_timeline():
    src = source()
    play(src, np.concatenate([quiet(1), voice(1), quiet(1)]), t=5)
    loud = src.loudness(4, 8)
    assert loud.size == 200
    assert (loud[:95] < -3.9).all() and (loud[105:145] > -1.5).all() and (loud[155:] < -3.9).all()
    play(src, voice(1), t=300)
    assert (src.loudness(5, 8) == ca.FLOOR).all()


def test_memory_stays_bounded():
    src = source()
    for minute in range(5):
        play(src, np.concatenate([voice(20), quiet(10)] * 2), t=minute * 60, packet=1600)
    assert sum(p.size for p in src._parts) < 20 * RATE


def test_the_real_detector_ignores_noise():
    pytest.importorskip("onnxruntime")
    detect = ca.load_detector()
    if detect is ca.energy_detector:
        pytest.skip("faster-whisper is not installed")
    probs = detect(voice(1.024, 0.05))
    assert probs.shape == (32,) and (probs < ca.SPEECH_PROB).all()


def test_without_the_detector_file_loudness_is_used(monkeypatch):
    monkeypatch.setattr("importlib.util.find_spec", lambda name: None)
    assert ca.load_detector() is ca.energy_detector
