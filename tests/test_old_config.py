"""An update never asks for a hand edit of config.yaml."""
import pytest

yaml = pytest.importorskip("yaml")

from localflow import config  # noqa: E402


def test_a_config_from_an_older_version_gets_the_new_settings_and_keeps_its_own(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(
        "asr:\n  engine: parakeet\n  parakeet_quantization: null\n  allow_cpu_fallback: true\n"
        "llm:\n  model: my-model\n  timeout_ms: 1800\n"
        "cleanup:\n  level: medium\n  dictionary:\n    lokal flow: LocalFlow\n", encoding="utf-8")
    cfg = config.load(path)
    assert cfg["call"] == config.DEFAULTS["call"]
    assert cfg["llm"]["enabled"] == "auto" and cfg["llm"]["model"] == "my-model"
    assert cfg["asr"]["allow_cpu_fallback"] is True and cfg["asr"]["parakeet_quantization"] is None
    assert cfg["cleanup"]["dictionary"] == {"lokal flow": "LocalFlow"}
    config.save(cfg, path)
    assert config.load(path) == cfg
