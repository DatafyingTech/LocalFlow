"""Which models are downloaded in the background, and how."""
import types

import pytest

pytest.importorskip("numpy")

from localflow import asr, modelfetch  # noqa: E402

REPO = "models--istupakov--parakeet-tdt-0.6b-v2-onnx"


@pytest.fixture
def cfg(tmp_path, monkeypatch, nvidia):
    nvidia(False)
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    monkeypatch.setattr(modelfetch, "USER_OFFLINE", False)
    monkeypatch.setattr(modelfetch.importlib.util, "find_spec", lambda name: object())
    return {"asr": {"engine": "parakeet", "parakeet_model": "nemo-parakeet-tdt-0.6b-v2", "models_dir": str(tmp_path)}}


def put(folder, names):
    folder.mkdir(parents=True, exist_ok=True)
    for n in names:
        (folder / n).write_bytes(b"x")


def full_model(tmp_path):
    put(tmp_path / "hub" / REPO / "snapshots" / "abc", asr.PARAKEET_FILES[None])
    put(tmp_path / "hub" / REPO / "refs", [])
    (tmp_path / "hub" / REPO / "refs" / "main").write_text("abc")


def test_a_cpu_install_gets_the_caption_model_and_the_compact_speech_model(cfg, tmp_path):
    assert modelfetch.missing(cfg) == [modelfetch.CAPTIONS]  # the engine downloads its own first model
    full_model(tmp_path)
    int8, captions = modelfetch.missing(cfg)
    assert int8[:3] == ("istupakov/parakeet-tdt-0.6b-v2-onnx", "abc", asr.PARAKEET_FILES["int8"])
    assert captions is modelfetch.CAPTIONS


def test_nothing_is_downloaded_twice_or_against_a_choice(cfg, tmp_path, nvidia, monkeypatch):
    full_model(tmp_path)
    folder = tmp_path / "hub" / ("models--" + modelfetch.CAPTIONS.repo.replace("/", "--")) / "snapshots"
    put(folder / modelfetch.CAPTIONS.revision, modelfetch.CAPTIONS.files)
    cfg["asr"]["parakeet_quantization"] = "fp32"
    assert modelfetch.missing(cfg) == []
    del cfg["asr"]["parakeet_quantization"]
    assert len(modelfetch.missing(cfg)) == 1
    nvidia(True)
    assert modelfetch.missing(cfg) == []


def test_no_caption_model_without_its_package(cfg, monkeypatch):
    monkeypatch.setattr(modelfetch.importlib.util, "find_spec", lambda name: None)
    assert modelfetch.missing(cfg) == []


def test_a_download_runs_in_its_own_process_with_the_network_on(cfg, tmp_path, monkeypatch):
    seen = {}

    def run(cmd, env, **kw):
        seen.update(cmd=cmd, offline=env["HF_HUB_OFFLINE"])
        put(tmp_path / "hub" / ("models--" + cmd[3].replace("/", "--")) / "snapshots" / cmd[4], cmd[6:])
        return types.SimpleNamespace(stderr="")

    monkeypatch.setenv("HF_HUB_OFFLINE", "1")  # what the app sets for itself
    monkeypatch.setattr(modelfetch.subprocess, "run", run)
    assert modelfetch.fetch(cfg, modelfetch.CAPTIONS)
    assert seen["offline"] == "0" and seen["cmd"][5] == str(tmp_path / "hub")
    compile(seen["cmd"][2], "fetch", "exec")


def test_a_failed_download_is_reported_and_does_not_raise(cfg, monkeypatch, caplog):
    monkeypatch.setattr(modelfetch.subprocess, "run", lambda *a, **k: types.SimpleNamespace(stderr="x\nno internet"))
    assert not modelfetch.fetch(cfg, modelfetch.CAPTIONS)
    assert "no internet" in caplog.text


def test_somebody_who_works_offline_stays_offline(cfg, monkeypatch):
    monkeypatch.setattr(modelfetch, "USER_OFFLINE", True)
    monkeypatch.setattr(modelfetch.subprocess, "run", lambda *a, **k: 1 / 0)
    assert not modelfetch.fetch(cfg, modelfetch.CAPTIONS)
