"""#404: מה ש-iPXE מושך מ-/boot אחרי ש-GRUB טען אותו: תסריט לפי MAC, ואז ה-ISO עצמו.

`boot/` אינו מכיר DB ואינו מכיר ספריית ISO: השרת מזריק שתי פונקציות. `armed(mac)` מחזירה את מזהה ה-ISO
שהמחשב הזה רשאי למשוך עכשיו (בקשה שהופעלה ועוד בתוקף), או None. `path_of(iso_id)` מחזירה את הקובץ.
כל דבר אחר הוא 404, כמו קובץ שאינו קיים: המחשב לא מקבל ISO שלא ביקשו עבורו.

ה-ISO מוגש עם `Range` (בקשה אחת, `bytes=a-b`), כי iPXE קורא ממנו בלוקים.
"""

from __future__ import annotations

import asyncio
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


#: פורט מאזין ה-/boot (`server.core.ports.BOOT`, `--boot-port`). `boot/` אינו מייבא מ-`server/`;
#: `tests/test_iso_boot_server_404.py` נופל אם שני הערכים נסחפו. הוא נאפה לבינארי בבנייה, ראו `embed_script`.
BOOT_PORT = 7711


def embed_script(port: int = BOOT_PORT) -> str:
    """התסריט שמוטמע ב-iPXE בבנייה (`make EMBED=...`): DHCP, ואז הפנייה לשרת עם ה-MAC של הכרטיס.

    **אין בו כתובת של שרת**: הבינארי נבנה פעם אחת בשרשרת השחרור ועולה על כל שרת. את השרת הוא לוקח ממה
    שה-DHCP של המוצר נותן (`dhcp-boot` ב-`server/net/dhcp.py` שם את כתובת השרת ב-siaddr, וגם באופציה 66):
    `${proxydhcp/next-server}` (מצב proxy: ה-dnsmasq שלנו), אחריו `${next-server}`, ואחריו `${66}`. אין
    כתובת = נכשל בגלוי והמחשב מאותחל מחדש (הבקשה כבר הופעלה, ולכן חד-פעמית). הפורט הוא `port`, ברירת
    מחדל הפורט של המוצר; שרת שרץ עם `--boot-port` אחר צריך בינארי שנבנה עבורו (`ipxe-build.sh --boot-port`).
    אותו קובץ משרת גם UEFI וגם BIOS."""
    return (
        "#!ipxe\n"
        "dhcp || goto failed\n"
        # An iPXE script stops at the first command that fails without a `||`, so every test has one.
        "isset ${proxydhcp/next-server} || goto try-next-server\n"
        "set bootsrv ${proxydhcp/next-server} || goto failed\n"
        "goto found\n"
        ":try-next-server\n"
        "isset ${next-server} || goto try-option-66\n"
        "set bootsrv ${next-server} || goto failed\n"
        "goto found\n"
        ":try-option-66\n"
        "isset ${66:string} || goto failed\n"
        "set bootsrv ${66:string} || goto failed\n"
        ":found\n"
        f"chain http://${{bootsrv}}:{port}/boot{SCRIPT_PATH}?mac=${{net0/mac}} || goto failed\n"
        "exit 0\n"
        ":failed\n"
        "echo ImageSrv: the server address was not found or the server did not answer. Restarting the computer.\n"
        "sleep 10\n"
        "reboot\n"
    )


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
        if target is None or not await asyncio.to_thread(target.is_file):
            await send_all(send, 404, b"not found")
            return True
        await _send_file(scope, send, send_all, target)
        return True

    return handle


async def _send_file(scope, send, send_all, target: Path) -> None:
    size = (await asyncio.to_thread(target.stat)).st_size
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
    if scope.get("method") == "HEAD":
        # #4563: iPXE asks for the size with HEAD (up to 11 times) before the GET. Headers only; the file is not opened.
        await send({"type": "http.response.body", "body": b""})
        return
    # The file is a multi-GB ISO: every disk call runs in a worker thread, so one boot never stalls the others.
    handle = await asyncio.to_thread(target.open, "rb")
    try:
        await asyncio.to_thread(handle.seek, start)
        left = length
        while left > 0:
            chunk = await asyncio.to_thread(handle.read, min(CHUNK, left))
            if not chunk:
                break
            left -= len(chunk)
            await send({"type": "http.response.body", "body": chunk, "more_body": True})
    finally:
        await asyncio.to_thread(handle.close)
    await send({"type": "http.response.body", "body": b""})
