import json
import os
import time
from pathlib import Path

import pytest

from opensweep.cleaner import clean
from opensweep.cli import main
from opensweep.rules import Rule, load_rules_file
from opensweep.safety import is_safe_root, is_within
from opensweep.scanner import scan_rule


def make(path: Path, size=10, age_hours=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    if age_hours:
        t = time.time() - age_hours * 3600
        os.utime(path, (t, t))
    return path


def rule_for(root, **kw):
    return Rule(id="t", name="Test", category="Test", description="",
                paths=(str(root),), **kw)


@pytest.fixture
def cache(tmp_path):
    root = tmp_path / "cache"
    make(root / "a.bin", 100)
    make(root / "sub" / "b.bin", 50)
    make(root / "sub" / "deep" / "c.bin", 25)
    return root


def test_scan_counts_files_and_bytes(cache):
    r = scan_rule(rule_for(cache), variables={})
    assert r.file_count == 3
    assert r.total_bytes == 175


def test_scan_never_deletes(cache):
    scan_rule(rule_for(cache), variables={})
    assert (cache / "a.bin").exists()


def test_dry_run_reports_but_keeps_files(cache):
    res = clean(scan_rule(rule_for(cache), variables={}), dry_run=True)
    assert res.freed_bytes == 175
    assert (cache / "sub" / "deep" / "c.bin").exists()


def test_clean_deletes_files_prunes_dirs_keeps_root(cache):
    res = clean(scan_rule(rule_for(cache), variables={}))
    assert res.freed_bytes == 175 and not res.failed
    assert cache.exists()
    assert list(cache.iterdir()) == []


def test_min_age_filter(tmp_path):
    root = tmp_path / "tmp"
    make(root / "old.tmp", age_hours=48)
    make(root / "new.tmp")
    r = scan_rule(rule_for(root, min_age_hours=24), variables={})
    assert [p.name for p, _ in r.files] == ["old.tmp"]


@pytest.mark.skipif(not hasattr(os, "symlink") or os.name == "nt",
                    reason="symlinks need privileges on Windows")
def test_symlinks_are_never_followed(tmp_path, cache):
    precious = make(tmp_path / "important" / "thesis.docx")
    os.symlink(precious, cache / "link_to_file")
    os.symlink(precious.parent, cache / "link_to_dir")
    clean(scan_rule(rule_for(cache), variables={}))
    assert precious.exists()
    assert (cache / "link_to_file").is_symlink()  # symlinks themselves are left alone


def test_file_swapped_after_scan_is_not_deleted(tmp_path, cache):
    """TOCTOU guard: a file replaced by a symlink after scanning survives."""
    if os.name == "nt":
        pytest.skip("symlinks need privileges on Windows")
    precious = make(tmp_path / "keep.txt")
    result = scan_rule(rule_for(cache), variables={})
    target = cache / "a.bin"
    target.unlink()
    os.symlink(precious, target)
    res = clean(result)
    assert precious.exists()
    assert any(p == str(target) for p, _ in res.failed)


def test_protected_roots_are_refused(tmp_path):
    assert not is_safe_root(Path.home())[0]
    assert not is_safe_root(Path.home().anchor or "/")[0]
    assert not is_safe_root(Path.home() / "Documents")[0]
    assert is_safe_root(tmp_path / "anything")[0]


def test_rule_pointing_at_home_scans_nothing():
    r = scan_rule(rule_for(Path.home()), variables={})
    assert r.file_count == 0
    assert any("Refusing root" in e for e in r.errors)


def test_placeholders_and_globs(tmp_path):
    make(tmp_path / "Profiles" / "p1" / "cache2" / "x", 5)
    make(tmp_path / "Profiles" / "p2" / "cache2" / "y", 7)
    make(tmp_path / "Profiles" / "p2" / "places.sqlite", 999)  # must not be touched
    rule = Rule(id="ff", name="FF", category="B", description="",
                paths=("{BASE}/Profiles/*/cache2",))
    r = scan_rule(rule, variables={"BASE": str(tmp_path)})
    assert r.total_bytes == 12


def test_unknown_placeholder_is_skipped(tmp_path):
    rule = Rule(id="w", name="W", category="B", description="",
                paths=("{LOCALAPPDATA_DOES_NOT_EXIST}/x",))
    assert scan_rule(rule, variables={}).file_count == 0


def test_running_browser_skips_rule(cache):
    r = scan_rule(rule_for(cache, process_names=("firefox",)),
                  variables={}, running={"firefox"})
    assert r.skipped_reason and r.file_count == 0
    forced = scan_rule(rule_for(cache, process_names=("firefox",)),
                       variables={}, running={"firefox"}, force=True)
    assert forced.file_count == 3


@pytest.mark.skipif(os.name == "nt", reason="POSIX ownership")
def test_owned_by_user_filter(cache):
    r = scan_rule(rule_for(cache, owned_by_user_only=True), variables={})
    assert r.file_count == 3  # all created by us


def test_is_within():
    assert is_within("/a/b/c", "/a/b")
    assert not is_within("/a/bc", "/a/b")


def test_load_rules_file_and_cli(tmp_path, cache, capsys):
    spec = tmp_path / "rules.json"
    spec.write_text(json.dumps([{
        "id": "custom", "name": "Custom cache", "category": "Apps",
        "description": "test", "paths": [str(cache)]}]))
    assert load_rules_file(spec)[0].paths == (str(cache),)

    assert main(["scan", "--rules", str(spec), "--only", "custom", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out[0]["files"] == 3

    report = tmp_path / "report.json"
    assert main(["clean", "--rules", str(spec), "--only", "custom", "--yes",
                 "--report", str(report)]) == 0
    assert json.loads(report.read_text())["results"][0]["freed_bytes"] == 175
    assert not (cache / "a.bin").exists()


def test_custom_rules_cannot_use_special_handlers(tmp_path):
    spec = tmp_path / "bad.json"
    spec.write_text(json.dumps([{"id": "x", "name": "x", "category": "x",
                                 "description": "x", "special": "windows_recycle_bin"}]))
    with pytest.raises(ValueError):
        load_rules_file(spec)


def test_unknown_rule_id_is_an_error(capsys):
    assert main(["scan", "--only", "nope"]) == 2
