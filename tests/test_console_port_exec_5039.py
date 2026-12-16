"""#5039 (שלב 4 של #2445): מבצע ההחלפה של פורט הקונסולה, על `Listeners` אמיתי ועל סוקטים אמיתיים בלולאת loopback.

שלושה מצבים נבדקים על הסוקט עצמו (bind מצליח = שוחרר, connect מצליח = מאזין): פתיחה לצד הישן, אישור, ופקיעה. ועוד: אתחול באמצע
(`recover_on_boot` ויחידת ההחזרה העצמאית), וסירובים שלא פותחים כלום. אף פורט ייצור אינו נתפס: הפורטים נבחרים על ידי המערכת.
"""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
uvicorn = pytest.importorskip("uvicorn")

from server.net import (console_port_exec, console_port_rollback, console_port_state, console_port_swap_state,  # noqa: E402
                        console_port_swap, ports)

LOOP = "127.0.0.1"


async def _app(scope, receive, send):
    if scope["type"] != "http":
        return
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": b"ok"})


def free_port() -> int:
    with socket.socket() as s:
        s.bind((LOOP, 0))
        return s.getsockname()[1]


def can_bind(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind((LOOP, port))
        except OSError:
            return False
        return True


def can_connect(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        try:
            s.connect((LOOP, port))
        except OSError:
            return False
        return True


def factory(port: int):
    return lambda: uvicorn.Server(uvicorn.Config(_app, host=LOOP, port=port, log_level="warning", lifespan="off"))


def until(predicate, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "timed out waiting"
        time.sleep(0.02)


class Rig:
    """`Listeners` אמיתי בלולאה בתהליכון, ומבצע אמיתי מעליו; השעון והיומן מוזרקים."""

    def __init__(self, state_dir: Path, *, round_active=False, guard=(True, "active")):
        self.old = free_port()
        self.clock = {"t": 1000.0}
        self.rows: list[tuple[str, str]] = []
        self.committed: list[int] = []
        self.state_dir = state_dir
        self.mgr = ports.Listeners()
        self.mgr.add("http_console", [factory(self.old)], port=self.old, hosts=[LOOP])
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.done = asyncio.run_coroutine_threadsafe(self.mgr.serve(lambda pid: True), self.loop)
        until(lambda: self.mgr.is_open("http_console"))
        self.busy = {"round": round_active}
        self.swap = console_port_exec.ConsolePortSwap(
            self.mgr, state_dir,
            factories_for=lambda port: ([factory(port)], [LOOP]),
            round_active=lambda: self.busy["round"],
            in_use=lambda p: not can_bind(p),
            guard_active=lambda: guard,
            journal=lambda ev, detail: self.rows.append((ev, detail)),
            on_commit=self.committed.append,
            mono=lambda: self.clock["t"], boot=lambda: "boot-A")

    def close(self) -> None:
        self.swap._finish(None)         # noqa: SLF001 -- מבטל את הטיימר של המבצע
        self.mgr.stop()
        self.done.result(15)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)

    def events(self) -> list[str]:
        return [e for e, _ in self.rows]


@pytest.fixture()
def rig(tmp_path):
    made = []

    def make(**kw):
        r = Rig(tmp_path / "netcfg", **kw)
        made.append(r)
        return r

    yield make
    for r in made:
        r.close()


def test_start_opens_the_new_port_next_to_the_old_one_and_keeps_the_old_open(rig):
    r, new = rig(), free_port()
    verdict = r.swap.start(new)
    assert verdict.ok, verdict.reason
    assert can_connect(new) and can_connect(r.old)              # שני המאזינים חיים
    assert r.mgr.spec("http_console")["port"] == r.old
    assert console_port_swap_state.read_swap(r.state_dir).new == new   # סמן על הדיסק לפני האישור
    assert console_port_swap_state.read_port(r.state_dir) is None      # והפורט השמור לא נגע
    assert r.swap.pending()["new"] == new
    assert r.events() == ["console_port_swap_begin"]


def test_a_request_on_the_new_port_commits_closes_the_old_and_persists_the_port(rig):
    r, new = rig(), free_port()
    assert r.swap.start(new).ok
    decision = r.swap.confirm(new)
    assert decision.action == console_port_swap.COMMIT
    assert can_bind(r.old) and not can_bind(new) and can_connect(new)   # הישן שוחרר, החדש חי
    assert r.mgr.spec("http_console")["port"] == new and r.mgr.is_open("http_console")
    assert "http_console_swap" not in r.mgr.ids()
    assert console_port_swap_state.read_port(r.state_dir) == new
    assert not console_port_swap_state.swap_exists(r.state_dir)
    assert r.committed == [new] and r.swap.pending() is None
    assert r.events() == ["console_port_swap_begin", "console_port_swap_commit"]


@pytest.mark.parametrize("arrived", ["old", None])
def test_a_request_on_the_old_port_or_of_unknown_port_is_not_a_confirmation(rig, arrived):
    r, new = rig(), free_port()
    assert r.swap.start(new).ok
    decision = r.swap.confirm(r.old if arrived == "old" else None)
    assert decision.action == console_port_swap.KEEP
    assert can_connect(r.old) and can_connect(new)
    assert console_port_swap_state.swap_exists(r.state_dir) and console_port_swap_state.read_port(r.state_dir) is None


def test_without_a_confirmation_the_window_expiry_closes_the_new_port_and_the_old_stays(rig):
    r, new = rig(), free_port()
    assert r.swap.start(new).ok
    r.clock["t"] += console_port_swap.WINDOW_S - 1
    r.swap.tick()
    assert can_connect(new)                                     # עוד בתוך החלון
    r.clock["t"] += 2
    r.swap.tick()
    assert can_bind(new) and can_connect(r.old)                 # החדש שוחרר, הישן חי
    assert not console_port_swap_state.swap_exists(r.state_dir) and console_port_swap_state.read_port(r.state_dir) is None
    assert r.swap.pending() is None and r.mgr.ids() == ["http_console"]
    assert r.rows[-1][0] == "console_port_swap_rollback" and "reason=expired" in r.rows[-1][1]


def test_a_confirmation_after_the_window_rolls_back_instead_of_committing(rig):
    r, new = rig(), free_port()
    assert r.swap.start(new).ok
    r.clock["t"] += console_port_swap.WINDOW_S + 1
    decision = r.swap.confirm(new)
    assert decision.action == console_port_swap.ROLLBACK
    until(lambda: can_bind(new))                                # ההחזרה רצה ברקע, לא בתוך הבקשה
    assert can_connect(r.old) and console_port_swap_state.read_port(r.state_dir) is None
    assert r.committed == []


def test_a_port_that_could_not_be_saved_is_not_confirmed(rig, tmp_path, monkeypatch):
    r, new = rig(), free_port()
    assert r.swap.start(new).ok
    monkeypatch.setattr(console_port_swap_state, "write_port", lambda d, p: "disk full")
    decision = r.swap.confirm(new)
    assert decision.action == console_port_swap.ROLLBACK and decision.reason == "persist_failed"
    until(lambda: can_bind(new))
    assert can_connect(r.old) and r.committed == []


def test_refusals_open_nothing_and_write_no_marker(rig, tmp_path):
    busy = rig(round_active=True)
    new = free_port()
    verdict = busy.swap.start(new)
    assert not verdict.ok and "סבב" in verdict.reason
    assert can_bind(new) and not console_port_swap_state.swap_exists(busy.state_dir)

    unarmed = rig(guard=(False, "inactive"))
    verdict = unarmed.swap.start(new)
    assert not verdict.ok and "ההחזרה האוטומטית" in verdict.reason
    assert can_bind(new) and not console_port_swap_state.swap_exists(unarmed.state_dir)

    for port in (7700, 7712, "443x", 0):                        # פורטי שרת-התחנות והבין-שרתי, ולא מספר
        assert not rig().swap.start(port).ok


def test_a_marker_that_cannot_be_written_is_a_refusal_not_an_unguarded_swap(rig, tmp_path):
    r, new = rig(), free_port()
    (tmp_path / "netcfg").write_text("a file where the state directory should be")
    verdict = r.swap.start(new)
    assert not verdict.ok and "לא ניתן לכתוב" in verdict.reason
    assert can_bind(new) and r.mgr.ids() == ["http_console"]


def test_the_new_port_being_taken_leaves_everything_as_it_was(rig):
    r = rig()
    squatter = socket.socket()
    squatter.bind((LOOP, 0))
    squatter.listen(1)
    try:
        verdict = r.swap.start(squatter.getsockname()[1])
        assert not verdict.ok
        assert can_connect(r.old) and not console_port_swap_state.swap_exists(r.state_dir)
    finally:
        squatter.close()


def test_a_second_swap_while_one_waits_is_refused(rig):
    r = rig()
    assert r.swap.start(free_port()).ok
    verdict = r.swap.start(free_port())
    assert not verdict.ok and "ממתינה" in verdict.reason


# --- אתחול באמצע ---------------------------------------------------------------------------------------------


def _marker(state_dir, *, boot="boot-A", deadline=1060.0, old=443, new=8444):
    assert console_port_swap_state.write_swap(state_dir, console_port_swap.Swap(old, new, deadline, boot)) is None


def test_recover_on_boot_clears_a_marker_nobody_can_confirm_and_journals_it(tmp_path):
    _marker(tmp_path)
    rows: list = []
    console_port_exec.recover_on_boot(tmp_path, lambda e, d: rows.append((e, d)))
    assert not console_port_swap_state.swap_exists(tmp_path)
    assert rows == [("console_port_swap_rollback", "443<-8444 reason=restart")]
    assert console_port_swap_state.read_port(tmp_path) is None       # השרת עולה על הפורט הידוע, לא על החדש


def test_recover_on_boot_clears_an_unreadable_marker_and_turns_the_crumb_into_a_row(tmp_path):
    (tmp_path / console_port_swap_state.SWAP_NAME).write_text("{not json")
    console_port_swap_state.write_crumb(tmp_path, reason="boot", old=443, new=8444)
    rows: list = []
    console_port_exec.recover_on_boot(tmp_path, lambda e, d: rows.append((e, d)))
    assert not console_port_swap_state.swap_exists(tmp_path) and console_port_swap_state.take_crumb(tmp_path) is None
    assert [d for _e, d in rows][-1] == "unreadable marker" and "by imagesrv-consoleport-rollback" in rows[0][1]


def test_the_standalone_unit_rolls_back_an_expired_marker_of_a_previous_boot_without_a_restart(tmp_path):
    _marker(tmp_path, boot="boot-A")
    restarts: list = []
    result = console_port_rollback.run_once(tmp_path, mono=5.0, boot="boot-B", restart=lambda: restarts.append(1) or True)
    assert result == "rolled-back:boot" and restarts == []
    assert not console_port_swap_state.swap_exists(tmp_path)
    assert console_port_swap_state.take_crumb(tmp_path)["reason"] == "boot"


def test_the_standalone_unit_restarts_the_server_when_the_in_process_timer_never_fired(tmp_path):
    _marker(tmp_path, boot="boot-A", deadline=1060.0)
    restarts: list = []
    assert console_port_rollback.run_once(tmp_path, mono=1061.0, boot="boot-A",
                                          restart=lambda: restarts.append(1) or True) == "rolled-back:expired"
    assert restarts == [1] and not console_port_swap_state.swap_exists(tmp_path)
    # restart שנכשל אינו "הוחזר"
    _marker(tmp_path, boot="boot-A", deadline=1060.0)
    assert console_port_rollback.run_once(tmp_path, mono=1061.0, boot="boot-A", restart=lambda: False).startswith("failed:")


def test_the_standalone_unit_leaves_a_live_marker_and_an_absent_one_alone(tmp_path):
    assert console_port_rollback.run_once(tmp_path, mono=1.0, boot="boot-A") == "none"
    _marker(tmp_path, boot="boot-A", deadline=1060.0)
    assert console_port_rollback.run_once(tmp_path, mono=1000.0, boot="boot-A") == "waiting"
    assert console_port_swap_state.swap_exists(tmp_path)


def test_the_standalone_unit_removes_an_unreadable_marker_with_a_crumb(tmp_path):
    (tmp_path / console_port_swap_state.SWAP_NAME).write_text("garbage")
    assert console_port_rollback.run_once(tmp_path, mono=1.0, boot="boot-A") == "rolled-back:unreadable"
    assert not console_port_swap_state.swap_exists(tmp_path) and console_port_swap_state.take_crumb(tmp_path)["reason"] == "unreadable"


def test_the_saved_port_is_read_only_when_it_is_a_valid_port(tmp_path):
    assert console_port_swap_state.read_port(tmp_path) is None
    console_port_swap_state.write_port(tmp_path, 8444)
    assert console_port_swap_state.read_port(tmp_path) == 8444
    (tmp_path / console_port_swap_state.PORT_NAME).write_text('{"schema": 1, "port": 99999}')
    assert console_port_swap_state.read_port(tmp_path) is None
    (tmp_path / console_port_swap_state.PORT_NAME).write_text('{"schema": 1, "port": true}')
    assert console_port_swap_state.read_port(tmp_path) is None


# --- היחידה העצמאית והמתקין -----------------------------------------------------------------------------------

REPO = Path(__file__).resolve().parents[1]


def test_the_unit_runs_the_standalone_module_on_the_servers_state_directory_and_the_installer_arms_it():
    unit = (REPO / "deploy" / "imagesrv-consoleport-rollback.service").read_text(encoding="utf-8")
    timer = (REPO / "deploy" / "imagesrv-consoleport-rollback.timer").read_text(encoding="utf-8")
    installer = (REPO / "deploy" / "setup-boot-server.sh").read_text(encoding="utf-8")
    assert "-m server.net.console_port_rollback --state-dir /var/lib/imagesrv/netcfg" in unit   # אותה תיקייה כמו #56
    assert "OnBootSec=0" in timer and "OnUnitActiveSec=10s" in timer
    assert "Unit=imagesrv-consoleport-rollback.service" in timer
    assert "imagesrv-consoleport-rollback.service" in installer and "imagesrv-consoleport-rollback.timer" in installer
    assert "systemctl enable --now imagesrv-consoleport-rollback.timer" in installer
    assert console_port_exec.TIMER == "imagesrv-consoleport-rollback.timer"           # מה שה-endpoint בודק שפעיל


# -- #5040: the DCUI reads <data-dir>/console-port (console_port_state); it must follow a confirmed swap and stay put on a rollback --

def test_the_dcui_port_file_shows_the_new_port_only_after_the_swap_is_confirmed(rig, tmp_path):
    r, new = rig(), free_port()
    console_port_state.write(tmp_path, r.old)                         # what the server wrote at its start
    assert r.swap.start(new).ok
    assert console_port_state.read(tmp_path) == r.old                 # waiting for the confirmation: the old address is still the true one
    assert r.swap.confirm(new).action == console_port_swap.COMMIT
    assert console_port_state.read(tmp_path) == new                   # the DCUI now builds its address from the new port
    assert console_port_swap_state.read_port(r.state_dir) == new      # the same value the server reads at its next start


def test_the_dcui_port_file_shows_the_old_port_after_a_rollback(rig, tmp_path):
    r, new = rig(), free_port()
    console_port_state.write(tmp_path, r.old)
    assert r.swap.start(new).ok
    r.clock["t"] += console_port_swap.WINDOW_S + 1
    r.swap.tick()
    until(lambda: not can_connect(new))
    assert console_port_state.read(tmp_path) == r.old
    assert "console_port_swap_dcui_unwritten" not in r.events()


def test_a_dcui_file_that_cannot_be_written_does_not_undo_the_swap_and_is_said(rig, tmp_path, monkeypatch):
    r, new = rig(), free_port()
    console_port_state.write(tmp_path, r.old)

    def refuse(data_dir, port):
        raise PermissionError("read-only")
    monkeypatch.setattr(console_port_state, "write", refuse)
    assert r.swap.start(new).ok
    assert r.swap.confirm(new).action == console_port_swap.COMMIT      # the port is saved and listening: the swap stands
    assert console_port_swap_state.read_port(r.state_dir) == new
    assert ("console_port_swap_dcui_unwritten", f"{new}: PermissionError") in r.rows   # and the stale screen is a journal row

