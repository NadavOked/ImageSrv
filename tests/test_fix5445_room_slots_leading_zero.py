"""#5445 -- `room_slots_json` (agent/lib/gui/roomflow.sh): a port with a leading zero is refused, not printed as invalid JSON.

The gate accepted `^[0-9]+(,[0-9]+)*$`, so `<mac>@07` came out as `[{"mac":"..","ports":[07]}]` -- a number JSON cannot carry (`07`), which the server or the
caller's `jq` would then refuse. No path produces it today (the native GUI writes ports with `%d`), so this is the gate itself, per principle 5: what is not
read whole is refused, exit 1 and nothing printed. Port `0` and plain numbers keep working. Real functions in bash with the real `jq` to prove the output parses.

Negative control: on the code before the fix the `07` rows print JSON and exit 0 (and `jq` refuses what was printed).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH))

AGENT = Path(__file__).resolve().parent.parent / "agent"
A, B = "aa:bb:cc:dd:ee:01", "aa:bb:cc:dd:ee:02"


def _slots(value: str) -> tuple[int, str]:
    script = f". {posix(AGENT)}/lib/gui/roomflow.sh; room_slots_json {value!r}; echo \"rc=$?\""
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    out, _, rc = proc.stdout.rpartition("rc=")
    return int(rc), out


@pytest.mark.parametrize(("value", "want"), [
    (f"{A}@7", [{"mac": A, "ports": [7]}]),
    (f"{A}@0", [{"mac": A, "ports": [0]}]),
    (f"{A}@10,2,0", [{"mac": A, "ports": [10, 2, 0]}]),
    (f"{A}@1/{B}@2,3", [{"mac": A, "ports": [1]}, {"mac": B, "ports": [2, 3]}]),
])
def test_plain_numeric_ports_still_make_valid_json(value, want):
    rc, out = _slots(value)
    assert rc == 0
    assert json.loads(out) == want


@pytest.mark.parametrize("value", [
    f"{A}@07",
    f"{A}@00",
    f"{A}@1,02",
    f"{A}@01,2",
])
def test_a_port_with_a_leading_zero_is_refused_and_nothing_is_printed(value):
    assert _slots(value) == (1, "")


def test_a_leading_zero_in_a_later_drawer_is_refused_too():
    # what the first drawer already printed is not asserted: `room_open_extra` takes the answer with `$(...) || return 1` and drops it on exit 1
    assert _slots(f"{A}@1/{B}@007")[0] == 1


def test_a_round_is_not_opened_on_a_selection_that_was_not_read():
    script = f". {posix(AGENT)}/lib/gui/roomflow.sh; room_open_extra '{A}@07' ''; echo \"rc=$?\""
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert proc.stdout == "rc=1\n"
