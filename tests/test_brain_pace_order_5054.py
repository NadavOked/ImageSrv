"""#5054: the reason B58 prints when the sender slept (`sendlimit._pace_he`) puts each number next to its own flag.

On the `--write-kbps` branch the pair was printed wire-first between labels that start with `--write-kbps`
(`(--write-kbps): 8756ms מול 435450ms (--kbps)` for wire=8756, disk=435450: the disk slept 435450 and the text showed it as 8756).
**Negative control:** with the base `server/brain/sendlimit.py` the disk-branch test fails on the swapped pair.
"""

from server.brain import sendlimit

WIRE, DISK = 8756.0, 435450.0     # metal 10/12, cloner 1, img_3fa17f, wave a1 (brain_decisions 40805)


def _say(wire: float, disk: float) -> str:
    return sendlimit._pace_he((wire, disk, 1, 0))


def test_the_disk_branch_puts_the_disk_number_next_to_write_kbps():
    text = _say(WIRE, DISK)
    assert text == "השולח ישן בעיקר בגלל הכתיבה (--write-kbps): 435450ms מול 8756ms (--kbps)"


def test_the_wire_branch_is_unchanged_and_puts_the_wire_number_next_to_kbps():
    text = _say(DISK, WIRE)
    assert text == "השולח ישן בעיקר בגלל הקצב המבוקש (--kbps): 435450ms מול 8756ms (--write-kbps)"


def test_the_both_branch_names_each_flag_with_its_own_number():
    text = _say(1000.0, 1500.0)
    assert text == "השולח ישן משני הדגלים בלי שאחד בולט: --kbps 1000ms, --write-kbps 1500ms"


def test_the_dominance_threshold_is_not_touched():
    assert sendlimit.SENDER_PACE_DOMINANCE == 2.0
    assert "בעיקר בגלל הכתיבה" in _say(200.0, 400.0)
    assert "משני הדגלים" in _say(200.0, 399.0)
