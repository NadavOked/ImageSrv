"""#380 -- תשעת המסלולים: הקוד עונה לטבלה שב-`docs/architecture/imagesrv-spec.md` (נספח ו').

הטבלה בנספח היא המפרט (הכתבת נדב 05/09), והטסט קורא אותה במקום להעתיק אותה: מי מורשה בכל מסלול,
ואיזו מהדורה. כך שורה שמשתנה במסמך בלי הקוד, או בקוד בלי המסמך, מפילה כאן.

* **מסלולים v1 (1, 2, 4)** -- נבדקים מול השרת. לכל תפקיד שרת חדש (`server` / `room_server`), והשאלה היא
  אם הפעולה של המסלול **עוברת** לו: 200 = מורשה, 403 = אסור. מסלול 1 (קליטה) הוא admin בלבד; מסלול 2
  (הפצה לחדר) ומסלול 4 (משיכה לכונן של מחשב הבנייה) הם admin ו-deploy. ההפרש בין 1 ל-4 הוא **הכרעה א'**
  (נדב, 05/09): משיכה היא צריכה של אימג' קיים ולא הוספה לספרייה.
* **הכרעה ב'** -- מחשב שיכפול עולה ישר לסוכן ואין לו מסך; מחשב בנייה כן. נבדק בטבלת ההחלטה של הסוכן
  (`decide.sh`), בכל מצב סבב, ושם גם מחשב לא רשום: אינו מקבל שום תפריט, בכל תפקיד.
* **מסלולים v2 (3, 5-9)** -- ב-v1 אין מחשב כיתה רשום שיוכל לשמש אותם: השרת מסרב ליצור קבוצת כיתה.

בקרה שלילית: הוצאת ההרשאה של deploy ממסלול 2 או 4, או הכנסתה למסלול 1, מפילה את הטסט של המסלול
על קוד התשובה; החזרת `build` ל-`local` ב-`decide.sh` מפילה את הכרעה ב'.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from test_server_room import CLONER1, cloner_hello, room_body, room_server   # noqa: E402,F401 -- room_server is a fixture

REPO = Path(__file__).resolve().parent.parent
SPEC = REPO / "docs" / "architecture" / "imagesrv-spec.md"
ROLES = ("admin", "deploy")
BASH = shutil.which("bash")

#: שורה בטבלת תשעת המסלולים: `| # | מסלול | מי מורשה | מהדורה | איפה בקוד |`.
ROW = re.compile(r"^\| (\d) \| .+? \| ((?:admin|deploy)(?: · (?:admin|deploy))*) \| (v1|v2) \| .+ \|$", re.M)


def spec_routes() -> dict[int, tuple[frozenset[str], str]]:
    """מספר מסלול -> (התפקידים המורשים, המהדורה), כפי שכתוב בנספח ו'."""
    text = SPEC.read_text(encoding="utf-8").replace("\u200f", "")
    section = text[text.index("### תשעת המסלולים"):]
    section = section[:section.index("### שתי הסתירות")]
    rows = ROW.findall(section)
    return {int(n): (frozenset(roles.split(" · ")), edition) for n, roles, edition in rows}


def permitted_in_spec(route: int, role: str) -> bool:
    return role in spec_routes()[route][0]


# --- הטבלה עצמה ------------------------------------------------------------------


def test_the_spec_lists_nine_routes_and_exactly_three_are_v1():
    routes = spec_routes()
    assert sorted(routes) == list(range(1, 10)), f"נקראו מסלולים {sorted(routes)}"
    # הקו הוא "v2 = כיתות בלבד" (נדב 02/12): מחשב הבנייה אינו כיתה
    assert sorted(n for n, (_, edition) in routes.items() if edition == "v1") == [1, 2, 4]


def test_decision_a_is_in_the_table_route_4_is_admin_and_deploy_route_1_is_admin_only():
    routes = spec_routes()
    assert routes[4][0] == frozenset(ROLES)
    assert routes[1][0] == frozenset({"admin"})


# --- מסלולים v1 מול השרת ----------------------------------------------------------


