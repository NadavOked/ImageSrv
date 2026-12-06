"""#2817 (הכרעת נדב 01/12) — אין יותר משתמש admin/admin.

עלייה ראשונה על DB ריק מחייבת סיסמה שנבחרה; שום משתמש ברירת מחדל לא נוצר, בשום מסלול:
לא ב-`create_runtime`, לא ב-`ensure_admin`, ולא בהודעת הפתיחה של השרת.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from server.app import create_runtime
from server.console import users
from server.console.users import AdminPasswordRequired
from server.db import connect

REPO = Path(__file__).resolve().parent.parent
BASE = "http://10.44.12.10:7712"


def _users(rt) -> int:
    return rt.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def test_an_empty_db_gets_no_default_user(tmp_path, images_root):
    rt = create_runtime(tmp_path / "data", images_root, BASE)
    assert _users(rt) == 0
    assert users.verify(rt.conn, "admin", "admin") is None


def test_the_server_refuses_to_start_without_a_chosen_password(tmp_path, images_root):
    with pytest.raises(AdminPasswordRequired):
        create_runtime(tmp_path / "data", images_root, BASE, require_admin=True)
    assert connect(tmp_path / "data" / "imagesrv.db").execute(
        "SELECT COUNT(*) FROM users").fetchone()[0] == 0


def test_a_chosen_password_creates_the_admin_and_admin_admin_still_fails(tmp_path, images_root):
    rt = create_runtime(tmp_path / "data", images_root, BASE,
                        admin_password="Chosen-pass-9!", require_admin=True)
    assert users.verify(rt.conn, "admin", "Chosen-pass-9!") == "admin"
    assert users.verify(rt.conn, "admin", "admin") is None


def test_an_existing_admin_needs_no_password_to_start(tmp_path, images_root):
    rt = create_runtime(tmp_path / "data", images_root, BASE, admin_password="Chosen-pass-9!")
    rt.conn.close()
    again = create_runtime(tmp_path / "data", images_root, BASE, require_admin=True)
    assert users.verify(again.conn, "admin", "Chosen-pass-9!") == "admin"


def test_main_passes_the_env_password_and_requires_an_admin(tmp_path, monkeypatch):
    from test_boot_listener_3486 import _run_main
    monkeypatch.setenv("IMAGESRV_ADMIN_PASSWORD", "Env-pass-77!")
    _configs, kwargs = _run_main(tmp_path, monkeypatch)
    assert kwargs["admin_password"] == "Env-pass-77!"
    assert kwargs["require_admin"] is True
    monkeypatch.delenv("IMAGESRV_ADMIN_PASSWORD")
    _configs, kwargs = _run_main(tmp_path, monkeypatch)
    assert kwargs["admin_password"] is None and kwargs["require_admin"] is True


def test_main_exits_2_with_the_reason_when_no_admin_and_no_password(tmp_path, monkeypatch, capsys):
    import server.app
    import server.main

    def refuse(*_a, **_kw):
        raise AdminPasswordRequired("no admin")
    monkeypatch.setattr(server.app, "create_runtime", refuse)
    monkeypatch.setattr("sys.argv", ["server.main", "--server-url", "http://127.0.0.1:7712",
                                     "--data-dir", str(tmp_path / "d"), "--images", str(tmp_path / "i"),
                                     "--console-tls", "off"])
    with pytest.raises(SystemExit) as stop:
        server.main.main()
    assert stop.value.code == 2
    assert "no admin" in capsys.readouterr().err


def test_no_server_code_creates_or_announces_admin_admin():
    for path in (REPO / "server").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert 'create(conn, "admin", "admin"' not in text, path
        assert "admin / admin" not in text, path


def test_every_workflow_that_starts_the_server_chooses_an_admin_password():
    """lighthouse.yml starts `server.main` on an empty temp DB: without a chosen password the server refuses to start."""
    for wf in sorted((REPO / ".github" / "workflows").glob("*.yml")):
        text = wf.read_text(encoding="utf-8")
        if "-m server.main" not in text:
            continue
        step = text.split("-m server.main", 1)[0].rsplit("- name:", 1)[-1]
        assert "IMAGESRV_ADMIN_PASSWORD:" in step, f"{wf.name}: the step that starts server.main sets no IMAGESRV_ADMIN_PASSWORD"
