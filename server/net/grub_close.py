"""מאזין הסוכן (7712) עונה ב-RST כש-GRUB סוגר חיבור של /boot (#1423).

GRUB יוצא מאותם פורטי מקור בכל אתחול (21550 ואילך), עם ISN קטן ובלי
timestamps, ואינו עונה ב-RST. כל socket שנשאר אצל השרת על אחד מה-4-tuples
האלה תוקע את האתחול הבא על אותו פורט: 40 SYN ב-15.6 שניות.

שני מקורות, ושניהם נמדדו על מחשב שיכפול 2 (17/10):

1. **TIME_WAIT** — כשהשרת סגר ראשון (`Connection: close`). זה נפתר בכך
   ש-/boot כבר אינו שולח `close` (`boot/http.py`), ו-GRUB סוגר ראשון.
2. **LAST-ACK** — החיבור האחרון (צעד `pre-boot`): GRUB שולח FIN עם חלון
   אפס ועובר לאתחל את לינוקס. הוא לעולם לא מאשר את ה-FIN של השרת, והשרת
   נשאר ב-LAST-ACK עשרות שניות. 2 מתוך 5 אתחולים חוזרים התנגשו כך.

הפתרון כאן: כש-GRUB סוגר את הצד שלו בחיבור שהבקשה האחרונה בו הייתה
/boot והתשובה כבר נשלחה במלואה, השרת סוגר עם SO_LINGER=0, כלומר RST.
אין LAST-ACK ואין TIME_WAIT, ואין מה לאבד: הלקוח סגר אחרי שקרא את כל
הגוף, ומאגר השליחה ריק. חיבורים אחרים (API הסוכן) נסגרים כרגיל.
"""

import asyncio
import logging
import socket
import struct
from typing import Callable, cast

from uvicorn.protocols.http.h11_impl import H11Protocol

log = logging.getLogger("imagesrv.boot")

BOOT_PREFIX = "/boot/"
LINGER_RESET = struct.pack("ii", 1, 0)

#: #4998: the most that is held back to be written together. A step answer is ~220 bytes and a menu ~3 KB; a kernel or an
#: initrd chunk is 1 MiB and is never held (it is written as it comes, after whatever was held).
COALESCE_LIMIT = 64 * 1024


def is_finished_boot_cycle(cycle) -> bool:
    """הבקשה האחרונה בחיבור הייתה /boot, והתשובה עליה הושלמה."""
    if cycle is None or not getattr(cycle, "response_complete", False):
        return False
    path = (getattr(cycle, "scope", None) or {}).get("path", "")
    return path.startswith(BOOT_PREFIX)


def is_boot_cycle(cycle) -> bool:
    """הבקשה הנוכחית בחיבור היא של /boot (גם לפני שהתשובה הושלמה)."""
    if cycle is None:
        return False
    return (getattr(cycle, "scope", None) or {}).get("path", "").startswith(BOOT_PREFIX)


class CoalescingTransport:
    """#4998: עוטף את ה-transport כך שכתיבות קטנות ברצף נשלחות כחבילה אחת.

    uvicorn כותב את שורת הסטטוס והכותרות ב-`transport.write` אחד, ואת הגוף באחר (וב-h11 גם סוף ההודעה). עם
    TCP_NODELAY של asyncio כל כתיבה היא מקטע משלה: לתשובת `/boot/step` יצאו 217 בתים ואחריהם בית אחד, 0.1 ms אחר כך
    (pcap ב-VM, 10/12). GRUB קורא את הכותרות, מבקש את הגוף, והתור ריק, וממתין כ-420 ms (UEFI: חמש פעמים באתחול אחד).

    הכתיבות נאספות עד סוף הסיבוב הנוכחי של לולאת האירועים (`call_soon`), כלומר עד שהאפליקציה סיימה לשלוח את התשובה
    בלי להמתין לדבר. אם האפליקציה כן המתינה באמצע, הכתיבה השנייה פשוט תצא בנפרד, כמו היום: זה נכשל לאחור, לא שובר.
    כתיבה גדולה, כתיבה של בקשה שאינה /boot, `close` ו-`abort` מרוקנים קודם את מה שנאסף, ולכן הסדר נשמר.
    `Content-Length` נשאר: זה לא chunked (#1663)."""

    def __init__(self, transport: asyncio.Transport, loop: asyncio.AbstractEventLoop,
                 coalescing: Callable[[], bool]) -> None:
        self._transport = transport
        self._loop = loop
        self._coalescing = coalescing
        self._pending: list[bytes] = []
        self._size = 0
        self._scheduled = False

    def __getattr__(self, name: str):
        return getattr(self._transport, name)

    def write(self, data) -> None:
        if not data:
            return
        if self._size + len(data) > COALESCE_LIMIT or not self._coalescing():
            self.flush()
            self._transport.write(data)
            return
        self._pending.append(bytes(data))
        self._size += len(data)
        if not self._scheduled:
            self._scheduled = True
            self._loop.call_soon(self._flush_scheduled)

    def _flush_scheduled(self) -> None:
        self._scheduled = False
        self.flush()

    def flush(self) -> None:
        if not self._pending:
            return
        data = b"".join(self._pending)
        self._pending.clear()
        self._size = 0
        if not self._transport.is_closing():
            self._transport.write(data)

    def close(self) -> None:
        self.flush()
        self._transport.close()

    def abort(self) -> None:
        self._pending.clear()
        self._size = 0
        self._transport.abort()


class ResetBootOnPeerClose(H11Protocol):
    """H11Protocol של uvicorn, עם RST במקום FIN כש-GRUB סוגר ראשון, ותשובות /boot בכתיבה אחת (#4998)."""

    def connection_made(self, transport) -> None:  # type: ignore[override]
        super().connection_made(transport)
        self.transport = cast(asyncio.Transport, CoalescingTransport(
            transport, self.loop, lambda: is_boot_cycle(self.cycle)))

    def eof_received(self) -> None:
        if is_finished_boot_cycle(self.cycle):
            sock = self.transport.get_extra_info("socket")
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, LINGER_RESET)
            except (AttributeError, OSError):
                # נשאר FIN רגיל — כמו לפני #1423, לא כישלון של הבקשה.
                log.warning("could not set SO_LINGER on a closing /boot connection",
                            exc_info=True)
        # None: asyncio סוגר את ה-transport. עם linger 0 זו סגירה ב-RST.
        return None


__all__ = ["COALESCE_LIMIT", "CoalescingTransport", "ResetBootOnPeerClose", "is_boot_cycle", "is_finished_boot_cycle"]
