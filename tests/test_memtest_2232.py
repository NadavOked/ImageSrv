"""#2232 (פרוסה 1): בדיקת זיכרון (memtest86+) באתחול הבא, פעם אחת -- הכרעת נדב 01/12: להחזיר את memtest; השרת (GRUB) מזהה UEFI או BIOS.

מחולל התפריט: דגל `memtest` בתשובה של מכונה רשומה = ערך memtest86+ יחיד, אוטומטי, עם שני מסלולים לפי `$grub_platform`, נפילה לדיסק, ובלי שורת קרנל.
`server/agent/memtest`: בקשה פעם אחת (יורדת לפני שהדגל ניתן), פוקעת, לא עוקפת עבודה, ודורשת קבצים שתואמים ל-`memtest.sha256`.
"""

from __future__ import annotations

import hashlib

import pytest

from boot.grub_menu import AGENT, LOCAL, MEMTEST, GrubConfig, decide, render
from conftest import hello_body  # noqa: F401  (טוען את ה-fixtures)
from server.agent import memtest
from server.agent.hello import make_resolver

CFG = GrubConfig(server_base="http://10.44.12.10:7712")
MAC = "aa:bb:cc:00:00:31"
ANSWER = {"schema": 1, "known": True, "role": "build", "task": None, "session": None, "memtest": True}


def text(answer) -> str:
    return render(answer, CFG)


# --- מחולל התפריט -------------------------------------------------------------------


def test_the_flag_on_a_known_machine_is_the_memtest_decision():
    d = decide(ANSWER)
    assert (d.action, d.code) == (MEMTEST, "memtest") and d.offer_local


@pytest.mark.parametrize("extra, action", [
    ({"task": {"id": "tsk_1"}}, AGENT),                              # עבודה של הסוכן קודמת
    ({"session": {"state": "running"}}, AGENT),
    ({"known": False}, LOCAL),                                       # מכונה לא רשומה לא נוגעים בה
    ({"schema": 2}, LOCAL),
])
def test_other_decisions_win_over_the_flag(extra, action):
    assert decide({**ANSWER, **extra}).action == action


def test_the_entry_is_one_hidden_automatic_entry_with_a_way_to_the_disk():
    out = text(ANSWER)
    assert "# decision: memtest" in out
    assert "set default=memtest" in out and "set timeout=0" in out and "set timeout_style=hidden" in out
    assert out.count("menuentry ") == 2 and "--id memtest" in out and "--id local" in out
    assert "try_local" in out                                        # כשל בטעינה נופל לדיסק (עיקרון 1)


def test_grub_picks_efi_or_bios_by_itself_and_loads_each_over_http():
    entry = text(ANSWER).split("--id memtest {", 1)[1].split("--id local", 1)[0]
    assert 'if [ "$grub_platform" = "efi" ]; then' in entry
    efi, bios = entry.split(chr(10) + "    else" + chr(10))
    assert "chainloader (http,10.44.12.10:7712)/boot/memtest.efi" in efi
    assert "linux16 (http,10.44.12.10:7712)/boot/memtest.bin" in bios
    assert "memtest.bin" not in efi and "memtest.efi" not in bios


def test_the_kernel_line_is_clean_and_the_file_is_ascii():
    out = text(ANSWER)
    assert "imagesrv." not in out and "linux (" not in out           # עיקרון 2: שורת הקרנל נקייה
    out.encode("ascii")


def test_a_cloner_has_no_local_entry_to_fall_back_to():
    out = text({**ANSWER, "role": "cloner"})
    assert "--id local" not in out and "try_local" not in out and "--id memtest" in out


def test_without_the_flag_nothing_of_memtest_is_in_the_file():
    out = text({k: v for k, v in ANSWER.items() if k != "memtest"})
    assert "memtest" not in out


# --- השרת: בקשה פעם אחת -------------------------------------------------------------


def boot_dir(tmp_path, *, good=True):
    d = tmp_path / "boot"
    d.mkdir()
    blobs = {"memtest.efi": b"EFI-bytes", "memtest.bin": b"BIN-bytes"}
    for name, data in blobs.items():
        (d / name).write_bytes(data)
    sums = {n: hashlib.sha256(b if good else b"other").hexdigest() for n, b in blobs.items()}
    (d / "memtest.sha256").write_text("".join(f"{h}  {n}\n" for n, h in sums.items()), encoding="ascii")
    return d


