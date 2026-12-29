"""#5339: חוט הקבלה של המקלט אינו נחסם על כתיבת קובצי המצב.

`state` ו-`state.backlog` נכתבים כקובץ זמני שמשנים לו שם מעל הקודם, ו-rename מעל קובץ קיים ממתין
לנתונים שלו (ext4 `auto_da_alloc`): תחת writeback זה 1-2 שניות. חוט קבלה שנעצר כל כך מאבד את מה
שחוצץ הסוקט מחזיק, וביחד איתו את חבילת ה-END -- המקלט יוצא `stalled`. בייצור הקבצים יושבים על tmpfs
(`/run/imagesrv`), ולכן זה נמוך; הטסט הזה מוכיח שהמנוע עצמו אינו תלוי בכך.

הדיסק האיטי כאן הוא צינור (FIFO) במקום הקובץ הזמני: `fopen(..., "w")` עליו ממתין עד שמישהו קורא,
כמה זמן שנרצה, ובלי תלות בכונן, ב-writeback או בעומס. כל עוד איש לא קורא, מקלט שהחוט שלו נתקע שם לא
קולט כלום; מקלט שכותב ב-keeper משלים את התמונה לדיסק, וה-keeper משתחרר רק כשהטסט פותח את הצינור.
"""

from __future__ import annotations

import os
import stat
import time

import pytest

import chunkcast_rig as C
from native import requires_native

pytestmark = requires_native("gcc", "zstd", posix=True, why="chunkcast צריך gcc, libzstd ו-zstd")


@pytest.fixture(scope="module")
def cc(tmp_path_factory):
    return C.build_binaries(tmp_path_factory.mktemp("chunkcast-bin"))


@pytest.fixture(scope="module")
def img(cc, tmp_path_factory):
    """4.5 חתיכות; 0 ו-2 אינן נדחסות, כך שהזרם ארוך בהרבה מחוצץ הסוקט (2MiB)."""
    return C.build(tmp_path_factory.mktemp("img"), cc / "fanout", noisy=(0, 2))


@pytest.mark.parametrize("held", ["state.tmp", "state.backlog.tmp"])
def test_a_state_file_that_cannot_be_written_does_not_stop_the_receive_thread(cc, img, tmp_path, held):
    state, disk = tmp_path / "state", img.blank(tmp_path / "a.disk")
    os.mkfifo(tmp_path / held)                      # the write of this file waits for a reader
    session, port = C.new_session(), C.free_port()
    r = C.recv(cc, img, [disk], f"127.0.0.1:{port}", session, state, tag=tmp_path / "recv", stall_s=30)
    s = C.send(cc, img, f"127.0.0.1:{port}", session, tag=tmp_path / "send")
    reader, want = None, img.expected()
    try:
        end = time.monotonic() + 20
        while disk.read_bytes() != want and time.monotonic() < end:
            time.sleep(0.1)
        assert disk.read_bytes() == want, (
            f"the receive thread is held by the write of {held}: the stream was not taken\n{r.log()}")
        reader = os.open(tmp_path / held, os.O_RDONLY | os.O_NONBLOCK)    # let the writer through
        assert r.wait(30) == 0, r.log()
        assert s.wait(30) == 0, s.log()
        assert "pass complete" in r.out.read_text(), r.log()
        last = state
        if stat.S_ISFIFO(state.stat().st_mode):
            # the held write was the last one: the FIFO itself was renamed into place and the words are in its pipe.
            # Reading the path would wait for a writer that has already exited.
            last = tmp_path / "state.last"
            last.write_bytes(os.read(reader, 1 << 16))
        assert C.state_of(last)[str(disk)]["durable"] == set(range(img.n))
    finally:
        if reader is not None:
            os.close(reader)
        for run in (r, s):
            if run.process.poll() is None:
                run.process.kill()
                run.process.wait()
