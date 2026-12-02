"""#3569 (mockup bundle B, item 3, approved 01/12): the wave that waits for cloners. The behaviour is `deploy_room_page.test.cjs` (node);
this is the contract the queue can run: the header pill and note name who is missing, the one start action is "התחל עכשיו" (no count),
the tile of a cloner the wave waits for says "מחכה לחיבור", and the countdown comes from the server's `wait.remaining_s` only."""
from console_src import console_js


def test_header_and_note_say_who_the_wave_waits_for_and_the_button_is_start_now():
    js = console_js()
    assert "function roomWaiting(r, kids)" in js
    assert "ממתין למשכפלים · ${waiting.up} מתוך ${waiting.total} מחוברים" in js
    assert '<button class="btn primary" onclick="startWave()">התחל עכשיו</button>' in js, "one name, no count of ready drawers"
    assert "התחל גל (" not in js and "התחל בכל זאת (" not in js, "the old counted labels are gone"
    assert '<button class="btn danger" onclick="stopRoom()">עצור סבב…</button>' in js, "a verb (consistency rule)"
    assert "הגל ממתין למשכפלים:" in js and "אפשר להתחיל עכשיו עם מי שמחובר." in js


def test_countdown_is_the_servers_and_only_when_it_keeps_it():
    js = console_js()
    assert "r.wait && r.wait.remaining_s != null" in js, "no `wait.remaining_s` (the rule is in shadow): no countdown"
    assert "(כך קבע המוח)" in js
    assert "Date.now" not in js[js.index("function roomWaiting(r, kids)"):js.index("function roomWaveHint1(r)")], "no client clock"


def test_tile_of_a_cloner_the_wave_waits_for():
    js = console_js()
    assert 'UI.pill("info", "מחכה לחיבור")' in js and '"הגל יתחיל כשיתחבר"' in js