@pytest.fixture()
def conn(server):
    return server["ctx"].conn


def test_one_request_gives_the_flag_once_and_is_then_gone(conn, tmp_path):
    d = boot_dir(tmp_path)
    assert memtest.arm(conn, MAC) is None and memtest.armed(conn, MAC)
    first = memtest.offer(conn, MAC, {"known": True, "task": None, "session": None}, d)
    assert first["memtest"] is True and not memtest.armed(conn, MAC)
    assert "memtest" not in memtest.offer(conn, MAC, {"known": True}, d)      # האתחול הבא רגיל


def test_a_bad_mac_is_refused_and_nothing_is_written(conn):
    assert memtest.arm(conn, "not-a-mac") and not memtest.armed(conn, "not-a-mac")


def test_no_request_no_flag(conn, tmp_path):
    answer = {"known": True}
    assert memtest.offer(conn, MAC, answer, boot_dir(tmp_path)) is answer


def test_the_request_waits_for_a_machine_with_a_task_or_a_session(conn, tmp_path):
    d = boot_dir(tmp_path)
    memtest.arm(conn, MAC)
    busy = {"known": True, "task": {"id": "t"}}
    assert memtest.offer(conn, MAC, busy, d) is busy and memtest.armed(conn, MAC)
    live = {"known": True, "session": {"state": "open"}}
    assert memtest.offer(conn, MAC, live, d) is live and memtest.armed(conn, MAC)


def test_an_unknown_machine_never_gets_it(conn, tmp_path):
    memtest.arm(conn, MAC)
    answer = {"known": False}
    assert memtest.offer(conn, MAC, answer, boot_dir(tmp_path)) is answer


def test_a_request_older_than_an_hour_expires_without_a_flag(conn, tmp_path):
    memtest.arm(conn, MAC, now="2026-12-01T10:00:00")
    answer = {"known": True}
    out = memtest.offer(conn, MAC, answer, boot_dir(tmp_path), now="2026-12-01T11:00:01")
    assert out is answer and not memtest.armed(conn, MAC, now="2026-12-01T10:30:00")


@pytest.mark.parametrize("breakage", ["no-dir", "no-sums", "wrong-sum", "missing-bin"])
def test_without_a_verified_binary_there_is_no_flag_and_the_request_is_dropped(conn, tmp_path, breakage):
    d = boot_dir(tmp_path, good=breakage != "wrong-sum")
    if breakage == "no-sums":
        (d / "memtest.sha256").unlink()
    if breakage == "missing-bin":
        (d / "memtest.bin").unlink()
    target = None if breakage == "no-dir" else d
    memtest.arm(conn, MAC)
    answer = {"known": True}
    assert memtest.offer(conn, MAC, answer, target) is answer
    assert memtest.unavailable(target)
    assert get_armed(conn) is False


def get_armed(conn) -> bool:
    return memtest.armed(conn, MAC)


def test_a_request_that_cannot_be_removed_is_not_served(conn, tmp_path, monkeypatch):
    """הדגל בלי שהשורה ירדה = memtest בכל אתחול, לצמיתות."""
    d = boot_dir(tmp_path)
    memtest.arm(conn, MAC)
    monkeypatch.setattr(memtest, "cancel", lambda c, m: False)
    answer = {"known": True}
    assert memtest.offer(conn, MAC, answer, d) is answer


def test_the_resolver_serves_it_once_on_a_real_menu_request(server, tmp_path):
    ctx = server["ctx"]
    assert server["admin"].post("/api/console/machines", json={
        "mac": MAC, "name": "build-31", "group_id": "grp_BUILD"}).status_code == 200
    d = boot_dir(tmp_path)
    resolve = make_resolver(ctx.conn, ctx.library, ctx.store, "http://10.44.12.10:7712",
                            memtest_offer=lambda c, mac, answer: memtest.offer(c, mac, answer, d))
    assert "memtest" not in resolve(MAC, "10.44.12.55")
    memtest.arm(ctx.conn, MAC)
    assert resolve(MAC, "10.44.12.55")["memtest"] is True
    assert "memtest" not in resolve(MAC, "10.44.12.55")
