"""Which copy of the speech model the engine loads, and which one it downloads."""
import sys
import types

import pytest

pytest.importorskip("numpy")

from localflow import asr  # noqa: E402

REPO = "models--istupakov--parakeet-tdt-0.6b-v2-onnx"


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    return {"asr": {"engine": "parakeet", "parakeet_model": asr.PARAKEET_MODEL, "models_dir": str(tmp_path)}}


def put(tmp_path, revision, quant, extra=("config.json",)):
    folder = tmp_path / "hub" / REPO / "snapshots" / revision
    folder.mkdir(parents=True, exist_ok=True)
    for name in (*asr.PARAKEET_FILES[quant], *extra):
        (folder / name).write_bytes(b"x")
    return folder


def test_each_precision_is_found_in_its_own_revision(cfg, tmp_path):
    full, compact = put(tmp_path, "old", None), put(tmp_path, "new", "int8")
    assert asr.parakeet_folder(cfg, None) == full and asr.parakeet_folder(cfg, "int8") == compact


def test_an_incomplete_copy_or_another_model_does_not_count(cfg, tmp_path):
    put(tmp_path, "old", "int8", extra=())
    assert asr.parakeet_folder(cfg, "int8") is None
    put(tmp_path, "old", "int8")
    assert asr.parakeet_folder(cfg, "int8")
    cfg["asr"]["parakeet_model"] = "nemo-parakeet-tdt-0.6b-v3"
    assert asr.parakeet_folder(cfg, "int8") is None


@pytest.fixture
def loaded(cfg, monkeypatch):
    seen = {"downloads": []}
    monkeypatch.setitem(sys.modules, "onnxruntime", types.SimpleNamespace(
        __version__="0", get_available_providers=lambda: ["CPUExecutionProvider"], InferenceSession=type("S", (), {}),
        SessionOptions=lambda: types.SimpleNamespace(add_session_config_entry=lambda *a: None)))
    monkeypatch.setitem(sys.modules, "onnx_asr", types.SimpleNamespace(
        load_model=lambda name, path, **kw: seen.update(name=name, path=path, quant=kw["quantization"])))
    monkeypatch.setitem(sys.modules, "huggingface_hub", types.SimpleNamespace(
        snapshot_download=lambda repo, **kw: seen["downloads"].append((repo, kw)) or "downloaded"))
    monkeypatch.setattr(asr, "_setup_hf_cache", lambda cfg: None)

    def load(quant):
        cfg["asr"]["parakeet_quantization"] = quant
        asr.ParakeetEngine(cfg, cpu_only=True).load()
        return seen

    return load


def test_a_copy_on_disk_is_used_without_the_network(loaded, tmp_path):
    folder = put(tmp_path, "old", "int8")
    seen = loaded("int8")
    assert seen["path"] == folder and seen["quant"] == "int8" and not seen["downloads"]


@pytest.mark.parametrize("quant", ["fp32", "int8"])
def test_the_first_download_is_the_pinned_revision(loaded, quant):
    seen = loaded(quant)
    (repo, kw), = seen["downloads"]
    assert (repo, kw["revision"]) == (asr.PARAKEET_REPO, asr.PARAKEET_REVISION) and seen["path"] == "downloaded"
    assert set(asr.PARAKEET_FILES[None if quant == "fp32" else quant]) < set(kw["allow_patterns"])


def test_another_model_is_left_to_onnx_asr(loaded, cfg):
    cfg["asr"]["parakeet_model"] = "nemo-parakeet-tdt-0.6b-v3"
    seen = loaded("int8")
    assert seen["path"] is None and not seen["downloads"]


def test_text_and_word_times_from_the_pieces_of_words():
    from localflow.asr import join_tokens

    said = join_tokens([" It", " fell", " by", " ", "$", "2", " mil", "lion", ",", " or", " 10", " %", "."],
                       [0.1, 0.5, 0.9, 1.2, 1.3, 1.4, 1.6, 1.7, 1.8, 2.0, 2.4, 2.6, 2.7])
    assert said == "It fell by $2 million, or 10%."
    assert said.times == [0.1, 0.5, 0.9, 1.3, 1.6, 2.0, 2.4]
    assert join_tokens([" Yes", "."]).times is None and join_tokens([], []) == ""
