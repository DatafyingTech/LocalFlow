"""WASAPI capture. CI has no audio device, so what needs one skips itself there."""
import sys
import time

import pytest

np = pytest.importorskip("numpy")

from localflow import wasapi  # noqa: E402

windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows audio")


@pytest.fixture
def mic():
    wasapi.co_init()
    try:
        endpoint = wasapi.default_input()
    except wasapi.WasapiError:
        endpoint = None
    if endpoint is None:
        pytest.skip("no microphone")
    try:
        capture = wasapi.Capture(endpoint.id, loopback=False)
    except wasapi.WasapiError as e:
        pytest.skip(f"the microphone cannot be opened: {e}")
    yield capture
    capture.close()


@windows
def test_an_unknown_device_raises_with_the_windows_error_code():
    wasapi.co_init()
    with pytest.raises(wasapi.WasapiError) as e:
        wasapi.Capture("{0.0.0.00000000}.{00000000-0000-0000-0000-000000000000}", loopback=True)
    assert e.value.hresult & 0x80000000


@windows
def test_the_microphone_delivers_16_khz_audio_on_the_perf_counter_clock(mic):
    start = time.perf_counter_ns() // 100
    packets = []
    while time.perf_counter_ns() // 100 - start < 6_000_000:
        packets += mic.read()
        time.sleep(0.05)
    seconds = sum(x.size for _, _, x in packets) / wasapi.RATE
    assert 0.3 < seconds < 0.9
    assert all(x.dtype == np.float32 for _, _, x in packets)
    assert abs(packets[-1][0] - time.perf_counter_ns() // 100) < 5_000_000


@windows
def test_nothing_is_lost_while_nobody_reads_for_a_moment(mic):
    time.sleep(0.3)
    mic.read()
    start = time.perf_counter()
    time.sleep(1.8)
    kept = sum(x.size for _, _, x in mic.read()) / wasapi.RATE
    assert kept > 0.9 * (time.perf_counter() - start)


@windows
def test_close_can_be_repeated(mic):
    mic.close()
    mic.close()
