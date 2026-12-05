"""#404: מה ש-iPXE מושך מ-/boot אחרי ש-GRUB טען אותו: תסריט לפי MAC, ואז ה-ISO עצמו.

`boot/` אינו מכיר DB ואינו מכיר ספריית ISO: השרת מזריק שתי פונקציות. `armed(mac)` מחזירה את מזהה ה-ISO
שהמחשב הזה רשאי למשוך עכשיו (בקשה שהופעלה ועוד בתוקף), או None. `path_of(iso_id)` מחזירה את הקובץ.
כל דבר אחר הוא 404, כמו קובץ שאינו קיים: המחשב לא מקבל ISO שלא ביקשו עבורו.

ה-ISO מוגש עם `Range` (בקשה אחת, `bytes=a-b`), כי iPXE קורא ממנו בלוקים.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs

log = logging.getLogger("imagesrv.boot")

SCRIPT_PATH = "/ipxe"
ISO_PREFIX = "/iso/"
_ISO_NAME = re.compile(r"/iso/(iso_[0-9a-f]{6})\.iso")
_RANGE = re.compile(r"bytes=(\d*)-(\d*)")
CHUNK = 1 << 20
#: מה ש-iPXE מריץ כשהכול נכשל: הבקשה כבר הופעלה ולכן היא חד-פעמית, וההפעלה מחדש מחזירה את המחשב להחלטה הרגילה.
_FAIL_TAIL = """:failed
echo ImageSrv: the ISO could not be started. Restarting the computer to its usual boot.
sleep 10
reboot
"""


def embed_script(boot_base: str) -> str:
    """התסריט שמוטמע ב-iPXE בבנייה (`make EMBED=...`): DHCP, ואז הפנייה לשרת עם ה-MAC של הכרטיס.

    `boot_base` הוא `http://<כתובת>:<פורט ה-boot>`. אותו קובץ משרת גם UEFI וגם BIOS."""
    return f"#!ipxe\ndhcp\nchain {boot_base}/boot{SCRIPT_PATH}?mac=${{net0/mac}} || reboot\n"


def script_text(boot_base: str, mac: str, iso_id: str) -> str:
    url = f"{boot_base}/boot{ISO_PREFIX}{iso_id}.iso?mac={mac}"
    return f"#!ipxe\necho ImageSrv: starting {iso_id} from the server\nsanboot {url} || goto failed\nexit 0\n{_FAIL_TAIL}"


def make_handler(armed: Callable[[str], str | None], path_of: Callable[[str], Path | None],
                 normalize_mac: Callable[[object], str | None],
                 on_script: Callable[[str, str], None] | None = None):
    """`await handle(scope, path, send, send_all, boot_base)` -> True אם הנתיב שלנו (ונענה)."""

    async def handle(scope, path: str, send, send_all, boot_base: str) -> bool:
        is_script = path in (SCRIPT_PATH, SCRIPT_PATH + "/")
        iso_match = _ISO_NAME.fullmatch(path)
        if not is_script and not iso_match:
            return False
        params = parse_qs(scope.get("query_string", b"").decode("latin-1"))
        mac = normalize_mac((params.get("mac") or [None])[0])
        iso_id = armed(mac) if mac else None
        if mac is None or iso_id is None or (iso_match and iso_match.group(1) != iso_id):
            log.warning("iso boot request for %r refused: no armed request", mac)
            await send_all(send, 404, b"not found")
            return True
        if is_script:
            if on_script is not None:
                on_script(mac, iso_id)
            await send_all(send, 200, script_text(boot_base, mac, iso_id).encode("ascii"), b"text/plain")
            return True
        target = path_of(iso_id)
        if target is None or not target.is_file():
            await send_all(send, 404, b"not found")
            return True
        await _send_file(scope, send, send_all, target)
        return True

    return handle


async def _send_file(scope, send, send_all, target: Path) -> None:
    size = target.stat().st_size
    start, end, status = 0, size - 1, 200
    header = dict(scope.get("headers") or [])
    wanted = (header.get(b"range") or b"").decode("latin-1")
    if wanted:
        match = _RANGE.fullmatch(wanted.strip())
        first, last = (match.group(1), match.group(2)) if match else ("", "")
        if match and first:
            start = int(first)
            end = min(int(last), size - 1) if last else size - 1
        elif match and last:
            start, end = max(size - int(last), 0), size - 1
        else:
            await send_all(send, 416, b"bad range")
            return
        if start > end or start >= size:
            await send_all(send, 416, b"bad range")
            return
        status = 206
    length = end - start + 1
    headers = [(b"Content-Type", b"application/octet-stream"), (b"Content-Length", str(length).encode()),
               (b"Accept-Ranges", b"bytes")]
    if status == 206:
        headers.append((b"Content-Range", f"bytes {start}-{end}/{size}".encode()))
    headers += [(b"Cache-Control", b"no-store")]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    left = length
    with target.open("rb") as handle:
        handle.seek(start)
        while left > 0:
            chunk = handle.read(min(CHUNK, left))
            if not chunk:
                break
            left -= len(chunk)
            await send({"type": "http.response.body", "body": chunk, "more_body": True})
    await send({"type": "http.response.body", "body": b""})
