"""Special handlers for things that are not plain folders (e.g. the Windows
Recycle Bin, which spans every drive and must be emptied via the Shell API)."""
from __future__ import annotations

import ctypes
import os


class SpecialHandler:
    def measure(self) -> tuple:
        """Return (item_count, total_bytes)."""
        raise NotImplementedError

    def clean(self) -> None:
        raise NotImplementedError


class WindowsRecycleBin(SpecialHandler):
    SHERB_NOCONFIRMATION, SHERB_NOPROGRESSUI, SHERB_NOSOUND = 0x1, 0x2, 0x4

    def _shell32(self):
        if os.name != "nt":
            raise OSError("Recycle Bin is only available on Windows")
        return ctypes.windll.shell32  # type: ignore[attr-defined]

    def measure(self) -> tuple:
        class SHQUERYRBINFO(ctypes.Structure):
            # shellapi.h packs this struct to 1 byte on 32-bit Windows only.
            _pack_ = 1 if ctypes.sizeof(ctypes.c_void_p) == 4 else 8
            _fields_ = [("cbSize", ctypes.c_uint32),
                        ("i64Size", ctypes.c_int64),
                        ("i64NumItems", ctypes.c_int64)]

        info = SHQUERYRBINFO()
        info.cbSize = ctypes.sizeof(SHQUERYRBINFO)
        hr = self._shell32().SHQueryRecycleBinW(None, ctypes.byref(info))
        if hr != 0:
            raise OSError(f"SHQueryRecycleBinW failed (HRESULT {hr & 0xFFFFFFFF:#x})")
        return int(info.i64NumItems), int(info.i64Size)

    def clean(self) -> None:
        flags = self.SHERB_NOCONFIRMATION | self.SHERB_NOPROGRESSUI | self.SHERB_NOSOUND
        hr = self._shell32().SHEmptyRecycleBinW(None, None, flags)
        # 0x8000FFFF (E_UNEXPECTED) is returned when the bin is already empty.
        if hr not in (0, -2147418113, 0x8000FFFF):
            raise OSError(f"SHEmptyRecycleBinW failed (HRESULT {hr & 0xFFFFFFFF:#x})")


HANDLERS = {"windows_recycle_bin": WindowsRecycleBin}


def get_handler(name: str) -> SpecialHandler:
    return HANDLERS[name]()
