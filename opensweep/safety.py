"""Safety guards. Every deletion must pass through these checks.

Design principles:
  1. Only delete regular files (never symlinks, devices, or whole folders).
  2. Every file must be inside a scan root, compared after resolving symlinks.
  3. A scan root may never be a protected location or an ancestor of $HOME.
  4. Never follow symlinks while walking.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path


def _key(p) -> str:
    """Canonical, case-normalised absolute path for comparisons."""
    return os.path.normcase(os.path.realpath(os.fspath(p)))


def protected_paths() -> set:
    home = Path.home()
    candidates = [
        home, *(home / d for d in ("Documents", "Desktop", "Downloads", "Pictures",
                                   "Music", "Videos", "Movies", "OneDrive", "Library",
                                   ".ssh", ".gnupg", ".config", ".local", ".local/share")),
        "/", "/bin", "/boot", "/dev", "/etc", "/home", "/lib", "/opt", "/proc",
        "/root", "/sbin", "/sys", "/usr", "/var", "/Applications", "/System",
        "/Library", "/Users", "/private", "/private/var",
    ]
    for var in ("SystemDrive", "SystemRoot", "ProgramFiles", "ProgramFiles(x86)",
                "ProgramData", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "PUBLIC"):
        if os.environ.get(var):
            candidates.append(os.environ[var])
    if os.environ.get("SystemRoot"):
        candidates.append(os.path.join(os.environ["SystemRoot"], "System32"))
    if os.environ.get("SystemDrive"):
        candidates.append(os.environ["SystemDrive"] + "\\")
    return {_key(c) for c in candidates}


def is_within(path, root) -> bool:
    """True if `path` (resolved) is `root` or lies inside it."""
    p, r = _key(path), _key(root)
    try:
        return os.path.commonpath([p, r]) == r
    except ValueError:  # different drives on Windows
        return False


def is_safe_root(root) -> tuple:
    """Return (ok, reason). A root is where a rule is allowed to delete files."""
    r = _key(root)
    if r == _key(Path(r).anchor or "/"):
        return False, "filesystem root"
    if r in protected_paths():
        return False, "protected location"
    if is_within(Path.home(), r):
        return False, "contains the home directory"
    return True, ""


def is_admin() -> bool:
    try:
        if os.name == "nt":
            return bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
        return os.geteuid() == 0
    except Exception:
        return False
