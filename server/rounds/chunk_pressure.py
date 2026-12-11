"""מה ש-`drive_rates` צריך מ-`chunk_rate` (#2531: עלה; `chunk_rate` מייבא את `drive_rates`, ולא להפך)."""

from __future__ import annotations

from server.db import SqlConnection
from server.learn import server_io

RULE = "K8"


def server_pressure(conn: SqlConnection, session_id: str) -> str | None:
    """#3269: why the wave proves nothing about the network or the drives because of the server, or None.

    `server_disk` -- the library disk held the stream back (`server_io.bound`): the disk the library sits on was busy and
    slow to answer (util and await, #3365). On 14/11 such a wave taught the drives 21MB/s and took the next waves to the
    floor. #3367: there is no second rule on the system-wide IO pressure (PSI `some`, ≥ 25%): on LabRoot (15/11) the
    root disk made it 9-38% while the library disk was idle, and K8 -- the one rule that changes a wave's rate -- read
    it as the library's. Not measured is None: the evidence is positive only (as `bound`), and the other guards of
    the learning still hold."""
    return "server_disk" if server_io.bound(conn, session_id) else None
