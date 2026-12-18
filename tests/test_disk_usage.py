"""The owner's storage readout: how full the disk is and which folders use it."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from disk_usage import storage_report  # noqa: E402


def test_storage_report_lists_biggest_folders_first(tmp_path):
    (tmp_path / "sketch_cache").mkdir()
    (tmp_path / "sketch_cache" / "img_a.webp").write_bytes(b"x" * 2_000_000)
    (tmp_path / "sketch_cache" / "img_b.webp").write_bytes(b"x" * 500_000)
    (tmp_path / "users.db").write_bytes(b"y" * 1000)
    out = storage_report(tmp_path)
    assert out["largest"][0] == {"name": "sketch_cache", "mb": 2.5, "files": 2}
    assert out["largest"][1]["name"] == "users.db"
    assert out["total_gb"] > 0 and 0 <= out["used_percent"] <= 100
    assert out["warning"] is None or "80%" in out["warning"]
