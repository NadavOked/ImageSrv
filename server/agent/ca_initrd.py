"""The agent CA as a second, tiny initrd (#2966).

A server that bakes its own CA into the initramfs has to build that initramfs
itself (+8 minutes, #1788). The alternative: the generic prebuilt initrd as it is,
plus this file -- a gzip'd newc cpio of exactly two files,
``/etc/imagesrv/agent-ca.pem`` and ``/etc/imagesrv/agent-name`` -- which GRUB loads
beside it (``initrd A B``) and the kernel unpacks over the first. Nothing is built.

The name is not an argument: it is ``tls.server_name(ca)``, so the two files can
never disagree. The bytes are a pure function of the CA (mtime 0, fixed inodes),
which is how a stale ``ca.img`` is told from a current one: rebuild and compare.
"""

from __future__ import annotations

import argparse
import gzip
import os
from pathlib import Path

from server.agent import tls

CA_INITRD_NAME = "ca.img"
_DIR, _FILE = 0o040755, 0o100644
_PEM_BEGIN = b"-----BEGIN CERTIFICATE-----"


def _entry(ino: int, mode: int, path: str, data: bytes = b"") -> bytes:
    name = path.encode("ascii") + b"\0"
    fields = (ino, mode, 0, 0, 2 if mode == _DIR else 1, 0, len(data), 0, 0, 0, 0, len(name), 0)
    head = b"070701" + b"".join(b"%08X" % f for f in fields)
    pad = lambda blob: b"\0" * (-len(blob) % 4)  # noqa: E731 -- newc: 4-byte aligned
    return head + name + pad(head + name) + data + pad(data)


def build(ca_pem: bytes) -> bytes:
    """The ``ca.img`` bytes for this CA. Refuses anything but exactly one certificate."""
    if ca_pem.count(_PEM_BEGIN) != 1:
        raise tls.AgentTLSError("ca.img: the CA file is not exactly one PEM certificate")
    name = tls.server_name(ca_pem)   # raises on an unparsable certificate
    cpio = b"".join((
        _entry(1, _DIR, "etc"),
        _entry(2, _DIR, "etc/imagesrv"),
        _entry(3, _FILE, "etc/imagesrv/agent-ca.pem", ca_pem),
        _entry(4, _FILE, "etc/imagesrv/agent-name", name.encode("ascii") + b"\n"),
        _entry(0, 0, "TRAILER!!!"),
    ))
    return gzip.compress(cpio, mtime=0)


def write(boot_dir, ca_pem: bytes) -> Path:
    """Atomic: GRUB never sees half a file (the same temp-then-replace as tls.py)."""
    target = Path(boot_dir) / CA_INITRD_NAME
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.write_bytes(build(ca_pem))
    os.replace(tmp, target)
    return target


def check(boot_dir, ca_pem: bytes) -> str:
    """How ``ca.img`` stands against this CA: ``current`` | ``missing`` | ``stale`` | ``unreadable``.

    ``current`` is a positive answer: the bytes on disk equal what ``build`` makes from the CA right now (the bytes are
    a pure function of the CA, so rebuild-and-compare is the whole test). A file that cannot be read is
    ``unreadable``, never ``current``: "could not check" and "checked, equal" are different answers (principle 5)."""
    target = Path(boot_dir) / CA_INITRD_NAME
    try:
        have = target.read_bytes()
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unreadable"
    return "current" if have == build(ca_pem) else "stale"


def sync(boot_dir, ca_pem: bytes, *, publish: bool) -> tuple[str, str]:
    """Make the boot directory agree with the CA: ``(state before, what was done)``.

    The writer is the server, at every start, after the CA exists: a first start is the install, and a CA that was
    replaced (the two files removed on purpose, ``tls.ensure_ca``) makes the old ``ca.img`` ``stale`` on the next one.
    A stale file is never left where GRUB serves it -- it would overlay the wrong CA on the initrd and the agent
    would not trust its server -- so it is rewritten (``publish``) or removed (shadow). Shadow (the default) writes
    nothing new: it only says what it would have done. Whatever fails is an action named ``failed: ...`` and never
    raises: no file is the old boot (principle 1)."""
    state = check(boot_dir, ca_pem)
    target = Path(boot_dir) / CA_INITRD_NAME
    try:
        if state == "current":
            return state, "kept"
        if publish:
            write(boot_dir, ca_pem)
            return state, "written"
        if state in ("stale", "unreadable"):
            target.unlink()
            return state, "removed"
        return state, "would write"
    except (OSError, tls.AgentTLSError) as exc:
        if publish and state in ("stale", "unreadable"):
            try:
                target.unlink()
            except OSError:
                return state, f"failed: {exc} (and the old file could not be removed: it may be served stale)"
        return state, f"failed: {exc}"


def startup(data_dir, boot_dir, *, publish: bool) -> str:
    """What the server does at start (``server/main.py``), as one log line. Never raises: no CA file or an unreadable
    boot directory is a line saying so, and the boot goes on as before."""
    try:
        ca_pem, _key = tls.ensure_ca(data_dir)
        state, action = sync(boot_dir, ca_pem, publish=publish)
    except Exception as exc:   # noqa: BLE001 -- the server start must not depend on an optional file
        return f"ca.img: not checked ({type(exc).__name__}: {exc})"
    mode = "publish" if publish else "shadow"
    return f"ca.img ({mode}): was {state}, {action}"


