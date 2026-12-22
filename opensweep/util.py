from __future__ import annotations


def human_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"


def select_rules(available, only=None, include_optional=False):
    """Pick rules by explicit id list, or the defaults (+ optional ones)."""
    if only:
        by_id = {r.id: r for r in available}
        unknown = [i for i in only if i not in by_id]
        if unknown:
            raise ValueError(f"Unknown rule id(s) for this platform: {', '.join(unknown)}")
        return [by_id[i] for i in only]
    return [r for r in available if r.default_enabled or include_optional]
