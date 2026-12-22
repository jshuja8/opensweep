"""Cleaning rules: *what* may be cleaned, declared as data.

A Rule never contains code. It lists path templates (with {PLACEHOLDERS} that
are expanded per machine) plus filters. The scanner decides which concrete
files match; the cleaner deletes them. Keeping rules declarative makes them
easy to review, test and extend (see load_rules_file).
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import dataclass, field, fields
from pathlib import Path

WINDOWS, MACOS, LINUX = "windows", "macos", "linux"
ALL = (WINDOWS, MACOS, LINUX)


def current_platform() -> str:
    if sys.platform.startswith("win"):
        return WINDOWS
    if sys.platform == "darwin":
        return MACOS
    return LINUX


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    category: str
    description: str
    platforms: tuple = ALL
    paths: tuple = ()               # path templates; '*' globs allowed
    min_age_hours: float = 0        # only files not modified for this long
    default_enabled: bool = True    # selected when the user picks "defaults"
    owned_by_user_only: bool = False  # POSIX: skip files owned by other users
    requires_admin: bool = False
    process_names: tuple = ()       # skip if any of these processes is running
    special: str | None = None      # name of a special handler (see specials.py)
    warning: str | None = None      # shown to the user before cleaning

    def applies_to(self, platform: str) -> bool:
        return platform in self.platforms


def path_vars() -> dict:
    """Values substituted into {PLACEHOLDERS} in rule paths."""
    home = Path.home()
    v = {"HOME": str(home), "TEMP": tempfile.gettempdir()}
    for key in ("LOCALAPPDATA", "APPDATA", "SystemRoot", "ProgramData"):
        if os.environ.get(key):
            v[key] = os.environ[key]
    v["XDG_CACHE_HOME"] = os.environ.get("XDG_CACHE_HOME") or str(home / ".cache")
    v["XDG_DATA_HOME"] = os.environ.get("XDG_DATA_HOME") or str(home / ".local" / "share")
    return v


def expand(template: str, variables: dict) -> str | None:
    """Expand a template; return None if a placeholder is unknown on this OS."""
    try:
        return os.path.normpath(template.format(**variables))
    except KeyError:
        return None


# Process names are compared lower-case against the executable's base name.
CHROME = ("chrome.exe", "chrome", "google chrome")
EDGE = ("msedge.exe", "msedge", "microsoft edge")
BRAVE = ("brave.exe", "brave", "brave browser")
FIREFOX = ("firefox.exe", "firefox", "firefox-bin")

_CHROMIUM_CACHE_DIRS = ("Cache", "Code Cache", "GPUCache")


def _chromium(base: str) -> tuple:
    return tuple(f"{base}/*/{d}" for d in _CHROMIUM_CACHE_DIRS)


BUILTIN_RULES: tuple = (
    # ---------------- System ----------------
    Rule("user_temp", "Temporary files", "System",
         "Files in your temp folder untouched for 24+ hours.",
         platforms=(WINDOWS, MACOS), paths=("{TEMP}",), min_age_hours=24),
    Rule("tmp_user_owned", "Temporary files (/tmp)", "System",
         "Your own files in /tmp untouched for 24+ hours.",
         platforms=(LINUX,), paths=("/tmp", "/var/tmp"),
         min_age_hours=24, owned_by_user_only=True),
    Rule("windows_temp", "Windows temp folder", "System",
         "C:\\Windows\\Temp files older than 24 hours.",
         platforms=(WINDOWS,), paths=("{SystemRoot}/Temp",),
         min_age_hours=24, requires_admin=True),
    Rule("thumbnails", "Thumbnail cache", "System",
         "Cached image previews; rebuilt automatically.",
         platforms=(WINDOWS, LINUX),
         paths=("{LOCALAPPDATA}/Microsoft/Windows/Explorer/thumbcache_*.db",
                "{XDG_CACHE_HOME}/thumbnails")),
    Rule("crash_dumps", "Crash dumps & error reports", "System",
         "Leftover crash dumps and archived error reports.",
         platforms=(WINDOWS, MACOS),
         paths=("{LOCALAPPDATA}/CrashDumps",
                "{LOCALAPPDATA}/Microsoft/Windows/WER/ReportArchive",
                "{HOME}/Library/Logs/DiagnosticReports")),
    Rule("user_logs", "Old user log files", "System",
         "Application logs not modified for 7+ days.",
         platforms=(MACOS,), paths=("{HOME}/Library/Logs",), min_age_hours=24 * 7),
    Rule("trash", "Empty Trash", "System",
         "Permanently deletes everything in the Trash.",
         platforms=(MACOS, LINUX),
         paths=("{HOME}/.Trash", "{XDG_DATA_HOME}/Trash/files", "{XDG_DATA_HOME}/Trash/info"),
         warning="Items in the Trash cannot be recovered after cleaning."),
    Rule("recycle_bin", "Empty Recycle Bin", "System",
         "Permanently deletes everything in the Recycle Bin.",
         platforms=(WINDOWS,), special="windows_recycle_bin",
         warning="Items in the Recycle Bin cannot be recovered after cleaning."),
    Rule("mac_app_caches", "All application caches", "System",
         "Everything in ~/Library/Caches. Apps rebuild these, but may start slower once.",
         platforms=(MACOS,), paths=("{HOME}/Library/Caches",), default_enabled=False),

    # ---------------- Browsers ----------------
    Rule("chrome_cache", "Google Chrome cache", "Browsers",
         "Cached web content (does not touch passwords, history or cookies).",
         paths=_chromium("{LOCALAPPDATA}/Google/Chrome/User Data")
         + ("{HOME}/Library/Caches/Google/Chrome",
            "{XDG_CACHE_HOME}/google-chrome", "{XDG_CACHE_HOME}/chromium"),
         process_names=CHROME + ("chromium",)),
    Rule("edge_cache", "Microsoft Edge cache", "Browsers",
         "Cached web content (does not touch passwords, history or cookies).",
         paths=_chromium("{LOCALAPPDATA}/Microsoft/Edge/User Data")
         + ("{HOME}/Library/Caches/Microsoft Edge", "{XDG_CACHE_HOME}/microsoft-edge"),
         process_names=EDGE),
    Rule("brave_cache", "Brave cache", "Browsers",
         "Cached web content (does not touch passwords, history or cookies).",
         paths=_chromium("{LOCALAPPDATA}/BraveSoftware/Brave-Browser/User Data")
         + ("{HOME}/Library/Caches/BraveSoftware", "{XDG_CACHE_HOME}/BraveSoftware"),
         process_names=BRAVE),
    Rule("firefox_cache", "Firefox cache", "Browsers",
         "Cached web content (does not touch passwords, history or cookies).",
         paths=("{LOCALAPPDATA}/Mozilla/Firefox/Profiles/*/cache2",
                "{HOME}/Library/Caches/Firefox/Profiles/*/cache2",
                "{XDG_CACHE_HOME}/mozilla/firefox/*/cache2"),
         process_names=FIREFOX),

    # ---------------- Developer ----------------
    Rule("pip_cache", "pip download cache", "Developer",
         "Downloaded Python wheels; re-downloaded when needed.",
         paths=("{LOCALAPPDATA}/pip/Cache", "{HOME}/Library/Caches/pip",
                "{XDG_CACHE_HOME}/pip")),
    Rule("npm_cache", "npm cache", "Developer",
         "Downloaded npm packages; re-downloaded when needed.",
         paths=("{LOCALAPPDATA}/npm-cache/_cacache", "{APPDATA}/npm-cache/_cacache",
                "{HOME}/.npm/_cacache")),
)


def rules_for_platform(rules=BUILTIN_RULES, platform: str | None = None) -> list:
    platform = platform or current_platform()
    return [r for r in rules if r.applies_to(platform)]


def load_rules_file(path: str | os.PathLike) -> list:
    """Load extra rules from a JSON file: a list of objects with Rule fields.

    Example:
        [{"id": "zoom_logs", "name": "Zoom logs", "category": "Apps",
          "description": "Old Zoom logs", "paths": ["{APPDATA}/Zoom/logs"],
          "min_age_hours": 168}]
    """
    allowed = {f.name for f in fields(Rule)}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rules = []
    for item in data:
        unknown = set(item) - allowed
        if unknown:
            raise ValueError(f"Rule {item.get('id')!r}: unknown fields {sorted(unknown)}")
        if item.get("special"):
            raise ValueError(f"Rule {item.get('id')!r}: custom rules cannot use special handlers")
        for key in ("platforms", "paths", "process_names"):
            if key in item:
                item[key] = tuple(item[key])
        rules.append(Rule(**item))
    return rules