# --- #4000 (#2531: moved here from `tls`, which no longer imports this module) ---

def _der(pem: bytes) -> bytes:
    from cryptography.hazmat.primitives.serialization import Encoding
    return tls._load_cert(pem).public_bytes(Encoding.DER)


def initrd_findings(boot_dir, ca_pem: bytes, name: str) -> list[tuple[str, str]]:
    """(מצב, טקסט) לכל מה שחסר או שגוי ב-CA וב-שם שמכונה מקבלת מהשרת. ``ca.img`` (#2966) נטען ליד כל initrd
    והקרנל פורס אותו מעליו — ולכן ``ca.img`` עדכני מכסה את כולם, ו-``ca.img`` ישן פוסל גם initrd שנבנה נכון.
    בלעדיו כל initrd נשפט לפי קובצי הלוואי של הבנייה. מה שלא נקרא הוא "לא נבדק" ולא "תקין" (עיקרון 5)."""
    if boot_dir is None:
        return [("unknown", "תיקיית האתחול לא ידועה — לא נבדק איזה CA נושא ה-initrd")]
    boot = Path(boot_dir)
    try:
        image = (boot / CA_INITRD_NAME).read_bytes()
    except FileNotFoundError:
        image = b""
    except OSError as exc:
        return [("unknown", f"{CA_INITRD_NAME} לא נקרא ({type(exc).__name__}) — לא נבדק")]
    if image:
        if image == build(ca_pem):
            return []
        return [("bad", f"{CA_INITRD_NAME} נושא CA אחר משל השרת הזה — הסוכנים יסרבו ויעלו מהדיסק "
                        f"המקומי; הריצו: python -m server.agent.ca_initrd --data-dir ... --boot-dir {boot}")]
    try:
        present = [n for n in tls.INITRDS if (boot / n).is_file()]
    except OSError as exc:
        return [("unknown", f"תיקיית האתחול לא נקראה ({type(exc).__name__}) — לא נבדק")]
    if not present:
        return [("unknown", f"לא נמצא initrd ב-{boot} — לא נבדק")]
    ca_der, found = _der(ca_pem), []
    for initrd in present:
        try:
            have_ca = _der((boot / (initrd + tls.CA_SIDECAR)).read_bytes())
            have_name = (boot / (initrd + tls.NAME_SIDECAR)).read_text(encoding="ascii").strip()
        except FileNotFoundError:
            found.append(("bad", f"{initrd} נבנה בלי ה-CA של השרת ואין {CA_INITRD_NAME} — הסוכנים "
                                 "יסרבו ויעלו מהדיסק המקומי"))
            continue
        except (OSError, ValueError):
            found.append(("unknown", f"קובצי ה-CA והשם שליד {initrd} לא נקראו — לא נבדק"))
            continue
        if have_ca != ca_der:
            found.append(("bad", f"{initrd} נושא CA אחר משל השרת הזה — הסוכנים יסרבו ויעלו מהדיסק המקומי; "
                                 "בנו אותו מחדש"))
        elif have_name != name:
            found.append(("bad", f"{initrd} נבנה לשרת {have_name or '(בלי שם)'} והשרת הזה הוא {name} — "
                                 "הסוכנים יסרבו; בנו אותו מחדש"))
    return found


_RANK = {"ok": 0, "unknown": 1, "warn": 2, "off": 3, "bad": 4}


def health_status(data_dir, boot_dir, *, host: str, port: int, enabled: bool,
                  probe_fn=tls.probe) -> tuple[str, str]:
    """#4000: (מצב, פירוט) לשורת "ערוץ הסוכן (TLS)": המאזין עונה ללחיצת-יד של הסוכן, המפעיל לא כיבה אותו,
    וה-CA והשם שמכונות מקבלות (initrd, ``ca.img``) הם אלה שהשרת מגיש. כל ממצא נאמר; החמור קובע."""
    try:
        ca_pem = tls._ca_path(data_dir).read_bytes()
        name = tls.server_name(ca_pem)
    except (OSError, ValueError) as exc:
        return "unknown", f"תעודת ה-CA של ערוץ הסוכן לא נקראה ({type(exc).__name__}) — לא נבדק"
    found: list[tuple[str, str]] = []
    if not enabled:
        found.append(("off", f"פורט {port} כבוי על ידי המפעיל — מחשבים לא יגיעו לשרת ויעלו מהדיסק המקומי"))
    else:
        error = probe_fn(host, port, tls._ca_path(data_dir), name)
        if error is not None:
            found.append(("bad", f"לחיצת-יד כמו של הסוכן מול {host}:{port} נכשלה: {error}"))
    found += initrd_findings(boot_dir, ca_pem, name)
    if not found:
        return "ok", f"{host}:{port} עונה ללחיצת-יד עם ה-CA והשם {name}, וה-initrd נושא את אותו CA ואותו שם"
    return max((state for state, _ in found), key=_RANK.__getitem__), " · ".join(text for _, text in found)


def main() -> None:
    parser = argparse.ArgumentParser(description="write ca.img for this server's agent CA")
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--boot-dir", required=True)
    args = parser.parse_args()
    ca_pem, _key = tls.ensure_ca(args.data_dir)
    print(write(args.boot_dir, ca_pem))
    print(tls.server_name(ca_pem))


if __name__ == "__main__":
    main()
