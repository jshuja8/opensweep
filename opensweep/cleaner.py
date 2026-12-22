"""Cleaner: deletes the files a ScanResult found, re-checking each one first."""
from __future__ import annotations

import os
import stat
from dataclasses import dataclass, field
from pathlib import Path

from .safety import is_safe_root, is_within
from .scanner import ScanResult
from .specials import get_handler


@dataclass
class CleanResult:
    rule_id: str
    deleted: list = field(default_factory=list)   # list[str]
    freed_bytes: int = 0
    failed: list = field(default_factory=list)    # list[(str, reason)]
    skipped_reason: str | None = None


def _unlink(path: Path) -> None:
    try:
        os.unlink(path)
    except PermissionError:
        if os.name != "nt":
            raise
        # Windows refuses to delete read-only files; clear the flag and retry.
        os.chmod(path, stat.S_IWRITE)
        os.unlink(path)


def _prune_empty_dirs(root: Path) -> None:
    """Remove empty sub-folders under root (never root itself)."""
    for dirpath, dirnames, filenames in os.walk(root, topdown=False, followlinks=False):
        if Path(dirpath) == root:
            continue
        try:
            os.rmdir(dirpath)  # only succeeds when empty
        except OSError:
            pass


def clean(scan: ScanResult, *, dry_run: bool = False, progress=None) -> CleanResult:
    """Delete files from a scan. `progress(done, total)` is called periodically."""
    res = CleanResult(scan.rule.id)
    if scan.skipped_reason:
        res.skipped_reason = scan.skipped_reason
        return res

    if scan.rule.special:
        if not dry_run and scan.special_items:
            try:
                get_handler(scan.rule.special).clean()
            except Exception as e:  # noqa: BLE001
                res.failed.append((scan.rule.name, str(e)))
                return res
        res.freed_bytes = scan.total_bytes
        return res

    roots = [r for r in scan.roots if is_safe_root(r)[0]]
    total = len(scan.files)
    for i, (path, size) in enumerate(scan.files, 1):
        try:
            st = os.lstat(path)
            if not stat.S_ISREG(st.st_mode):
                raise OSError("no longer a regular file")
            if not any(is_within(path, r) for r in roots):
                raise OSError("outside allowed folders")
            if not dry_run:
                _unlink(path)
            res.deleted.append(str(path))
            res.freed_bytes += st.st_size
        except FileNotFoundError:
            pass  # already gone - nothing to do
        except OSError as e:
            res.failed.append((str(path), e.strerror or str(e)))
        if progress and (i % 200 == 0 or i == total):
            progress(i, total)

    if not dry_run:
        for r in roots:
            if r.is_dir():
                _prune_empty_dirs(r)
    return res
