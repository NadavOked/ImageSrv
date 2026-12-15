"""#5250: the NGUID survivor of the negative control of #5154 (`agent/lib/usb/usbsurvey.sh`).

`_sv_ids` blanks the value of an `NGUID:` line, and then `usb_scrub` (usbdiag.sh) drops every line
whose lower-cased text holds the word `guid` -- which "NGUID" does. Two layers over one leak:
removing only the sed rule changes nothing in any file the stick keeps (the tests below pass with
it removed, and that is the proof that this single mutation is equivalent). Removing both lets the
namespace's NGUID into the survey file, and that is what the tests below fail on.
"""

from __future__ import annotations

from native import requires_native
from test_cloner_gui import BASH
from test_usb_survey import NVME_SERIAL, SMARTCTL, files, h12, machine, survey

pytestmark = requires_native(("bash", BASH))

NGUID = "e8238fa6bf530001001b448b4f2aa111"
GONE_ID = "[שורה הוסרה — מזהה דיסק]"
EUI = '''echo "Namespace 1 IEEE EUI-64:  002538 5a91b2c3d4"'''
WITH_NGUID = SMARTCTL.replace(EUI, EUI + f'''; echo "Namespace 1 NGUID:  {NGUID}"''')


def _nvme_file(tmp_path):
    out, data = survey(tmp_path, machine(tmp_path), extra=WITH_NGUID)
    assert "rc=0" in out.stdout, out.stdout + out.stderr
    kept = files(data)
    name = next(k for k in kept if k.endswith(f"-x-{h12(NVME_SERIAL)}.txt"))
    return kept[name]


def test_an_nguid_line_never_reaches_the_survey_file_and_its_place_says_so(tmp_path):
    text = _nvme_file(tmp_path)
    assert NGUID not in text, text
    assert GONE_ID in text, text
    assert "NGUID" not in text, text            # not even the name of the field survives the line
    assert "Namespace 1 IEEE EUI-64:" in text, text   # the sibling line, kept by structure with its value gone


def test_the_nguid_is_the_only_line_the_scrub_replaced_in_each_of_the_two_smartctl_sections(tmp_path):
    text = _nvme_file(tmp_path)
    assert text.count(GONE_ID) == 2, text       # smartctl -x and smartctl -H each print the line
    assert "Samsung SSD 970 EVO 500GB" in text, text
