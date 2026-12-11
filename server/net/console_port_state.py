"""#5040 (#2445): the console port the server is listening on, in a file the DCUI can read.

The DCUI is a separate process and built the address it shows from the default (443). Once the console port can be
swapped, that address would be wrong exactly when the operator needs it. The server writes the port it really took
(`--console-port`) at every start, and the swap executor writes the new one on commit (the same function).

* No file = a server that never wrote it (an older version, or not started yet): the default, `ports.CONSOLE`.
* A file that is there and is not a port is `ValueError`: the reader says "unknown" -- it does not guess 443.
"""

from __future__ import annotations

from pathlib import Path

from server.core import ports as product_ports
from server.core.atomicfile import write_atomic

FILE = "console-port"


def write(data_dir: str | Path, port: int) -> None:
    write_atomic(Path(data_dir) / FILE, f"{int(port)}\n", encoding="ascii", mode=0o644)


def read(data_dir: str | Path) -> int:
    try:
        text = (Path(data_dir) / FILE).read_text(encoding="ascii").strip()
    except FileNotFoundError:
        return product_ports.CONSOLE
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"{FILE} not readable ({exc.__class__.__name__})") from None
    if not text.isdigit() or not 0 < int(text) < 65536:
        raise ValueError(f"{FILE} holds {text[:20]!r}, not a port")
    return int(text)
