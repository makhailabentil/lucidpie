"""How full the server's disk is and what is using it (for the owner's storage readout)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Dict, Optional


def storage_report(root: Optional[Path] = None) -> Dict[str, Any]:
    """How full the persistent disk is and what is using it (largest folders first)."""
    if root is None:
        try:
            from lucidpie.database import DB_DIR as root  # type: ignore
        except Exception:  # noqa: BLE001
            from database import DB_DIR as root  # type: ignore
    root = Path(root)
    du = shutil.disk_usage(str(root))
    parts = []
    for entry in sorted(root.iterdir()) if root.exists() else []:
        size, count = 0, 0
        try:
            if entry.is_file():
                size, count = entry.stat().st_size, 1
            else:
                for f in entry.rglob("*"):
                    if f.is_file():
                        size += f.stat().st_size
                        count += 1
        except OSError:
            continue
        parts.append({"name": entry.name, "mb": round(size / 1e6, 2), "files": count})
    parts.sort(key=lambda x: -x["mb"])
    used_pct = round(100 * du.used / du.total, 1) if du.total else 0
    return {
        "total_gb": round(du.total / 1e9, 2),
        "used_gb": round(du.used / 1e9, 3),
        "free_gb": round(du.free / 1e9, 3),
        "used_percent": used_pct,
        "warning": "Disk is over 80% full: free space or grow the disk." if used_pct >= 80 else None,
        "largest": parts[:15],
    }
