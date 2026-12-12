"""Production startup must not seed hardcoded password / unlimited accounts."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_start_web_server():
    """Import start_web_server as lucidpie.start_web_server when possible."""
    try:
        import lucidpie.start_web_server as sws  # type: ignore

        return sws
    except ImportError:
        sys.path.insert(0, "/tmp/lucidpie_pkg")
        import lucidpie.start_web_server as sws  # type: ignore

        return importlib.reload(sws)


def test_production_startup_does_not_seed_hardcoded_password_account():
    sws = _load_start_web_server()
    with (
        patch("lucidpie.auth.create_user") as create_user,
        patch("lucidpie.auth.find_user_by_email") as find_user,
        patch("lucidpie.auth.load_users") as load_users,
        patch("lucidpie.auth.save_users") as save_users,
        patch("lucidpie.auth.add_credits") as add_credits,
    ):
        sws.seed_accounts_on_startup(production=True)
        create_user.assert_not_called()
        find_user.assert_not_called()
        load_users.assert_not_called()
        save_users.assert_not_called()
        add_credits.assert_not_called()


def test_start_web_server_source_has_no_hardcoded_prod_password():
    path = ROOT / "start_web_server.py"
    src = path.read_text(encoding="utf-8")
    assert "dev123456" not in src
    assert "bentilintelligentsystems@gmail.com" not in src
    assert "create_user(" not in src
