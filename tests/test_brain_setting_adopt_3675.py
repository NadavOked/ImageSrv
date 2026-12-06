"""#3675, part 3: the settings page is told what the brain suggests, so it can draw the "אמץ" button (mockup m3675).

`GET /api/console/settings` carries ``brain_suggestions``: ``{key: {id, value, why}}`` for the newest open ``SETTING_SUGGEST`` of each
setting the user decides. It is the server's say, the page does no arithmetic. A suggestion the setting already has the value of, or one
the user answered (adopted, or chose another value), is not offered. The adopt button is the ordinary write (`POST /settings`), and
`usersetting.record` closes the suggestion -- pinned in `test_brain_setting_suggest_3675.py`; here it is the page's view of that.

**Negative control (bakara-shlilit):** `server/brain/usersetting.py` and `server/console/api.py` back at the base: the answer has no
``brain_suggestions``, so every comparison here is against ``None``.
"""

from __future__ import annotations

from server import db
from server.brain import usersetting

URL = "/api/console/settings"


def offered(server):
    return server["admin"].get(URL).json().get("brain_suggestions")


def test_an_open_suggestion_reaches_the_settings_page_with_its_value_and_its_reason(server):
    sid = usersetting.suggest(server["ctx"].conn, "hdd_support", "true", "3 דיסקים מסתובבים נדחים", ("hdd_drives=3",))
    assert offered(server) == {"hdd_support": {"id": sid, "value": "true", "why": "3 דיסקים מסתובבים נדחים"}}


def test_no_suggestion_is_an_empty_answer_not_a_missing_one(server):
    assert offered(server) == {}


def test_adopting_it_takes_it_off_the_page(server):
    usersetting.suggest(server["ctx"].conn, "hdd_support", "true", "הצעה")
    assert "hdd_support" in offered(server)
    assert server["admin"].post(URL, json={"hdd_support": "true"}).status_code == 200
    assert offered(server) == {}


def test_choosing_another_value_takes_it_off_too(server):
    usersetting.suggest(server["ctx"].conn, "min_free_gb", "40", "הצעה")
    assert offered(server)["min_free_gb"]["value"] == "40"
    assert server["admin"].post(URL, json={"min_free_gb": "35"}).status_code == 200
    assert offered(server) == {}


def test_a_value_the_setting_got_some_other_way_is_not_offered(server):
    usersetting.suggest(server["ctx"].conn, "min_free_gb", "40", "הצעה")
    db.set_setting(server["ctx"].conn, "min_free_gb", "40")
    assert offered(server) == {}


def test_the_newest_open_suggestion_of_a_key_is_the_one_offered(server):
    conn = server["ctx"].conn
    usersetting.suggest(conn, "min_free_gb", "40", "ישנה")
    newest = usersetting.suggest(conn, "min_free_gb", "50", "חדשה")
    assert offered(server) == {"min_free_gb": {"id": newest, "value": "50", "why": "חדשה"}}


def test_only_an_admin_reads_the_settings(server):
    usersetting.suggest(server["ctx"].conn, "hdd_support", "true", "הצעה")
    assert server["deploy"].get(URL).status_code == 403
