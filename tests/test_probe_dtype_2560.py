"""#2560 -- דיסק מאחורי גשר USB: `probe_disks` קורא SMART עם הרמז שמדפיס
`smartctl --scan-open`, ולא נשאר ב"אין SMART".

מה שנבדק: (1) כשהפתיחה הרגילה נכשלת ויש רמז -- הקריאה חוזרת עם `-d <רמז>` והמונה
נקרא; (2) רמז שגוי נשאר כשל גלוי בשם הסוכן-הרמז, לא "אין שגיאות"; (3) אין שורה לדיסק
= אין ניחוש `sat`; (4) הרמז של דיסק אחר אינו חל; (5) רמז עם תווים זרים נדחה.
smartctl מזויף ב-PATH, כמו ב-test_probe.py.
"""

from __future__ import annotations

from pathlib import Path

from native import requires_native
from test_agent import AGENT, BASH, fake_machine, posix  # noqa: F401 — fixture
from test_probe import _stub, probe_of

pytestmark = requires_native(("bash", BASH))

REPO = Path(__file__).resolve().parent.parent

OK_JSON = '{"ata_smart_error_log": {"summary": {"count": 4}}}'


def _smartctl(stubs: Path, dev: Path, scan_line: str, hinted_rc: int) -> None:
    """scan-open prints `scan_line`; a plain read fails to open (rc 2);
    a read with `-d <anything>` answers with `hinted_rc`."""
    _stub(stubs, "smartctl", f"""
case "$*" in
  *--scan-open*) printf '%s\n' {scan_line!r} ;;
  *-d\ *) {"echo '" + OK_JSON + "'" if hinted_rc == 0 else "echo '{}'"}; exit {hinted_rc} ;;
  *) echo '{{}}'; exit 2 ;;
esac
""")


def _sda(fake_machine, tmp_path, scan_line_tpl: str, hinted_rc: int) -> dict:
    stubs = tmp_path / "stubs"; stubs.mkdir()
    dev = fake_machine["dev"]
    _smartctl(stubs, dev, scan_line_tpl.replace("DEV", posix(dev)), hinted_rc)
    disks = probe_of(fake_machine["sysroot"], stubs=stubs, devroot=dev)["disks"]
    return {d["name"]: d for d in disks}["sda"]


def test_a_hint_from_scan_open_reads_the_disk_behind_the_bridge(fake_machine, tmp_path):
    d = _sda(fake_machine, tmp_path, "DEV/sda -d sat # DEV/sda [SAT], ATA device", 0)
    assert d["smart_errors"] == {"count": 4}


def test_a_wrong_hint_stays_a_visible_failure_by_name(fake_machine, tmp_path):
    d = _sda(fake_machine, tmp_path, "DEV/sda -d scsi # DEV/sda, SCSI device", 2)
    err = d["smart_errors"]["error"]
    assert "לא הצליח לפתוח" in err and "-d scsi" in err


def test_no_line_for_the_disk_means_no_hint_and_no_guess(fake_machine, tmp_path):
    d = _sda(fake_machine, tmp_path, "DEV/sdb -d sat # DEV/sdb [SAT], ATA device", 0)
    err = d["smart_errors"]["error"]
    assert "לא הצליח לפתוח" in err and "-d" not in err


def test_a_hint_with_foreign_characters_is_refused(fake_machine, tmp_path):
    d = _sda(fake_machine, tmp_path, "DEV/sda -d sat;id # x", 0)
    assert "-d" not in d["smart_errors"]["error"]


def test_the_agent_loads_the_hint_lib_in_an_existing_line():
    src = (REPO / "agent" / "imagesrv-agent").read_text(encoding="utf-8")
    assert '. "$LIB_DIR/smartdtype.sh"' in src
