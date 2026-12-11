"""#81 -- תפריט מחשב הבנייה נגזר מההרשאה של מי שנכנס, והבדיקה היא על מה שמצויר.

הכרעת נדב (30/08, 05/09): אדמין רואה את כרטיס **הקליטה** (העלאת אימג' לשרת),
ומשתמש הפצה לא. שאר הכרטיסים -- הפצה לחדר המשכפלים, שליחה ישירה ומשיכה לכונן
של מחשב הבנייה (מסלול 4, #380 סתירה א') -- פתוחים לשניהם.

עד היום החוזה הזה נבדק רק בקוד המקור (`test_native_gui_tables.py`,
`test_native_mockup.py`: regex על `visible_card_ids` ועל `status_keys`), כלומר
הוא לא היה נופל אם הכרטיס היה מצויר למי שאסור לו. `--png` צייר את התפריט תמיד
כאדמין (`png_setup` קובע `a->admin = 1`), ולכן לא היה אפשר לראות את התפריט של
משתמש הפצה בכלל. הכרטיס `menu-deploy` מצייר את אותו מסך בלי תפקיד אדמין, והטסט
משווה את שני הציורים: **האייקונים של משתמש הפצה הם אלה של האדמין פחות אחד, והחסר
הוא כרטיס הקליטה** -- הראשון בסדר התפריט (#1244).

בנייה וציור דורשים מהדר ו-pango/cairo: על מעבדת ה-VM הם רצים, ובתחנה בלי
מהדר הם מדולגים (`requires_native`, ובמעבדה חוסר כלים הוא כישלון).
"""

from __future__ import annotations

import pytest

from test_cloner_gui import _build_gui, _render_all
from test_native_mockup import GUI_BUILD, _icon_boxes

# `_icon_boxes` מזהה את התיבות לפי צבע `--clr-action-soft` של הערכה הבהירה; בכהה הצבע אחר
# ולכן הספירה 0, והמסך הכהה אינו נבדק כאן.
THEMES = ("light",)

pytestmark = GUI_BUILD


@pytest.fixture(scope="module")
def rendered(tmp_path_factory):
    out = tmp_path_factory.mktemp("menu81")
    _render_all(_build_gui(out), out, "1280x800")
    return out


@pytest.mark.parametrize("theme", THEMES)
def test_admin_menu_draws_the_capture_card_first(rendered, theme):
    admin = _icon_boxes(rendered / f"card-menu-{theme}.png")
    # capture, room, direct, restore, and the class card (the sample turns it on; it reuses the room icon)
    assert len(admin) == 5, f"{len(admin)} icon boxes on the admin's menu"
    assert admin[0] not in admin[1:], "the capture card draws the icon of another card"


@pytest.mark.parametrize("theme", THEMES)
def test_deploy_menu_is_the_admin_menu_without_the_capture_card(rendered, theme):
    admin = _icon_boxes(rendered / f"card-menu-{theme}.png")
    deploy = _icon_boxes(rendered / f"card-menu-deploy-{theme}.png")
    assert len(deploy) == len(admin) - 1, (
        f"deploy sees {len(deploy)} cards, admin {len(admin)}: one card, and only one, is the admin's")
    assert admin[0] not in deploy, "the deploy user's menu draws the capture card"
    # the rest is the same cards in the same order -- route 4 ("משיכה") included
    assert deploy == admin[1:], "the deploy user lost a card that is not the capture card"
