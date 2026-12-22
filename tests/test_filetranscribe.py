"""File transcription: decoding, cutting, saving and error reporting, with a stand-in engine."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from localflow import filetranscribe as ft  # noqa: E402

SAMPLE = Path(__file__).with_name("sample_tts.wav")


class FakeEngine:
    def __init__(self):
        self.sizes: list[int] = []

    def transcribe(self, audio):
        assert audio.dtype == np.float32 and audio.ndim == 1
        self.sizes.append(audio.size)
        return f"piece {len(self.sizes)}"


def make_media(path: Path, seconds: float, codec: str, rate: int = 44100, layout: str = "stereo",
               amplitude: float = 0.3) -> Path:
    av = pytest.importorskip("av")
    with av.open(str(path), "w") as out:
        stream = out.add_stream(codec, rate=rate, layout=layout)
        if not codec.startswith(("pcm", "flac")):
            stream.bit_rate = 128000
        t = np.arange(int(seconds * rate)) / rate
        mono = (amplitude * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
        channels = 2 if layout == "stereo" else 1
        for i in range(0, mono.size, 1024):
            part = np.tile(mono[i : i + 1024], (channels, 1))
            frame = av.AudioFrame.from_ndarray(part, format="fltp", layout=layout)
            frame.sample_rate = rate
            frame.pts = i
            out.mux(stream.encode(frame))
        out.mux(stream.encode(None))
    return path


def run_fake(path: Path):
    engine = FakeEngine()
    seen: list[float] = []
    text, warning = ft.transcribe(path, lambda: engine, seen.append)
    return text, warning, engine, seen


# ---------------------------------------------------------------- cutting
def test_pieces_lose_and_repeat_nothing():
    audio = np.random.default_rng(0).standard_normal(int(95.3 * ft.RATE)).astype(np.float32)
    out = list(ft.pieces(audio[i : i + 1000] for i in range(0, audio.size, 1000)))
    assert np.array_equal(np.concatenate(out), audio)
    assert len(out) > 3
    assert all(p.size <= (ft.MAX_PIECE_S + ft.MIN_TAIL_S) * ft.RATE for p in out)


@pytest.mark.parametrize("seconds", [30.2, 30.9, 31.1, 50.5, 61.0])
def test_no_tiny_last_piece(seconds):
    audio = np.full(int(seconds * ft.RATE), 0.1, dtype=np.float32)
    audio[-ft.RATE // 2 :] = 0.001  # a quiet ending is the most tempting place to cut
    out = list(ft.pieces(audio[i : i + 1024] for i in range(0, audio.size, 1024)))
    assert sum(p.size for p in out) == audio.size
    assert out[-1].size >= ft.MIN_TAIL_S * ft.RATE


def test_pieces_of_nothing_is_nothing():
    assert list(ft.pieces([])) == []


# ---------------------------------------------------------------- decoding
@pytest.mark.parametrize("name, codec", [("a.mp4", "aac"), ("a.mkv", "aac"), ("a.flac", "flac"), ("a.wav", "pcm_s16le")])
def test_decodes_to_16k_mono(tmp_path, name, codec):
    path = make_media(tmp_path / name, 3.0, codec)
    audio = np.concatenate(list(ft.decode(path)))
    assert audio.dtype == np.float32
    assert audio.size / ft.RATE == pytest.approx(3.0, abs=0.1)
    assert 0.2 < np.abs(audio).max() < 0.5


def test_long_file_is_streamed_in_pieces(tmp_path):
    path = make_media(tmp_path / "long.flac", 70.0, "flac", rate=16000, layout="mono")
    text, warning, engine, seen = run_fake(path)
    assert text == "piece 1\n\npiece 2\n\npiece 3\n"
    assert warning == ""
    assert sum(engine.sizes) == 70 * ft.RATE
    assert seen[-1] == pytest.approx(70.0)


def test_damaged_middle_is_skipped(tmp_path):
    path = make_media(tmp_path / "bad.mp4", 10.0, "aac")
    data = bytearray(path.read_bytes())
    start = data.index(b"mdat") + 2000
    data[start : start + 4000] = b"\xff" * 4000
    path.write_bytes(data)
    text, warning, _engine, seen = run_fake(path)
    assert text.startswith("piece 1")
    assert seen[-1] > 5
    assert warning == ""  # a fraction of a second is not worth a warning


@pytest.mark.parametrize("name, codec", [("a.mp3", "libmp3lame"), ("a.mkv", "aac"), ("a.flac", "flac"), ("a.aiff", "pcm_s16be")])
def test_a_file_cut_short_is_reported(tmp_path, name, codec):
    path = make_media(tmp_path / name, 30.0, codec)
    assert run_fake(path)[1] == ""
    data = path.read_bytes()
    path.write_bytes(data[: len(data) // 2])
    text, warning, _engine, _seen = run_fake(path)
    assert text.startswith("piece 1")
    assert "of 0:30 contained readable audio" in warning


def test_audio_shorter_than_the_picture_is_not_damage(tmp_path):
    av = pytest.importorskip("av")
    path = tmp_path / "short_audio.mkv"
    with av.open(str(path), "w") as out:
        video = out.add_stream("mpeg4", rate=5)
        video.width = video.height = 64
        video.pix_fmt = "yuv420p"
        sound = out.add_stream("aac", rate=48000, layout="mono")
        for _ in range(5 * 30):
            out.mux(video.encode(av.VideoFrame(64, 64, "yuv420p")))
        for i in range(0, 48000 * 10, 1024):
            frame = av.AudioFrame.from_ndarray(np.full((1, 1024), 0.1, dtype=np.float32), format="fltp", layout="mono")
            frame.sample_rate = 48000
            frame.pts = i
            out.mux(sound.encode(frame))
        out.mux(sound.encode(None))
        out.mux(video.encode(None))
    assert ft.declared_seconds(path) == pytest.approx(10, abs=0.5)
    assert run_fake(path)[1] == ""


def test_a_guessed_mp3_length_raises_no_false_alarm(tmp_path):
    av = pytest.importorskip("av")
    path = tmp_path / "vbr.mp3"
    rate, seconds = 44100, 30
    audio = np.random.default_rng(0).standard_normal(rate * seconds).astype(np.float32) * 0.2
    audio[rate * 5 :] = 0.001  # loud first, then quiet: the first bitrate overstates the size of the rest
    with av.open(str(path), "w", options={"write_xing": "0"}) as out:
        stream = out.add_stream("libmp3lame", rate=rate, layout="mono", options={"flags": "+qscale", "global_quality": "472"})
        for i in range(0, audio.size, 1024):
            frame = av.AudioFrame.from_ndarray(audio[None, i : i + 1024].copy(), format="fltp", layout="mono")
            frame.sample_rate = rate
            frame.pts = i
            out.mux(stream.encode(frame))
        out.mux(stream.encode(None))
    assert ft.declared_seconds(path) is None
    assert run_fake(path)[1] == ""


def test_tags_that_are_not_utf8_do_not_matter(tmp_path):
    path = make_media(tmp_path / "old.mp3", 2.0, "libmp3lame")
    tag = b"TAG" + "Café".encode("cp1252").ljust(125, b"\0")
    body = path.read_bytes()
    if body[:3] == b"ID3":  # drop the ID3v2 header so the old-style tag is the only one
        n = 0
        for b in body[6:10]:
            n = n << 7 | b
        body = body[10 + n :]
    path.write_bytes(body + tag)
    assert run_fake(path)[0].startswith("piece 1")


def test_break_after_some_text_keeps_the_text(tmp_path, monkeypatch):
    av = pytest.importorskip("av")

    def broken(_path):
        for _ in range(65):
            yield np.full(ft.RATE, 0.1, dtype=np.float32)
        raise av.InvalidDataError(1, "boom")

    monkeypatch.setattr(ft, "decode", broken)
    _text, warning, engine, _seen = run_fake(tmp_path / "x.mp3")
    assert sum(engine.sizes) == 65 * ft.RATE
    assert "damaged after about 1:05" in warning


def test_engine_failure_after_some_text_keeps_the_text(tmp_path, monkeypatch):
    class Dies(FakeEngine):
        def transcribe(self, audio):
            if len(self.sizes) == 2:
                raise MemoryError("out of memory")
            return super().transcribe(audio)

    monkeypatch.setattr(ft, "decode", lambda _p: (np.full(ft.RATE, 0.1, dtype=np.float32) for _ in range(95)))
    text, warning = ft.transcribe(tmp_path / "x.mp3", Dies, lambda _s: None)
    assert text == "piece 1\n\npiece 2\n"
    assert "Transcription failed after about" in warning and "out of memory" in warning


@pytest.mark.parametrize("name, codec", [
    (".wav", "pcm_s16le"), (".mp3", "libmp3lame"), (".m4a", "aac"), (".aac", "aac"), (".flac", "flac"),
    (".ogg", "libopus"), (".opus", "libopus"), (".wma", "wmav2"), (".aiff", "pcm_s16be"), (".aif", "pcm_s16be"),
    (".mp4", "aac"), (".m4v", "aac"), (".mov", "aac"), (".mkv", "aac"), (".avi", "libmp3lame"),
    (".webm", "libopus"), (".wmv", "wmav2"), (".mpeg", "mp2"), (".mpg", "mp2"), (".mts", "aac"),
    (".m2ts", "aac"), (".3gp", "aac"),
])
def test_every_menu_file_type_opens(tmp_path, name, codec):
    from localflow.explorer_menu import EXTENSIONS

    assert name in EXTENSIONS
    container = {".m4v": ".mp4", ".wmv": ".wma", ".aif": ".aiff"}.get(name, name)
    made = make_media(tmp_path / f"made{container}", 1.0, codec, rate=48000)
    path = made.rename(tmp_path / f"clip{name}")
    assert sum(b.size for b in ft.decode(path)) / ft.RATE == pytest.approx(1.0, abs=0.2)


@pytest.mark.parametrize("body", [
    "#EXTM3U\n#EXT-X-TARGETDURATION:5\n#EXTINF:5,\n{inner}\n#EXT-X-ENDLIST\n",
    "ffconcat version 1.0\nfile '{inner}'\n",
])
@pytest.mark.parametrize("name", ["talk.mp3", "talk.m3u8"])
def test_a_playlist_cannot_open_other_files(tmp_path, body, name):
    make_media(tmp_path / "inner.wav", 1.0, "pcm_s16le")
    path = tmp_path / name
    path.write_text(body.format(inner="inner.wav"))
    with pytest.raises(ft.TranscribeError):
        run_fake(path)


def test_a_playlist_cannot_reach_the_network(tmp_path):
    import http.server
    import threading

    pytest.importorskip("av")
    hits: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_error(404)

        def log_message(self, *_args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        path = tmp_path / "playlist.m3u8"
        path.write_text(
            "#EXTM3U\n#EXT-X-TARGETDURATION:5\n#EXTINF:5,\n"
            f"http://127.0.0.1:{server.server_port}/seg.ts\n#EXT-X-ENDLIST\n"
        )
        with pytest.raises(ft.TranscribeError):
            run_fake(path)
    finally:
        server.shutdown()
        server.server_close()
    assert hits == []


# ---------------------------------------------------------------- failures the user should understand
def test_video_without_audio(tmp_path):
    av = pytest.importorskip("av")
    path = tmp_path / "silent.mp4"
    with av.open(str(path), "w") as out:
        stream = out.add_stream("mpeg4", rate=10)
        stream.width = stream.height = 64
        stream.pix_fmt = "yuv420p"
        for _ in range(10):
            out.mux(stream.encode(av.VideoFrame(64, 64, "yuv420p")))
        out.mux(stream.encode(None))
    with pytest.raises(ft.TranscribeError, match="no audio track"):
        run_fake(path)


def test_digital_silence_never_loads_the_model(tmp_path):
    path = make_media(tmp_path / "quiet.wav", 2.0, "pcm_s16le", amplitude=0.0)
    with pytest.raises(ft.TranscribeError, match="No speech"):
        ft.transcribe(path, lambda: pytest.fail("loaded the model"), lambda _s: None)


def test_not_a_media_file(tmp_path):
    pytest.importorskip("av")
    path = tmp_path / "fake.mp3"
    path.write_bytes(b"this is not audio" * 50)
    with pytest.raises(ft.TranscribeError, match="Could not read"):
        run_fake(path)


def test_run_reports_a_missing_file(tmp_path, capfd):
    assert ft.run(str(tmp_path / "nope.mp4")) == 1
    assert "File not found" in capfd.readouterr().err


# ---------------------------------------------------------------- saving
def test_save_never_overwrites(tmp_path):
    source = tmp_path / "My talk.final.mp4"
    (tmp_path / "My talk.final.txt").write_text("mine")
    assert ft.save(source, "a").name == "My talk.final (2).txt"
    assert ft.save(source, "b").name == "My talk.final (3).txt"
    assert (tmp_path / "My talk.final.txt").read_text() == "mine"


def test_save_falls_back_when_the_folder_is_not_writable(tmp_path, monkeypatch):
    monkeypatch.setattr(ft, "FALLBACK_DIR", tmp_path / "fallback")
    out = ft.save(tmp_path / "missing folder" / "clip.mp4", "héllo\n")
    assert out == tmp_path / "fallback" / "clip.txt"
    assert out.read_text(encoding="utf-8") == "héllo\n"


def test_run_end_to_end(tmp_path, monkeypatch, capfd):
    pytest.importorskip("av")
    source = tmp_path / "Ünïcode & 100% (1).wav"
    source.write_bytes(SAMPLE.read_bytes())
    monkeypatch.setattr(ft.config, "load", lambda _p: {})
    monkeypatch.setattr(ft, "load_engine", lambda _cfg: FakeEngine())
    monkeypatch.chdir(tmp_path)  # run() leaves this folder; undone after the test
    assert ft.run(str(source)) == 0
    assert source.with_suffix(".txt").read_text(encoding="utf-8") == "piece 1\n"
    assert Path.cwd() == ft.config.PROJECT_DIR


def test_run_says_when_the_transcript_is_elsewhere(tmp_path, monkeypatch, capfd):
    source = tmp_path / "talk.wav"
    source.write_bytes(SAMPLE.read_bytes())
    elsewhere = tmp_path / "fallback" / "talk.txt"
    monkeypatch.setattr(ft.config, "load", lambda _p: {})
    monkeypatch.setattr(ft, "transcribe", lambda *_a: ("hi\n", ""))
    monkeypatch.setattr(ft, "save", lambda *_a: elsewhere)
    monkeypatch.chdir(tmp_path)
    assert ft.run(str(source)) == 0
    assert "could not be written to" in capfd.readouterr().out


@pytest.mark.parametrize("seconds, shown", [(0, "0:00"), (65, "1:05"), (3725, "1:02:05")])
def test_clock(seconds, shown):
    assert ft.clock(seconds) == shown


# ---------------------------------------------------------------- engine choice
@pytest.mark.parametrize("int8_cached, want", [(True, "int8"), (False, None)])
def test_int8_is_used_only_when_already_on_disk(monkeypatch, int8_cached, want):
    from localflow import asr

    used = {}

    class Loaded:
        def load(self):
            pass

    def create(cfg, cpu_only):
        used.update(quant=cfg["asr"]["parakeet_quantization"], cpu_only=cpu_only)
        return Loaded()

    monkeypatch.setattr(asr, "model_is_cached", lambda _cfg: int8_cached)
    monkeypatch.setattr(asr, "create_engine", create)
    cfg = {"asr": {"engine": "parakeet", "parakeet_model": ft.DEFAULT_MODEL, "parakeet_quantization": None}}
    ft.load_engine(cfg)
    assert used == {"quant": want, "cpu_only": True}
    assert cfg["asr"]["parakeet_quantization"] is None
