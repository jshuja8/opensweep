"""Write packaging/version_info.txt (the 'Details' tab of OpenSweep.exe)
from opensweep.__version__, so the .exe version never drifts from the code."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent
version = re.search(r'__version__\s*=\s*"([^"]+)"',
                    (ROOT / "opensweep" / "__init__.py").read_text()).group(1)
parts = [int(p) for p in re.findall(r"\d+", version)[:3]] + [0]
while len(parts) < 4:
    parts.append(0)
v = tuple(parts[:4])

TEMPLATE = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(filevers={v}, prodvers={v}, mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'OpenSweep Project'),
      StringStruct('FileDescription', 'OpenSweep - safety-first system cleaner'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('InternalName', 'OpenSweep'),
      StringStruct('LegalCopyright', 'MIT License'),
      StringStruct('OriginalFilename', 'OpenSweep.exe'),
      StringStruct('ProductName', 'OpenSweep'),
      StringStruct('ProductVersion', '{version}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
(ROOT / "packaging" / "version_info.txt").write_text(TEMPLATE, encoding="utf-8")
print(f"version_info.txt written for {version}")
