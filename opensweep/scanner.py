"""Scanner: turns Rules into concrete lists of files. Never deletes anything."""
from __future__ import annotations

import glob
import os
import stat
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from .rules import Rule, expand, path_vars
from .safety import is_admin, is_safe_root, is_within
from .specials import get_handler


@dataclass
class ScanResult:
    rule: Rule
    roots: list = field(default_factory=list)      # resolved, safety-checked roots
    files: list = field(default_factory=list)      # list[(Path, size)]
    total_bytes: int = 0
    errors: list = field(default_factory=list)     # human-readable messages
    skipped_reason: str | None = None
    special_items: int = 0                         # for special handlers

    @property
    def file_count(self) -> int:
        return len(self.files) + self.special_items


def running_processes() -> set:
    """Lower-case base names of running executables (best effort)."""
    try:
        if os.name == "nt":
            out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True,
                                 text=True, timeout=15).stdout
            return {line.split('","')[0].strip('"').lower()
                    for line in out.splitlines() if line.strip()}
        out = subprocess.run(["ps", "-A", "-o", "comm="], capture_output=True,
                             text=True, timeout=15).stdout
        return {os.path.basename(line.strip()).lower()
                for line in out.splitlines() if line.strip()}
    except (OSError, subprocess.SubprocessError):
        return set()


def resolve_roots(rule: Rule, variables: dict, errors: list) -> list:
    """Expand templates and globs; keep only existing, safe roots."""
    roots, seen = [], set()
    for template in rule.paths:
        pattern = expand(template, variables)
        if pattern is None:
            continue
        for match in sorted(glob.glob(pattern)):
            real = Path(os.path.realpath(match))
            if real in seen or not real.exists():
                continue
            ok, reason = is_safe_root(real)
            if not ok:
                errors.append(f"Refusing root {real}: {reason}")
                continue
            # Skip roots nested inside another root to avoid double counting.
            if any(is_within(real, r) for r in roots):
                continue
            roots = [r for r in roots if not is_within(r, real)]
            seen.add(real)
            roots.append(real)
    return roots


def _iter_files(root: Path, errors: list):
    """Yield (path, lstat) for regular files under root; never follows symlinks."""
    try:
        st = os.lstat(root)
    except OSError as e:
        errors.append(f"{root}: {e.strerror}")
        return
    if stat.S_ISREG(st.st_mode):
        yield root, st
        return
    if not stat.S_ISDIR(st.st_mode):
        return
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            yield Path(entry.path), entry.stat(follow_symlinks=False)
                    except OSError as e:
                        errors.append(f"{entry.path}: {e.strerror}")
        except OSError as e:
            errors.append(f"{current}: {e.strerror}")


def scan_rule(rule: Rule, *, variables: dict | None = None, running: set | None = None,
              force: bool = False, now: float | None = None) -> ScanResult:
    result = ScanResult(rule)
    variables = variables if variables is not None else path_vars()
    now = now if now is not None else time.time()

    if rule.requires_admin and not is_admin():
        result.skipped_reason = "requires administrator rights"
        return result
    if rule.process_names and not force:
        running = running if running is not None else running_processes()
        busy = sorted(set(rule.process_names) & running)
        if busy:
            result.skipped_reason = f"close {busy[0]} first (or use --force)"
            return result

    if rule.special:
        try:
            result.special_items, result.total_bytes = get_handler(rule.special).measure()
        except Exception as e:  # noqa: BLE001 - surface any OS error to the user
            result.skipped_reason = str(e)
        return result

    result.roots = resolve_roots(rule, variables, result.errors)
    min_age = rule.min_age_hours * 3600
    uid = os.getuid() if hasattr(os, "getuid") else None
    for root in result.roots:
        for path, st in _iter_files(root, result.errors):
            if min_age and now - st.st_mtime < min_age:
                continue
            if rule.owned_by_user_only and uid is not None and st.st_uid != uid:
                continue
            result.files.append((path, st.st_size))
            result.total_bytes += st.st_size
    return result


def scan(rules, **kwargs) -> list:
    """Scan several rules, checking running processes only once."""
    if "running" not in kwargs and not kwargs.get("force"):
        if any(r.process_names for r in rules):
            kwargs["running"] = running_processes()
    if "variables" not in kwargs:
        kwargs["variables"] = path_vars()
    return [scan_rule(r, **kwargs) for r in rules]
