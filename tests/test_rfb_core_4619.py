"""#4619: one RFB core (`server/static/rfb-core.js`) for the console monitor and the remote mode.

What the node file `rfb_core_4619.test.cjs` cannot see is the page: a core that exists but is not loaded (or is loaded
AFTER the client that needs it, or under another `?v=` than the client) is a monitor that opens to a blank page --
`RfbCore` is a ReferenceError at the first line of monitor.js. Pinned here, with the pages as the server serves them.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "server" / "static"
SCRIPT = re.compile(r'<script src="([^"?]+)\?v=([^"]*)"></script>')


@pytest.mark.parametrize("page,client", [("monitor.html", "monitor.js"), ("remote.html", "remote-monitor.js")])
def test_each_page_loads_the_core_before_its_rfb_client_under_the_same_version(page, client):
    scripts = SCRIPT.findall((STATIC / page).read_text(encoding="utf-8"))
    names = [name for name, _ in scripts]
    assert names.count("rfb-core.js") == 1, (page, names)
    assert names.index("rfb-core.js") < names.index(client), (page, names)
    versions = dict(scripts)
    assert versions["rfb-core.js"] == versions[client] == "__IMAGESRV_V__", (page, versions)


@pytest.mark.parametrize("client", ["monitor.js", "remote-monitor.js"])
def test_the_rfb_clients_do_not_carry_their_own_copy_of_the_protocol(client):
    """The two copies are what drifted (#4619). Names that live only in the core."""
    text = (STATIC / client).read_text(encoding="utf-8")
    for owned_by_the_core in ("class ByteStream", "MAX_STREAM_BYTES =", "RFB 003.008", "-223", "ServerCutText ארוך"):
        assert owned_by_the_core not in text, f"{client} brings {owned_by_the_core!r}: it belongs to rfb-core.js"
    core = (STATIC / "rfb-core.js").read_text(encoding="utf-8")
    for name in ("class ByteStream", "RFB 003.008", "ServerCutText ארוך"):
        assert name in core, name