@pytest.mark.parametrize("role", ROLES)
def test_route_1_capture_is_open_to_exactly_the_roles_the_spec_names(server, role):
    mac = "aa:bb:cc:00:00:10"
    assert server["admin"].post("/api/console/machines", json={
        "mac": mac, "name": "BUILD-PC", "group_id": "grp_BUILD"}).status_code == 200
    answer = server[role].post("/api/console/tasks/capture", json={
        "mac": mac, "disk": "sda", "name": "Windows 11 Base", "folder": "Office"})
    expected = permitted_in_spec(1, role)
    assert answer.status_code == (200 if expected else 403), (
        f"{role}: הספק אומר {'מורשה' if expected else 'אסור'}, השרת ענה {answer.status_code} {answer.text}")


@pytest.mark.parametrize("role", ROLES)
def test_route_2_room_round_is_open_to_exactly_the_roles_the_spec_names(room_server, role):
    cloner_hello(room_server["anon"], CLONER1, ["S1", "S2"])
    answer = room_server[role].post("/api/console/room", json=room_body(room_server, 2, {CLONER1: ["S1", "S2"]}))
    expected = permitted_in_spec(2, role)
    assert answer.status_code == (200 if expected else 403), (
        f"{role}: הספק אומר {'מורשה' if expected else 'אסור'}, השרת ענה {answer.status_code} {answer.text}")


@pytest.mark.parametrize("role", ROLES)
def test_route_4_pull_to_the_own_drive_is_open_to_exactly_the_roles_the_spec_names(room_server, role):
    """הסוכן של מחשב הבנייה פותח משיכה עם הסשן של מי שנכנס בגואי; הסשן הוא ההרשאה (`gui_session`), ואין
    בדיקת תפקיד. כל תשובה שאינה 401/403 היא "עברה את שער ההרשאה" (200, או 503 כשהאינדקס עוד נגזר)."""
    answer = room_server[role].post("/api/v1/agent/pulls", json={"mac": CLONER1, "image_id": "img_7f3a91"})
    expected = permitted_in_spec(4, role)
    assert (answer.status_code not in (401, 403)) == expected, (
        f"{role}: הספק אומר {'מורשה' if expected else 'אסור'}, השרת ענה {answer.status_code} {answer.text}")


# --- מסלולים v2: אין מי שישרת אותם ב-v1 --------------------------------------------


def test_a_v1_server_refuses_to_create_a_classroom_so_no_classroom_route_can_run(server):
    answer = server["admin"].post("/api/console/groups",
                                  json={"id": "grp_LAB9", "label": "כיתה 9", "role": "classroom"})
    assert answer.status_code == 409, answer.text


# --- הכרעה ב': מי עולה ישר לסוכן ----------------------------------------------------

needs_bash = pytest.mark.skipif(BASH is None, reason="decide.sh needs bash")


def agent_decide(role: str, session: str = "none", known: str = "true") -> str:
    """מה `decide.sh` (טבלת ההחלטה של הסוכן) מחזיר למכונה כזו. טהורה: משתני סביבה פנימה, מילה אחת החוצה."""
    script = (f"D_SCHEMA=1 D_KNOWN={known} D_ROLE={role} D_TASK=null D_SESSION_STATE={session} D_MODE=normal; "
              "export D_SCHEMA D_KNOWN D_ROLE D_TASK D_SESSION_STATE D_MODE; . agent/lib/core/decide.sh; decide")
    proc = subprocess.run([BASH, "-c", script], cwd=REPO, capture_output=True, text=True, timeout=60,
                          stdin=subprocess.DEVNULL)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


@needs_bash
@pytest.mark.parametrize("session", ["none", "open", "running", "closed"])
def test_decision_b_a_cloner_has_no_screen_and_the_build_machine_always_has_one(session):
    assert agent_decide(role="cloner", session=session) in ("wait_poll", "restore"), \
        "מחשב שיכפול נכנס למסך או לתפריט"
    assert agent_decide(role="build", session=session) == "build_console", \
        "מחשב הבנייה אינו מגיע למסך הכניסה והתפריט שלו"


@needs_bash
@pytest.mark.parametrize("role", ["build", "cloner", "classroom"])
def test_decision_b_an_unregistered_machine_gets_no_menu_in_any_role(role):
    assert agent_decide(role=role, known="false") == "unknown"
