"""#5045 (המשך #4877): שורת `PLANE_NET` השנייה של הגל נלקחה בדיווח ה-`fetching` הראשון, ממה שמחיצה אחת סיימה עד אז. ESP של 10 חתיכות
(7 אבדו) נתנה 700 לאלף ותקרה של 663 kbps, כשהמחיצה הגדולה באותו גל נתנה 69 (ברזל 10/12, `img_3fa17f`).

התיקון: `ChunkEngine._note_wave_net` לא לוקח את השורה עד שהמדגם מגיע ל-`planes.WAVE_NET_MIN_CHUNKS` חתיכות או שכל המעברים הראשונים של הגל
הסתיימו. גל שלא מגיע לאחד מהם נשאר עם שורת `note_send` בלבד (`NOT_MEASURED`), בלי אבדן מומצא.

**בקרה שלילית:** `chunksend.py` חוזר לבסיס -> הדיווח הראשון (ESP) כותב שורה עם `loss_permille=500`: `assert 2 == 1` בטסט הראשון.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server.brain import planes
from test_brain_netpassive_4440 import SS_TWO, conn, proc  # noqa: F401
from test_chunksend_2533 import ALL, Lib, rig, wait_for  # noqa: F401
from test_plane_net_wave_loss_4877 import _rows

import server.brain.netpassive as N
from server.core import ports as product_ports

BIG = 1200          # >= planes.WAVE_NET_MIN_CHUNKS


class _EspThenBig(Lib):
    """Partition 3 is the 10-chunk ESP (sent first); partition 5 is the big one."""

    def __init__(self, root):
        super().__init__(root)
        (root / "p5.data.pcl.zst").write_bytes(b"z" * BIG)
        (root / "p5.data.pcl.zst.idx").write_text(
            f"IMAGESRV-IDX 2 raw 4194304 0 0 - {BIG * 4194304} {BIG} {BIG}\n"
            + "".join(f"{k} 1 {k:016x}\n" for k in range(BIG)), encoding="ascii")

    def get(self, image_id):
        got = super().get(image_id)
        got["partitions"] = [got["partitions"][0], {**got["partitions"][0], "index": 5, "file": "p5.data.pcl.zst",
                                                    "readback_chunks": BIG}]
        return got


def _esp_first(rig, conn, proc, monkeypatch, tmp_path):
    assert BIG >= getattr(planes, "WAVE_NET_MIN_CHUNKS", 1000) > 10    # (getattr: the control run must fail on the row, not on a missing name)
    proc(100)
    N.read(product_ports.AGENT)
    proc(104)
    monkeypatch.setattr(N, "_ss", lambda port: SS_TWO)
    engine = rig.make(lib=_EspThenBig(tmp_path))
    engine.brain_conn = conn
    for mac in rig.members:
        rig.tell(mac, 1, "listening", {mac.upper() + "1": []}, mbps=120)
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    zero = lambda s: {s: 0}  # noqa: E731
    rig.tell("a", 1, "ended", {"A1": ALL}, skipped=zero("A1"))
    rig.tell("b", 1, "ended", {"B1": ALL}, skipped=zero("B1"))
    assert rig.ask("c", 1, {"C1": [[0, 4]]}, skipped=zero("C1")) == {"ok": True, "action": "fetch", "pass": 2, "ranges": [[5, 9]]}
    return engine


def test_a_10_chunk_partition_that_reports_first_does_not_set_the_waves_loss(rig, conn, proc, monkeypatch, tmp_path):
    _esp_first(rig, conn, proc, monkeypatch, tmp_path)
    proc(110)
    for _ in range(3):
        assert rig.tell("c", 2, "fetching", {"C1": [[0, 6]]}) == {"ok": True, "action": "wait"}
    assert len(_rows(conn)) == 1, _rows(conn)                       # `note_send`'s row only: 10 chunks are not the wave's loss


def test_the_row_is_taken_once_the_big_partition_has_ended_and_carries_the_whole_sample(rig, conn, proc, monkeypatch, tmp_path):
    engine = _esp_first(rig, conn, proc, monkeypatch, tmp_path)
    proc(110)
    rig.tell("c", 2, "fetching", {"C1": [[0, 6]]})
    assert len(_rows(conn)) == 1
    assert rig.ask("c", 2, {"C1": ALL})["action"] == "done"
    assert wait_for(lambda: engine.status()["partition"] == 5, 5), engine.status()
    for mac in rig.members:
        rig.tell(mac, 1, "listening", {mac.upper() + "1": []}, part=5)
    assert wait_for(lambda: len(rig.runner.commands) == 2)
    big = [[0, BIG - 1]]
    rig.tell("a", 1, "ended", {"A1": big}, part=5, skipped={"A1": 0})
    rig.tell("b", 1, "ended", {"B1": big}, part=5, skipped={"B1": 0})
    assert rig.ask_part("c", 5, {"C1": [[0, BIG - 101]]}, skipped={"C1": 0})["action"] == "fetch"      # 100 of 1200 lost in the big one
    proc(120)
    assert rig.tell("c", 2, "fetching", {"C1": [[0, BIG - 50]]}, part=5)["action"] == "wait"
    first, second = _rows(conn)
    ev = second["evidence_json"]
    assert f"chunks={10 + BIG}" in ev and "loss_permille=500" not in ev, ev
    assert "loss_permille=" in ev and "unmeasured" not in ev.split("loss_permille=")[1].split(",")[0], ev
