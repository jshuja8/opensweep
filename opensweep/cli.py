"""Command-line interface.

    opensweep list                       show rules for this OS
    opensweep scan [--only a,b] [--json] preview what would be removed (safe)
    opensweep clean [--yes] [--report f] actually delete
    opensweep gui                        open the desktop window
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from . import __version__
from .cleaner import clean
from .rules import BUILTIN_RULES, current_platform, load_rules_file, rules_for_platform
from .scanner import scan
from .util import human_size, select_rules


def _available(args):
    rules = list(BUILTIN_RULES)
    for path in args.rules or []:
        rules.extend(load_rules_file(path))
    return rules_for_platform(rules)


def _selected(args):
    only = [s.strip() for s in args.only.split(",")] if args.only else None
    return select_rules(_available(args), only, args.include_optional)


def _print_scan(results):
    width = max((len(r.rule.name) for r in results), default=10)
    total = 0
    for r in results:
        if r.skipped_reason:
            status = f"skipped: {r.skipped_reason}"
        else:
            status = f"{r.file_count:>7} files  {human_size(r.total_bytes):>10}"
            total += r.total_bytes
        print(f"  {r.rule.name:<{width}}  {status}")
    print(f"\n  Total reclaimable: {human_size(total)}")
    errs = sum(len(r.errors) for r in results)
    if errs:
        print(f"  ({errs} item(s) could not be read; run with --verbose to list them)")


def cmd_list(args):
    for r in _available(args):
        flags = [] if r.default_enabled else ["optional"]
        if r.requires_admin:
            flags.append("admin")
        tag = f" [{', '.join(flags)}]" if flags else ""
        print(f"{r.id:<16} {r.category:<10} {r.name}{tag}\n{'':<28}{r.description}")
    return 0


def cmd_scan(args):
    results = scan(_selected(args), force=args.force)
    if args.json:
        print(json.dumps([{
            "id": r.rule.id, "name": r.rule.name, "files": r.file_count,
            "bytes": r.total_bytes, "skipped": r.skipped_reason, "errors": len(r.errors),
        } for r in results], indent=2))
    else:
        print(f"OpenSweep {__version__} - scan ({current_platform()}), nothing was deleted\n")
        _print_scan(results)
    if args.verbose:
        for r in results:
            for e in r.errors:
                print(f"  ! {e}", file=sys.stderr)
    return 0


def cmd_clean(args):
    results = scan(_selected(args), force=args.force)
    print("About to clean:\n")
    _print_scan(results)
    for r in results:
        if r.rule.warning and r.file_count and not r.skipped_reason:
            print(f"  WARNING: {r.rule.warning}")
    if not args.yes:
        if input("\nProceed? Type 'yes' to delete: ").strip().lower() != "yes":
            print("Cancelled. Nothing was deleted.")
            return 1
    report, freed, failed = [], 0, 0
    for r in results:
        c = clean(r)
        freed += c.freed_bytes
        failed += len(c.failed)
        report.append({"id": c.rule_id, "freed_bytes": c.freed_bytes,
                       "deleted": c.deleted, "failed": c.failed,
                       "skipped": c.skipped_reason})
    print(f"\nDone. Freed {human_size(freed)}."
          + (f" {failed} file(s) were in use or protected and were left alone." if failed else ""))
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            json.dump({"version": __version__, "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
                       "platform": current_platform(), "results": report}, f, indent=2)
        print(f"Report written to {args.report}")
    return 0


def cmd_gui(args):
    from .gui import run
    run(_available(args))
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="opensweep", description="Safety-first system cleaner")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp, selection=True):
        sp.add_argument("--rules", action="append", metavar="FILE",
                        help="extra rules JSON file (repeatable)")
        if selection:
            sp.add_argument("--only", help="comma-separated rule ids")
            sp.add_argument("--include-optional", action="store_true",
                            help="also include rules that are off by default")
            sp.add_argument("--force", action="store_true",
                            help="clean browser caches even if the browser is running")
            sp.add_argument("-v", "--verbose", action="store_true")

    common(sub.add_parser("list", help="list cleaning rules"), selection=False)
    sp = sub.add_parser("scan", help="preview (deletes nothing)")
    common(sp)
    sp.add_argument("--json", action="store_true")
    sp = sub.add_parser("clean", help="delete the files found by a scan")
    common(sp)
    sp.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")
    sp.add_argument("--report", metavar="FILE", help="write a JSON log of what was deleted")
    common(sub.add_parser("gui", help="open the graphical interface"), selection=False)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    handler = {"list": cmd_list, "scan": cmd_scan, "clean": cmd_clean, "gui": cmd_gui}
    try:
        return handler[args.command](args)
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nInterrupted.")
        return 130
