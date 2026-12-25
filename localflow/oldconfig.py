"""One look at a config.yaml from before the built-in rules became the default, at the first start after.

The app writes all settings into config.yaml, so "medium" in it may be a choice or only the old default,
and nothing tells the two apart for certain. So the level is changed only where nobody can miss anything:
the old defaults are untouched, no level was ever switched, and the AI model never answered once. There
the change also stops LocalFlow from looking for a model that is not installed. Everybody else keeps what
the file says, and switches in the menu.
"""
from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any

import yaml

from . import config

log = logging.getLogger("localflow.config")

OLD_LEVELS = {"level": "medium", "handsfree_level": "high"}
OLD_KEEP_ALIVE = 1800  # half an hour of video memory for a model that nobody may use again
NOTICE = ("Dictation now uses the built-in rules only. On this computer the AI model was never used, so your text "
          "stays the same. To use AI: right-click the dot, Clean up what I say.")


def _never_had_ai(history: Path) -> bool:
    """There are dictations, all with the old default levels, and the model cleaned none of them."""
    try:
        rows = [json.loads(line) for line in history.read_text(encoding="utf-8").splitlines() if line.strip()]
        return bool(rows) and not any(r.get("llm_used") or r.get("level") not in OLD_LEVELS.values() for r in rows)
    except (OSError, ValueError, AttributeError):
        return False


def _switched_levels(logs: Path) -> bool:
    for path in logs.parent.glob(logs.name + "*"):
        try:
            if "cleanup level -> " in path.read_text(encoding="utf-8", errors="replace"):
                return True
        except OSError:
            return True
    return False


def _write(path: Path, cfg: dict[str, Any], changes: dict[str, tuple[Any, Any]]) -> None:
    """Change single lines, so that the comments in the file stay; the whole file if that does not work."""
    text = path.read_text(encoding="utf-8")
    for key, (old, new) in changes.items():
        if re.search(rf"(?m)^\s+{key}:", text):
            text = re.sub(rf"(?m)^(\s+{key}:[ \t]*){old}\b", rf"\g<1>{new}", text, count=1)
        else:  # the file is older than this setting
            section = next(name for name, part in cfg.items() if isinstance(part, dict) and key in part)
            text = re.sub(rf"(?m)^{section}:[ \t]*(#.*)?\n", lambda m: f"{m[0]}  {key}: {new}\n", text, count=1)
    try:
        good = config.merged(yaml.safe_load(text) or {}) == cfg
    except yaml.YAMLError:
        good = False
    if not good:
        config.save(cfg, path)
        return
    tmp = path.with_suffix(".yaml.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def settle(cfg: dict[str, Any], path: Path, history: Path, logs: Path, mark: Path | None = None) -> str:
    """Bring an older config.yaml up to date, once. Returns what to tell the user, or "". Never raises."""
    mark = mark or path.with_name("rules_default.json")
    if mark.exists():
        return ""
    told = ""
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        said, model = raw.get("cleanup") or {}, raw.get("llm") or {}
        changes: dict[str, tuple[Any, Any]] = {}
        missing = False
        old = {k: str(said.get(k, v)) for k, v in OLD_LEVELS.items()}
        if (old == OLD_LEVELS and not said.get("per_app") and model.get("enabled", "auto") == "auto"
                and _never_had_ai(history) and not _switched_levels(logs)):
            changes.update({k: (v, "none") for k, v in OLD_LEVELS.items()})
            cfg["cleanup"].update(dict.fromkeys(OLD_LEVELS, "none"))
            told = NOTICE
        else:
            for k, v in old.items():  # a short file without this line has relied on the old default
                missing = missing or k not in said
                cfg["cleanup"][k] = said.get(k, v)
        if model.get("keep_alive") == OLD_KEEP_ALIVE:
            changes["keep_alive"] = (OLD_KEEP_ALIVE, config.DEFAULTS["llm"]["keep_alive"])
            cfg["llm"]["keep_alive"] = config.DEFAULTS["llm"]["keep_alive"]
        if missing:
            config.save(cfg, path)
        elif changes:
            _write(path, cfg, changes)
        log.info("config.yaml looked over once for the new defaults: %s", ", ".join(changes) or "nothing to change")
        mark.write_text(json.dumps({"changed": sorted(changes)}), encoding="utf-8")
    except Exception as e:  # noqa: BLE001 - the settings stay as they are, and the next start tries again
        log.warning("config.yaml could not be looked over: %s", e)
        return ""
    return told
