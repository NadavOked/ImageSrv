"""#504 — המתקין מבטיח מנהל גם כששם המשתמש כבר קיים כ-deploy.

הבאג: `except Exception` בלע את `IntegrityError` של PRIMARY KEY, ואז
`users.update` רץ בלי `role=` — שדה שלא נשלח אינו משתנה. הסיסמה
התעדכנה, התפקיד נשאר deploy, והמתקין הדפיס את השם כמנהל. בכניסה
הראשונה כל פעולת ניהול קיבלה 403.

הטסט מריץ את בלוק ה-Python שמוטמע ב-`deploy/setup-boot-server.sh`,
לא העתק שלו: סטייה בין הסקריפט לבדיקה הייתה בדיוק החור.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from server.console import users
from server.db import connect

REPO = Path(__file__).resolve().parent.parent
INSTALLER = REPO / "deploy" / "setup-boot-server.sh"


def installer_admin_python() -> str:
    """שולף את בלוק יצירת המנהל מתוך ה-heredoc. אין עותק שני."""
    text = INSTALLER.read_text(encoding="utf-8")
    match = re.search(r"<<PYEOF\n(.*?)\nPYEOF\b", text, flags=re.DOTALL)
    assert match, "לא נמצא heredoc PYEOF בסקריפט ההתקנה"
    return match.group(1)


#: #4807: מה שרץ בתהליך-הבן לפני בלוק המתקין — fd 3 של **הבן** הוא הצינור עם הסיסמה. `argv[1]` הוא מספר ה-fd של קצה הקריאה
#: כפי שהוא בבן (`pass_fds` משאיר אותו באותו מספר), `argv[2]` הוא קובץ הבלוק, `argv[3]` קוד שרץ לפניו (ריק = כלום).
_CHILD = """
import os, sys
r = int(sys.argv[1])
if r != 3:
    os.dup2(r, 3)
    os.close(r)
exec(sys.argv[3], {})
exec(compile(open(sys.argv[2], encoding='utf-8').read(), 'deploy/setup-boot-server.sh', 'exec'), {})
"""


def run_installer(data_dir: Path, username: str, password: str,
                  monkeypatch: pytest.MonkeyPatch, before: str = "") -> subprocess.CompletedProcess:
    """מריץ את בלוק המתקין מול DB אמיתי **בתהליך-בן**, עם החלפת נתיבי ה-bash.

    #1131 ס' 4: הסיסמה מגיעה ב-**fd 3** (המתקין: `3< <(printf …)`), לא ב-env. #4807: ה-fd הזה הוא של הבן. בגרסה הקודמת
    `os.dup2(read_end, 3)` החליף את fd 3 של תהליך הטסט עצמו, וב-worker של pytest-xdist fd 3 הוא הצינור של execnet (נמדד ב-WSL:
    `3 -> pipe:[...]`, `4 -> pipe:[...]`): הטסט שיבש את ערוץ הפקודות של ה-worker, וה-worker קרס באמצע קובץ אחר (שער pf9, 05/12).
    `before` — קוד שרץ בבן לפני הבלוק (איך מחליפים פונקציה בתהליך אחר)."""
    code = installer_admin_python()
    code = code.replace("$APP_DIR", REPO.resolve().as_posix())
    code = code.replace("$DATA_DIR", data_dir.resolve().as_posix())
    block = data_dir / "installer-admin-block.py"
    block.write_text(code, encoding="utf-8")
    monkeypatch.setenv("ADMIN_USER", username)
    monkeypatch.delenv("ADMIN_PASS", raising=False)      # הבלוק אסור שיקרא מכאן
    monkeypatch.setenv("PYTHONPATH", REPO.resolve().as_posix())
    read_end, write_end = os.pipe()
    with os.fdopen(write_end, "w", encoding="utf-8") as w:
        w.write(password)
    try:
        return subprocess.run([sys.executable, "-c", _CHILD, str(read_end), str(block), before],
                              pass_fds=(read_end,), cwd=REPO, capture_output=True, text=True, encoding="utf-8",
                              stdin=subprocess.DEVNULL, timeout=120)
    finally:
        os.close(read_end)


def run_installer_admin(data_dir: Path, username: str, password: str,
                        monkeypatch: pytest.MonkeyPatch) -> None:
    """כמו `run_installer` — ובן שיצא בכשל הוא כשל של הטסט, עם מה שהבלוק אמר."""
    done = run_installer(data_dir, username, password, monkeypatch)
    assert done.returncode == 0, f"בלוק המתקין יצא {done.returncode}: {done.stderr[-600:]}"


def _role(data_dir: Path, username: str, password: str) -> str | None:
    return users.verify(connect(data_dir / "imagesrv.db"), username, password)


def test_existing_deploy_user_becomes_admin(tmp_path, monkeypatch):
    """התרחיש של #504: labtech כבר deploy, המתקין רץ עם אותו שם."""
    conn = connect(tmp_path / "imagesrv.db")
    users.create(conn, "labtech", "deploy-pass-1", "deploy", by="seed", check_policy=False)
    run_installer_admin(tmp_path, "labtech", "new-admin-9", monkeypatch)
    assert _role(tmp_path, "labtech", "new-admin-9") == "admin"


def test_installer_creates_admin_on_empty_db(tmp_path, monkeypatch):
    """המסלול הרגיל — יצירה ראשונה — לא נשבר על ידי שומר השם התפוס."""
    run_installer_admin(tmp_path, "admin", "admin-pass-1", monkeypatch)
    assert _role(tmp_path, "admin", "admin-pass-1") == "admin"


def test_the_password_is_read_from_fd3_not_from_the_environment():
    """#1131 ס' 4: env של תהליך-ילד נראה ב-`ps e`; הבלוק קורא fd 3 בלבד."""
    code = installer_admin_python()
    assert "os.fdopen(3" in code
    assert 'environ.get("ADMIN_PASS")' not in code and 'environ["ADMIN_PASS"]' not in code
    text = INSTALLER.read_text(encoding="utf-8")
    assert "3< <(printf '%s' \"$ADMIN_PASS\")" in text
    assert 'ADMIN_PASS="$ADMIN_PASS"' not in text


def test_install_summary_distinguishes_default_and_installer_passwords():
    """#1160: the operator is told which credential path was actually used."""
    text = INSTALLER.read_text(encoding="utf-8")
    assert 'if [[ -n "$ADMIN_PASS" ]]; then' in text
    assert 'משתמש $ADMIN_USER נוצר עם הסיסמה שנקבעה בהתקנה' in text
    # #2593: אין עוד מסלול admin/admin במתקין — הענף השני אומר שהמנהל הקיים נשאר.
    assert 'המנהל הקיים נשאר כפי שהיה' in text
    assert 'כניסה ראשונה: $ADMIN_USER / admin' not in text
    assert "must_change_password=False" in installer_admin_python()


def test_operational_error_is_not_swallowed(tmp_path, monkeypatch):
    """`except Exception` היה הופך דיסק נעול ל-«משתמש לא קיים».

    תופסים IntegrityError בשמו, ולכן OperationalError עולה כמו שהוא.
    """
    before = """
import sqlite3
from server.console import users
def boom(*args, **kwargs):
    raise sqlite3.OperationalError('database is locked')
users.create = boom
"""
    done = run_installer(tmp_path, "admin", "admin-pass-1", monkeypatch, before)
    assert done.returncode != 0
    assert "sqlite3.OperationalError: database is locked" in done.stderr, done.stderr[-600:]
    assert "המתקין לא הבטיח מנהל" not in done.stderr     # לא נבלע והפך ל"המנהל חסר"
