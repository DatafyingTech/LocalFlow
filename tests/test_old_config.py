"""An update never asks for a hand edit of config.yaml."""
import json

import pytest

yaml = pytest.importorskip("yaml")

from localflow import config, oldconfig  # noqa: E402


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
    assert cfg["cleanup"]["dictionary"]["lokal flow"] == "LocalFlow" and cfg["cleanup"]["level"] == "medium"
    config.save(cfg, path)
    assert config.load(path) == cfg


# ---------------------------------------------------------------- once: from the old default to the built-in rules
OLD = """# my notes
cleanup:
  level: medium   # as shipped
  handsfree_level: high
llm:
  keep_alive: 1800   # half an hour
"""


@pytest.fixture
def settle(tmp_path):
    def run(text=OLD, rows=(("medium", False), ("high", False)), logged=""):
        path = tmp_path / "config.yaml"
        path.write_text(text, encoding="utf-8")
        (tmp_path / "history.jsonl").write_text(
            "".join(json.dumps({"raw": "x", "level": lv, "llm_used": used}) + "\n" for lv, used in rows), encoding="utf-8")
        (tmp_path / "localflow.log").write_text(logged, encoding="utf-8")
        cfg = config.load(path)
        told = oldconfig.settle(cfg, path, tmp_path / "history.jsonl", tmp_path / "localflow.log")
        assert config.load(path) == cfg  # the file and the running app agree
        return cfg, told, path
    return run


def test_an_untouched_default_that_never_did_anything_moves_and_is_told_once(settle, tmp_path):
    cfg, told, path = settle()
    assert cfg["cleanup"]["level"] == cfg["cleanup"]["handsfree_level"] == "none" and cfg["llm"]["keep_alive"] == 300
    assert "Clean up what I say" in told
    assert "# my notes" in path.read_text(encoding="utf-8") and "# as shipped" in path.read_text(encoding="utf-8")
    cfg["cleanup"].update(level="medium", handsfree_level="high")  # the user switches back
    config.save(cfg, path)
    assert oldconfig.settle(cfg, path, tmp_path / "history.jsonl", tmp_path / "localflow.log") == ""
    assert cfg["cleanup"]["level"] == "medium"


@pytest.mark.parametrize("how", [
    {"rows": (("medium", True),)},  # the model is in use
    {"rows": (("medium", False), ("light", False))},  # another level was chosen at some time
    {"rows": ()},  # nothing to judge by
    {"logged": "INFO localflow: cleanup level -> medium"},
    {"text": OLD.replace("high", "medium")},
    {"text": OLD + "  enabled: true\n"},
    {"text": OLD.replace("llm:", "  per_app:\n    Slack: none\nllm:")},
])
def test_anything_that_may_be_a_choice_stays(settle, how):
    cfg, told, _ = settle(**how)
    assert cfg["cleanup"]["level"] == "medium" and not told
    assert cfg["llm"]["keep_alive"] == 300  # not a choice in any menu, and it held the video memory


def test_a_short_file_that_relied_on_the_old_default_keeps_it(settle):
    cfg, told, _ = settle(text="llm:\n  keep_alive: 60\n", rows=(("medium", True),))
    assert (cfg["cleanup"]["level"], cfg["cleanup"]["handsfree_level"], cfg["llm"]["keep_alive"], told) == ("medium", "high", 60, "")


def test_a_new_install_has_nothing_to_settle(tmp_path):
    path = tmp_path / "config.yaml"
    cfg = config.load(path)
    before = path.read_text(encoding="utf-8")
    assert oldconfig.settle(cfg, path, tmp_path / "none.jsonl", tmp_path / "none.log") == ""
    assert path.read_text(encoding="utf-8") == before and cfg["cleanup"]["level"] == "none"


@pytest.mark.parametrize("key, value", [("allow_cpu_fallback", True), ("parakeet_quantization", "int8")])
def test_changing_one_setting_keeps_the_explanations(tmp_path, key, value):
    from localflow import config

    path = tmp_path / "config.yaml"
    config.load(path)  # made from config.example.yaml
    before, settings = path.read_text(encoding="utf-8"), config.load(path)
    config.change("asr", key, value, path)
    after = path.read_text(encoding="utf-8")
    settings["asr"][key] = value
    assert config.load(path) == settings
    assert after.count("#") == before.count("#") > 20 and len(after.splitlines()) == len(before.splitlines())


def test_changing_a_setting_that_is_not_in_the_file(tmp_path):
    from localflow import config

    path = tmp_path / "config.yaml"
    path.write_text("ui:\n  sounds: false\nconfig_version: 2\n", encoding="utf-8")
    config.change("asr", "allow_cpu_fallback", True, path)
    assert config.load(path)["asr"]["allow_cpu_fallback"] is True and config.load(path)["ui"]["sounds"] is False
