"""#1912: שומרי רגרסיה לתשתית ה-CI — #1210 ו-#1356.

#1210: tests.yml/nightly.yml הריצו `apt-get install` בלי `apt-get update`,
נשענו על אינדקס החבילות השמור בתמונת ה-runner, וכשהמראה של Ubuntu התקדמה
— 404, ו-pytest לא רץ בכלל (אדום שפירושו "לא נבדק", לא "שבור").

#1356: מנוע השיכפול המקומי (#1322) צריך partclone/sgdisk/ntfs-3g/mkfs.vfat/pv,
וה-runner הציבורי לא התקין אותם; IMAGESRV_REQUIRE_NATIVE הפך את זה לאדום
רק **אחרי** פרסום. כאן זה נתפס לפני: כל כלי שהטסט של המנוע דורש ממופה
לחבילה שה-workflow מתקין, או מוצהר כחלק מתמונת ה-runner.

בקרה שלילית (מוטציות על tests.yml/nightly.yml, ראו גוף ה-PR):
  `sudo apt-get update -qq` הוסר → טסט #1210 נופל, בשמו של הקובץ.
  שורת `partclone gdisk ntfs-3g …` הוסרה (tests.yml שלפני #1356) → טסט #1356 נופל.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO / ".github" / "workflows"
ENGINE_TEST = REPO / "tests" / "test_local_clone_engine.py"

#: שני ה-workflows שמריצים את הסוויטה המלאה — שניהם חייבים להתקין משהו, אחרת
#: הבדיקה של #1210 עוברת בריק.
SUITE_WORKFLOWS = ("tests.yml", "nightly.yml")

#: כלי של מנוע השיכפול → חבילת apt שמספקת אותו (דביאן/Ubuntu).
PACKAGE_OF = {
    "sgdisk": "gdisk",
    "partclone.ntfs": "partclone", "partclone.fat": "partclone",
    "partclone.ext4": "partclone", "partclone.dd": "partclone",
    "ntfsresize": "ntfs-3g", "mkntfs": "ntfs-3g", "ntfs-3g": "ntfs-3g",
    "mkfs.vfat": "dosfstools", "mkfs.ext4": "e2fsprogs",
    "pv": "pv", "jq": "jq", "curl": "curl",
}
#: כלים שתמונת ubuntu-latest נושאת בלי התקנה. המקור: אחרי 4c6c1b75 (#1356)
#: הציבורי עבר ירוק עם IMAGESRV_REQUIRE_NATIVE בלי להתקין אותם.
RUNNER_IMAGE = {"losetup", "gcc", "flock"}


def _steps(name: str) -> list[list[str]]:
    """שורות הפקודה של כל צעד — בלי הערות, עם המשכי `\\` מחוברים לשורה אחת."""
    text = (WORKFLOWS / name).read_text(encoding="utf-8")
    # #2588: a job with `container:` runs the container's own apt (Debian 13), not the runner image's.
    # These checks are about what the runner image lacks, so such a job is not read here.
    text = "".join(job for job in re.split(r"(?m)^(?=  [A-Za-z0-9_-]+:[ \t]*$)", text)
                   if not re.search(r"(?m)^    container:", job))
    steps = []
    for chunk in re.split(r"^\s*- (?:name|uses):", text, flags=re.MULTILINE)[1:]:
        lines = [line for line in chunk.splitlines() if not line.lstrip().startswith("#")]
        joined = re.sub(r"\\\n\s*", " ", "\n".join(lines))
        steps.append(joined.splitlines())
    return steps


def _apt_installs(name: str) -> list[str]:
    return [line for step in _steps(name) for line in step if "apt-get install" in line]


def test_every_apt_install_in_a_workflow_follows_an_apt_update():
    """#1210: בכל workflow, כל `apt-get install` מקדים לו `apt-get update` באותו צעד."""
    for name in SUITE_WORKFLOWS:
        assert _apt_installs(name), f"{name}: לא נמצא apt-get install — הבדיקה הייתה עוברת בריק"
    stale: list[str] = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for step in _steps(path.name):
            updated = False
            for line in step:
                head = line.split("apt-get install", 1)[0]
                if "apt-get install" in line and not (updated or "apt-get update" in head):
                    stale.append(f"{path.name}: {line.strip()[:90]}")
                updated = updated or "apt-get update" in line
    assert stale == [], ("apt-get install בלי apt-get update לפניו — האינדקס השמור של ה-runner "
                         "יחזיר 404 כשהמראה תתקדם (#1210):\n" + "\n".join(stale))


def _engine_tools() -> list[str]:
    text = ENGINE_TEST.read_text(encoding="utf-8")
    match = re.search(r"for t in \(([^)]*)\)\]", text)
    assert match, f"{ENGINE_TEST.name}: רשימת הכלים של requires_native לא נמצאה"
    tools = re.findall(r'"([^"]+)"', match.group(1))
    assert len(tools) >= 10, tools
    return tools


