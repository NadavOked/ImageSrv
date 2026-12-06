"""#3935 (mockup 15, owner 01/12): the server's own screen says when ``imagesrv-esp-sync``
did not get an update of GRUB or shim onto every drive.

The hook that runs the script exits 0 on purpose, so the failure is a line on stderr and
nothing else -- unless something reads what the script wrote (``esp-sync.state``).

* ``data.esp_sync_state`` -- no file = it never ran (nothing claimed); a file that is there
  and cannot be read is "unchecked", never "ok" (principle 5).
* ``view`` -- an orange card, an orange tag beside the version, a fourth service row, and a
  counter that counts the rows that are there ("3 מתוך 4", not "3 מתוך 3" over four rows).
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from server.dcui import samples, view
from server.dcui.data import (ESP_SYNC_FAILED, ESP_SYNC_OK, ESP_SYNC_UNCHECKED, EspSync,
                              ServiceState, esp_sync_state)

LATER = view.Extras(uptime_seconds=240, secondaries=("HAIFA",))


def _write(tmp_path: Path, text: str) -> Path:
    (tmp_path / "esp-sync.state").write_text(text, encoding="utf-8", newline="\n")
    return tmp_path


# ---- the data ----------------------------------------------------------------------

def test_no_state_file_means_it_never_ran_and_nothing_is_claimed(tmp_path):
    assert esp_sync_state(tmp_path) is None


@pytest.mark.parametrize(("text", "want"), [
    ("result=ok\nat=1\nesps=2\nfailed=\n", EspSync(ESP_SYNC_OK, 2)),
    ("result=failed\nat=1\nesps=2\nfailed=2\n", EspSync(ESP_SYNC_FAILED, 2, (2,))),
    ("result=failed\nat=1\nesps=3\nfailed=1,3\n", EspSync(ESP_SYNC_FAILED, 3, (1, 3))),
    ("result=unchecked\nat=1\nesps=2\nfailed=\n", EspSync(ESP_SYNC_UNCHECKED, 2)),
])
def test_what_the_script_wrote_is_what_is_read(tmp_path, text, want):
    assert esp_sync_state(_write(tmp_path, text)) == want


@pytest.mark.parametrize("text", [
    "",                                                     # empty
    "result=fine\nesps=2\nfailed=\n",                      # a word nobody wrote
    "result=failed\nesps=2\nfailed=\n",                    # failed, and no drive named
    "result=failed\nesps=2\nfailed=5\n",                   # a drive that is not there
    "result=ok\nesps=2\nfailed=1\n",                       # ok, and a drive named
    "result=failed\nesps=two\nfailed=1\n",                 # not a number
    "result=failed\nesps=2\nfailed=1,x\n",
])
def test_a_file_that_cannot_be_trusted_is_unchecked_never_ok(tmp_path, text):
    assert esp_sync_state(_write(tmp_path, text)) == EspSync(ESP_SYNC_UNCHECKED)


def test_collect_snapshot_carries_it():
    text = (Path(__file__).resolve().parent.parent / "server" / "dcui" / "data.py").read_text(encoding="utf-8")
    body = text[text.index("def collect_snapshot("):text.index("def demo_snapshot(")]
    assert "esp_sync=esp_sync_state(data_dir)," in body


# ---- the view ------------------------------------------------------------------------

def _frame(snapshot, extras=LATER) -> str:
    runtime = samples._runtime(snapshot, extras)
    return view.render(runtime, samples.NOW, samples.NOW, samples.CLOCK, samples.TODAY, 47)


def _records(frame: str) -> list[list[str]]:
    return [line.split("\t") for line in frame.rstrip("\n").split("\n")]


def _first(frame: str, kind: str) -> list[str]:
    return next(rec for rec in _records(frame) if rec[0] == kind)


def _probs(frame: str) -> list[list[str]]:
    return [rec for rec in _records(frame) if rec[0] == "prob"]


def _services(frame: str) -> tuple[list[str], list[list[str]]]:
    """The services tile record and the rows under it (up to the next tile)."""
    recs = _records(frame)
    at = next(i for i, r in enumerate(recs) if r[0] == "tile" and r[1] == "שירותים")
    rows = []
    for rec in recs[at + 1:]:
        if rec[0] == "tile":
            break
        rows.append(rec)
    return recs[at], rows


FAILED = replace(samples.PRIMARY, esp_sync=EspSync(ESP_SYNC_FAILED, 2, (2,)))


def test_a_failed_update_is_one_orange_card_with_the_mockups_words():
    frame = _frame(FAILED)
    (prob,) = _probs(frame)
    assert prob[1] == "warn" and prob[3] == "עדכון האתחול (\u2068imagesrv-esp-sync\u2069) נכשל"
    assert prob[4] == ("הקובץ שמעלה את השרת (GRUB או shim) נשאר בגרסה הישנה בכונן 2 מתוך 2. "
                       "השרת ממשיך לעלות כרגיל.")
    assert "imagesrv-esp-sync" in prob[5] and "לפתוח קריאה" in prob[5]
    hero = _first(frame, "hero")
    assert hero[1:3] == ["warn", "השרת דורש טיפול · בעיה אחת"]
    assert hero[3] == "עדכון אבטחה של האתחול <b>לא הגיע</b> לכל הכוננים."
    assert _first(frame, "hdr")[7] == "עדכון האתחול נכשל"


def test_the_service_table_has_its_row_and_the_counter_counts_four():
    tile, rows = _services(_frame(FAILED))
    assert [r[1] for r in rows] == ["imagesrv-server", "dnsmasq", "nftables", "imagesrv-esp-sync"]
    esp = rows[-1]
    assert esp[3] == "עדכון קבצי האתחול בכל הכוננים"
    assert esp[5] == "נכשל (כונן 2: הקובץ שונה מהחבילה)"
    assert esp[6:9] == ["warn", "נכשל", "warn"]
    assert tile[2:4] == ["warn", "3 מתוך 4"]              # not "3 מתוך 3" over four rows


def test_two_drives_are_named_in_the_row_and_the_card():
    both = replace(samples.PRIMARY, esp_sync=EspSync(ESP_SYNC_FAILED, 2, (1, 2)))
    frame = _frame(both)
    assert _services(frame)[1][-1][5] == "נכשל (כוננים 1, 2: הקובץ שונה מהחבילה)"
    assert "בכוננים 1, 2 מתוך 2." in _probs(frame)[0][4]


def test_a_healthy_or_never_run_server_is_as_before_three_rows_and_no_tag():
    for esp in (None, EspSync(ESP_SYNC_OK, 2)):
        frame = _frame(replace(samples.PRIMARY, esp_sync=esp))
        tile, rows = _services(frame)
        assert len(rows) == 3 and not _probs(frame), esp
        assert _first(frame, "hdr")[7] == ""
        assert tile[2:4] == ["ok", "3 מתוך 3"]


def test_a_state_nobody_could_check_is_its_own_orange_card_not_fine():
    frame = _frame(replace(samples.PRIMARY, esp_sync=EspSync(ESP_SYNC_UNCHECKED)))
    (prob,) = _probs(frame)
    assert prob[1] == "warn" and "לא הצלחנו לבדוק" in prob[3]
    assert _first(frame, "hdr")[7] == "עדכון האתחול לא נבדק"
    tile, rows = _services(frame)
    assert rows[-1][6:8] == ["warn", "לא נבדק"]
    assert tile[2:4] == ["warn", "לא הכול נבדק"]            # "not checked" never reads as "3 of 4"


def test_it_never_turns_the_header_red_and_a_red_service_still_comes_first():
    down = replace(FAILED, services=dict(samples.UP) | {"dnsmasq": ServiceState("failed", "enabled")})
    frame = _frame(down)
    assert [p[1] for p in _probs(frame)] == ["bad", "warn"]
    assert _first(frame, "hero")[1] == "bad"
    only = _frame(FAILED)
    assert _first(only, "hero")[1] == "warn" and _first(only, "sb")[1:3] == ["warn", "דורש טיפול · 1"]


def test_the_clock_tag_keeps_the_header_chip_when_both_are_due():
    both = replace(FAILED, clock="unsynced", clock_server="10.44.0.250")
    frame = _frame(both)
    assert _first(frame, "hdr")[7] == "השעון לא מסונכרן"
    assert len(_probs(frame)) == 2                          # the second problem is still a card
