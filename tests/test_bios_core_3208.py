"""#3208 שלב 1: ה-core של GRUB ל-Legacy BIOS נושא את המודולים בתוכו.

עד #3208 `deploy/setup-boot-server.sh` בנה את `grub/i386-pc/core.0` עם
`grub-mknetdir`, שמטמיע רק pxe, tftp ו-http (`grub-mknetdir -v`, grub-pc-bin
2.12-9+deb13u2, 14/11) ומעתיק את שאר המודולים ל-TFTP. כל `insmod`, וכל
פקודה שהמודול שלה לא נטען (`sleep`, `echo`, `linux`...), היו משיכה מה-TFTP
באמצע האתחול, וכשל אחד השאיר מסך שגיאות (#1734, #2977). עכשיו הסקריפט בונה
את ה-core עם `grub-mkimage -O i386-pc-pxe` ורשימת `GRUB_BIOS_MODULES`.

הטסטים כאן:
* כל `insmod` שקובצי ה-GRUB של המחולל מריצים ב-BIOS מוטמע (סטטי, בלי GRUB).
* כל **פקודה** בקבצים האלה מכוסה במודול מוטמע, לפי `command.lst` של GRUB
  עצמו. זה החלק ש-`insmod` לבד מפספס: `sleep` של #1734 נטען בלי `insmod`.
* ה-core נבנה באמת, בדגלים של הסקריפט, ומתחת לתקרת ה-PXE (491,520 בתים).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from native import requires_native

from boot.grub_menu import GrubConfig, render, render_bootstrap, render_local_only

REPO = Path(__file__).resolve().parent.parent
INSTALLER = REPO / "deploy" / "setup-boot-server.sh"
GRUB_PC = Path("/usr/lib/grub/i386-pc")
COMMAND_LST = GRUB_PC / "command.lst"

#: `core image is too big (0x83ff7 > 0x78000)` — grub-mkimage, -O i386-pc-pxe,
#: 2.12-9+deb13u2, 14/11 (`non-gui-screens-1114.md` סעיף 2).
PXE_CORE_CEILING = 0x78000

#: מה ש-grub-mknetdir מטמיע (`grub-mknetdir -v`: `grub-mkimage ... 'tftp' 'http'
#: 'pxe'`, 2.12-9+deb13u2, 14/11). כך הטסט קורא נכון גם את הסקריפט שלפני
#: #3208, והבקרה השלילית נכשלת על מה שחסר ב-core, לא על regex.
MKNETDIR_EMBEDS = ("pxe", "tftp", "http")

#: פקודות של הקרנל של GRUB (kern/corecmd.c) — אין להן מודול ב-command.lst.
KERNEL_COMMANDS = frozenset({"set", "unset", "insmod"})

#: מילות התחביר שלפני פקודה בשורה.
_LEADING = frozenset({"if", "then", "else", "elif", "do", "while", "until", "!"})
_EFI_ONLY_INSMOD = re.compile(
    r'^if \[ "\$grub_platform" = "efi" \]; then insmod \w+; fi$')

HASH = "grub.pbkdf2.sha512.10000." + "AB" * 64 + "." + "CD" * 64
CONFIG = GrubConfig(server_base="http://10.44.12.10:8080",
                    gui_initrd_path="/boot/initrd.img.gui", password_hash=HASH)
PLAIN = GrubConfig(server_base="http://10.44.12.10:8080")


def _answers() -> dict[str, object]:
    """תשובות שמכסות כל ענף של decide(): כל קובץ שהשרת מגיש."""
    answers: dict[str, object] = {
        "not-an-object": None,
        "bad-schema": {"schema": 99},
        "answer-failure": {"schema": 99, "answer_failure_screen": True},
        "unregistered": {"known": False},
        "unregistered-screen": {"known": False, "unregistered_screen": True},
        "unregistered-autoboot": {"known": False, "unregistered_autoboot": True},
    }
    for role in ("cloner", "build", "classroom", "teacher"):
        base = {"known": True, "role": role}
        answers[f"{role}-idle"] = base
        answers[f"{role}-task"] = {**base, "task": {"id": 1}}
        answers[f"{role}-session"] = {**base, "session": {"state": "open"}}
        answers[f"{role}-guarded"] = {**base, "boot_guard": "exhausted"}
        # main added two BIOS-only entries that load with `linux16` (#2232 memtest, #404 ISO loader);
        # a corpus without them let `linux16` stay out of the core (found on the merge, 10/12).
        answers[f"{role}-memtest"] = {**base, "memtest": True}
        answers[f"{role}-iso-boot"] = {**base, "iso_boot": {"id": "iso_0a1b2c"}}
    return answers


def corpus() -> dict[str, str]:
    """כל קובץ GRUB שהמחולל מייצר: הקובץ הקבוע שעל ה-TFTP, ו-/boot/menu."""
    files = {"bootstrap": render_bootstrap(CONFIG),
             "bootstrap-plain": render_bootstrap(PLAIN),
             "local-only": render_local_only("bad-mac", password_hash=HASH)}
    for name, answer in _answers().items():
        for cfg_name, cfg in (("cfg", CONFIG), ("plain", PLAIN)):
            files[f"{name}/{cfg_name}"] = render(answer, cfg)
            files[f"{name}/{cfg_name}/recovery"] = render(answer, cfg, recovery=True)
    return files


def _statements(line: str) -> list[str]:
    """פיצול שורה ב-`;` שמחוץ למירכאות כפולות."""
    parts, current, quoted = [], [], False
    for char in line:
        if char == '"':
            quoted = not quoted
        if char == ";" and not quoted:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    parts.append("".join(current))
    return parts


def commands_of(script: str) -> list[tuple[str, list[str], str]]:
    """(פקודה, ארגומנטים, השורה) לכל פקודה פשוטה בקובץ."""
    found = []
    for raw in script.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        for part in _statements(line):
            words = part.split()
            while words and words[0] in _LEADING:
                words = words[1:]
            if not words or words[0] in ("fi", "done", "{", "}", "function", "for"):
                continue
            found.append((words[0], words[1:], line))
    return found


_EFI_BLOCK = re.compile(r'^if \[ "\$grub_platform" = "efi" \]; then$')


def outside_efi_blocks(script: str) -> str:
    """הסקריפט בלי גוף `if [ "$grub_platform" = "efi" ]; then ... (else|fi)` שבכמה שורות:
    מה שבתוכו אינו רץ ב-BIOS. `if`/`fi` פנימיים נספרים, כך ש-`fi` של לולאת ניסיון לא סוגר את הבלוק."""
    kept, depth, inside = [], 0, False
    for raw in script.splitlines():
        word = raw.strip()
        if inside:
            if depth == 0 and word == "else":
                inside = False
            elif word.startswith("if "):
                depth += 1
            elif word == "fi" and depth == 0:
                inside = False
            elif word == "fi":
                depth -= 1
            continue
        if _EFI_BLOCK.match(word):
            inside, depth = True, 0
            continue
        kept.append(raw)
    return "\n".join(kept)


def embedded_modules() -> tuple[str, ...]:
    """המודולים שה-core של הסקריפט נושא, כפי שהסקריפט בונה אותו."""
    text = INSTALLER.read_text(encoding="utf-8")
    active = "\n".join(line for line in text.splitlines()
                       if not line.lstrip().startswith("#"))
    if re.search(r"^\s*run grub-mknetdir\b", active, flags=re.MULTILINE):
        return MKNETDIR_EMBEDS
    match = re.search(r"^GRUB_BIOS_MODULES=\((.*?)\)", active, flags=re.MULTILINE | re.DOTALL)
    assert match, "setup-boot-server.sh builds no BIOS core: no grub-mknetdir and no GRUB_BIOS_MODULES"
    return tuple(re.sub(r"#[^\n]*", "", match.group(1)).split())


def command_modules() -> dict[str, set[str]]:
    """פקודה → המודולים שמספקים אותה, מ-command.lst של GRUB (`*` = extcmd)."""
    table: dict[str, set[str]] = {}
    for line in COMMAND_LST.read_text(encoding="utf-8").splitlines():
        name, _, module = line.partition(":")
        if module.strip():
            table.setdefault(name.lstrip("*"), set()).add(module.strip())
    return table


def test_the_core_is_built_with_grub_mkimage_for_pxe_with_the_mknetdir_prefix():
    """אותו קובץ, אותו prefix: ה-DHCP (`server/net/dhcp.py`) והקובץ הקבוע
    (`/grub/grub.cfg`) לא משתנים. רק מה שבתוך ה-core."""
    text = INSTALLER.read_text(encoding="utf-8")
    active = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
    assert not [line for line in active if "grub-mknetdir" in line]
    assert 'GRUB_BIOS_CORE="$TFTP_ROOT/grub/i386-pc/core.0"' in active
    assert any(re.match(r'^run grub-mkimage -O i386-pc-pxe -d "\$GRUB_PC_DIR" -p /grub \\$', line)
               for line in active)
    assert '    -o "$GRUB_BIOS_CORE.new" "${GRUB_BIOS_MODULES[@]}" \\' in active


def test_every_insmod_the_bios_core_runs_is_embedded():
    """`insmod` של מודול שלא מוטמע הוא משיכה מה-TFTP. רק `insmod` שעומד
    מאחורי `$grub_platform = efi` (באותה שורה, או בגוף `if` של כמה שורות) אינו רץ ב-BIOS."""
    embedded = set(embedded_modules())
    missing: dict[str, str] = {}
    for name, script in corpus().items():
        for command, args, line in commands_of(outside_efi_blocks(script)):
            if command != "insmod" or _EFI_ONLY_INSMOD.match(line):
                continue
            if args[0] not in embedded:
                missing.setdefault(args[0], name)
    assert not missing, f"insmod of a module the BIOS core does not carry: {sorted(missing)}"


@requires_native(paths=(str(COMMAND_LST),), posix=True)
def test_every_command_the_bios_core_runs_has_an_embedded_module():
    """#1734: `sleep` נטען בלי `insmod` — GRUB טוען את המודול של פקודה
    לפי command.lst. פקודה שהמודול שלה לא מוטמע היא אותה משיכה מה-TFTP."""
    embedded = set(embedded_modules())
    table = command_modules()
    missing, unknown = set(), set()
    for script in corpus().values():
        functions = set(re.findall(r"^\s*function (\w+) \{", script, flags=re.MULTILINE))
        for command, _args, _line in commands_of(script):
            if command in KERNEL_COMMANDS or command in functions:
                continue
            providers = table.get(command)
            if providers is None:
                unknown.add(command)
            elif not providers & embedded:
                missing.add((command, "/".join(sorted(providers))))
    assert not unknown, f"commands GRUB's command.lst does not know: {sorted(unknown)}"
    assert not missing, f"commands whose module the BIOS core does not carry: {sorted(missing)}"


@requires_native("grub-mkimage", paths=(str(GRUB_PC / "kernel.img"),), posix=True)
def test_the_bios_core_builds_and_fits_under_the_pxe_ceiling(tmp_path):
    """הבנייה של הסקריפט, באותם דגלים, על ה-GRUB של המכונה הזו."""
    core = tmp_path / "core.0"
    result = subprocess.run(
        ["grub-mkimage", "-O", "i386-pc-pxe", "-d", str(GRUB_PC), "-p", "/grub",
         "-o", str(core), *embedded_modules()],
        capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL, check=False)
    assert result.returncode == 0, result.stderr
    size = core.stat().st_size
    assert 0 < size <= PXE_CORE_CEILING, f"core.0 is {size} bytes, ceiling {PXE_CORE_CEILING}"
