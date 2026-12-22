"""Entry point that PyInstaller freezes into OpenSweep.exe.

`OpenSweep.exe --selftest` imports everything, checks the bundled assets and
runs a scan (no deletion), then exits with 0 on success. The release workflow
uses it to make sure the built .exe actually works before publishing it.
"""
import sys


def selftest() -> int:
    from opensweep.gui import ASSETS  # noqa: F401 - import check
    from opensweep.rules import rules_for_platform
    from opensweep.scanner import scan

    if not (ASSETS / "icon-256.png").exists():
        return 2
    scan(rules_for_platform(), force=True)
    return 0


def main() -> int:
    if "--selftest" in sys.argv:
        return selftest()
    from opensweep.gui_entry import main as gui_main
    gui_main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
