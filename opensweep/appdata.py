"""Where OpenSweep keeps its own small files: settings and clean history.

Only totals are stored in the history, never the names of deleted files.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

DEFAULT_SETTINGS = {"theme": "light", "show_optional": False, "force": False}
HISTORY_LIMIT = 200


def data_dir() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / "OpenSweep"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "OpenSweep"
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "opensweep"


def _read(name: str, default):
    try:
        return json.loads((data_dir() / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(name: str, data) -> None:
    try:
        d = data_dir()
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / (name + ".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, d / name)  # atomic: never leaves a half-written file
    except OSError:
        pass  # settings are a convenience; never crash the app over them


def load_settings() -> dict:
    settings = dict(DEFAULT_SETTINGS)
    data = _read("settings.json", {})
    if isinstance(data, dict):
        for key, default in DEFAULT_SETTINGS.items():
            if isinstance(data.get(key), type(default)):
                settings[key] = data[key]
    if settings["theme"] not in ("light", "dark"):
        settings["theme"] = "light"
    return settings


def save_settings(settings: dict) -> None:
    _write("settings.json", {k: settings[k] for k in DEFAULT_SETTINGS if k in settings})


def load_history() -> list:
    data = _read("history.json", [])
    return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []


def append_history(entry: dict) -> None:
    _write("history.json", (load_history() + [entry])[-HISTORY_LIMIT:])


def clear_history() -> None:
    _write("history.json", [])