def test_the_runner_installs_every_tool_the_local_clone_engine_requires():
    """#1356: כל כלי שהטסט של המנוע דורש — מותקן ב-workflow, או מוצהר בתמונה."""
    tools = _engine_tools()
    unmapped = sorted(t for t in tools if t not in PACKAGE_OF and t not in RUNNER_IMAGE)
    assert unmapped == [], (f"כלי חדש ב-{ENGINE_TEST.name} בלי חבילה ידועה — הוסף אותו ל-PACKAGE_OF "
                            f"ולהתקנה ב-workflow: {unmapped}")
    needed = sorted({PACKAGE_OF[t] for t in tools if t in PACKAGE_OF})
    for name in SUITE_WORKFLOWS:
        installed = {word for line in _apt_installs(name) for word in line.split()}
        missing = [pkg for pkg in needed if pkg not in installed]
        assert missing == [], (f"{name}: חבילות של מנוע השיכפול המקומי אינן מותקנות — "
                               f"REQUIRE_NATIVE יאדים את הציבורי (#1356): {missing}")


def _apt_packages(name: str) -> set[str]:
    """כל חבילה שה-workflow מתקין ב-`apt-get install` — בלי דגלים ובלי הפניות פלט."""
    packages: set[str] = set()
    for line in _apt_installs(name):
        words = line.split("apt-get install", 1)[1].split()
        packages |= {w for w in words if not w.startswith(("-", ">", "2>"))}
    return packages


def test_the_nightly_installs_every_apt_package_the_pr_gate_installs():
    """#3194: חבילה שנוספה ל-tests.yml ולא ל-nightly.yml מאדימה את הלילי בלבד.

    xorriso נוספה ל-tests.yml ב-v0.94.3 (tests/test_iso_sbom_2999.py בונה ISO
    אמיתי), ו-nightly.yml לא קיבלה אותה — הריצה הלילית בציבורי הייתה אדומה
    מ-14/11 על ERROR של IMAGESRV_REQUIRE_NATIVE. ה-nightly רשאי להתקין יותר,
    לא פחות.
    """
    gate = _apt_packages("tests.yml")
    nightly = _apt_packages("nightly.yml")
    # בלי זה הבדיקה עוברת בריק אם הפירוק ייתן קבוצה ריקה או חלקית
    assert len(gate) >= 20 and "xorriso" in gate, sorted(gate)
    assert len(nightly) >= 20, sorted(nightly)
    missing = sorted(gate - nightly)
    assert missing == [], (f"nightly.yml אינו מתקין חבילות ש-tests.yml מתקין — הלילי יאדים "
                           f"בציבורי תחת IMAGESRV_REQUIRE_NATIVE (#3194): {missing}")


# --- #1359: זמן הריצה של tests ב-CI הציבורי -----------------------------------------------------------------------------

#: #4242 (28/11): shard 2/4 (3.13) נגמר ב-60 דקות שלוש פעמים; הריצות נמדדו ב-30-47 דקות. 90 הוא הערך שעבד, והרצפה כאן.
SHARD_TIMEOUT_FLOOR = 90


def _job_timeouts(name: str) -> dict[str, int | None]:
    """{job: timeout-minutes או None} -- בלי PyYAML (הטסט הזה רץ גם בציבורי)."""
    text = (WORKFLOWS / name).read_text(encoding="utf-8")
    body = text.split("\njobs:\n", 1)[1]
    out: dict[str, int | None] = {}
    parts = re.split(r"^  ([A-Za-z0-9_-]+):\s*$", body, flags=re.MULTILINE)
    for job, block in zip(parts[1::2], parts[2::2]):
        m = re.search(r"^    timeout-minutes:\s*(\d+)\s*(?:#.*)?$", block, flags=re.MULTILINE)
        out[job] = int(m.group(1)) if m else None
    return out


def test_every_job_of_the_suite_workflows_declares_its_own_timeout():
    """#1359: בלי `timeout-minutes` ברירת המחדל היא שש שעות, וריצה תקועה תופסת את ה-runner."""
    for name in SUITE_WORKFLOWS:
        jobs = _job_timeouts(name)
        assert jobs, f"{name}: לא נמצאו jobs -- הפירוק נשבר"
        assert [j for j, t in jobs.items() if t is None] == [], f"{name}: job בלי timeout-minutes: {jobs}"


def test_the_shard_timeout_is_not_lowered_under_what_the_suite_needs():
    """#1359/#4242: 35 ואחר כך 60 דקות הפילו ריצות ציבוריות תקינות כ'בוטל'; הסוויטה ממשיכה לגדול."""
    shard = _job_timeouts("tests.yml").get("shard")
    assert shard is not None and shard >= SHARD_TIMEOUT_FLOOR, (
        f"tests.yml shard: timeout-minutes={shard}, הרצפה {SHARD_TIMEOUT_FLOOR} (הריצות נמדדו 30-47 דק', 60 נגמר שלוש פעמים)")
