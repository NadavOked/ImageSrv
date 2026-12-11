"""#5152: בקרה שלילית לכלי הכיווץ -- כל בדיקה כאן נכשלת על **ערך** כשהמוטציה
שלה נכנסת לקוד הייצור (shrinkext4.sh, shrinkbtrfs.sh, shrinkmem.sh).

הכלים ההרסניים מזויפים כמו ב-test_linux_shrink_2547.py. מה שנבדק הוא מה
שיצא (קוד יציאה, פלט, הקריאות לכלים והקבצים שנכתבו), לא "רץ בלי שגיאה".
"""
import pytest

from test_linux_shrink_2547 import BTRFS, EXT, ROOT, shell

# --- ext4 ---------------------------------------------------------------------------

GEOM_STUB = {"dumpe2fs": 'printf "%s\\n" "$HEADER"'}


def head(count="16", size="4096", free="5"):
    return f"Block count:  {count}\nBlock size:   {size}\nFree blocks:  {free}"


@pytest.mark.parametrize("header,want", [
    (head(), (0, "45056")),                                     # (16-5)*4096
    (head(size="1024"), (0, "11264")),                          # 1024 הוא הגבול התחתון המותר
    (head(size="512"), (1, "")),                                # מתחת ל-1024
    (head(free="17"), (1, "")),                                 # יותר חופשיים מהכול
    (head(free="16"), (0, "0")),                                # בדיוק הכול חופשי -- מותר
    ("Block count:  16\n" + head(), (1, "")),                   # שורה כפולה: אין ניחוש איזו נכונה
])
def test_ext4_geometry_accepts_only_a_clean_superblock(tmp_path, header, want):
    result = shell(tmp_path, EXT + "ext4_geometry source used", GEOM_STUB, HEADER=header)
    assert (result.returncode, result.stdout.strip()) == want, result.stderr


RESIZE_STUBS = {
    "dumpe2fs": 'printf "Block count:  %s\\nBlock size:   4096\\nFree blocks:  5\\n" "$(cat count)"',
    "e2fsck": "exit 0",
    # כמו resize2fs אמיתי: הגודל החדש נכתב; RESIZE_NOOP=1 הוא כלי שהחזיר 0 ולא שינה דבר
    "resize2fs": 'echo "$*" >> calls; case "$1" in -M) ;; *) [ "$RESIZE_NOOP" = 1 ] || echo "$2" > count ;; esac',
}


def run_ext4(tmp_path, planned, noop="0"):
    body = EXT + f'echo 16 > count; shrink_ext4 view {planned} || {{ echo "$LC_ERROR"; exit 1; }}'
    result = shell(tmp_path, body, RESIZE_STUBS, RESIZE_NOOP=noop)
    return result, (tmp_path / "calls").read_text().splitlines()


def test_ext4_grows_the_minimum_to_the_planned_size(tmp_path):
    result, calls = run_ext4(tmp_path, 131072)          # 32 בלוקים, המינימום הוא 16
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == ["-M view", "view 32"]


def test_ext4_exact_minimum_is_not_resized_again(tmp_path):
    result, calls = run_ext4(tmp_path, 65536)
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == ["-M view"]


def test_ext4_resize_that_changed_nothing_is_a_failure(tmp_path):
    result, calls = run_ext4(tmp_path, 131072, noop="1")
    assert result.returncode == 1
    assert "נקראה בחזרה 65536, ולא 131072" in result.stdout
    assert calls == ["-M view", "view 32"]


# --- btrfs: הגאומטריה מה-superblock -------------------------------------------------

GOOD = "num_devices 1\nlog_root 0\ndev_item.devid 2\nsectorsize 4096\ndev_item.total_bytes 65536"
SUPER_STUB = {"btrfs": 'printf "%s\\n" "$SUPER"'}


@pytest.mark.parametrize("super_text,want", [
    (GOOD, (0, "2")),
    (GOOD + "\nflags 0x100000041(WRITTEN | SEEDING)", (1, "")),   # מערכת seed אינה נכתבת
    (GOOD + "\nnum_devices 1", (1, "")),                          # שורה כפולה
    (GOOD + "\ndev_item.devid 2", (1, "")),                       # השדה המבוקש פעמיים
    (GOOD.replace("devid 2", "devid 0"), (1, "")),                # אפס אינו מזהה תקין
    (GOOD.replace("devid 2", "devid x2"), (1, "")),               # לא מספר
    (GOOD.replace("devid 2", "devid 02"), (1, "")),               # אפס מוביל
])
def test_btrfs_geometry_accepts_only_a_clean_superblock(tmp_path, super_text, want):
    result = shell(tmp_path, BTRFS + "btrfs_geometry dev dev_item.devid", SUPER_STUB, SUPER=super_text)
    assert (result.returncode, result.stdout.strip()) == want, result.stderr


# --- btrfs: הכיווץ עצמו -------------------------------------------------------------

BT_TOOL = """
echo "$*" >> calls
case "$1 $2" in
  "inspect-internal dump-super")
    printf 'num_devices 1\\nlog_root 0\\ndev_item.devid 2\\nsectorsize 4096\\ndev_item.total_bytes %s\\n' "$TOTAL" ;;
  "filesystem show") echo "$SHOW" ;;
  "filesystem resize") exit 0 ;;
  *) exit 7 ;;
esac
"""
STAT_SPLIT = 'case "$4" in view) echo fe:1 ;; source) echo 8:1 ;; *) exit 1 ;; esac'


def run_btrfs(tmp_path, planned, *, total, show="devid 2 size 1048576 used 65536 path view", stat=STAT_SPLIT):
    for name in ("source", "view"):
        (tmp_path / name).touch()
    result = shell(tmp_path, BTRFS + f'shrink_btrfs view {planned} || {{ echo "$LC_ERROR"; exit 1; }}',
                   {"btrfs": BT_TOOL, "stat": stat, "mount": 'echo "mount $*" >> calls',
                    "umount": "echo umount >> calls"}, TOTAL=str(total), SHOW=show)
    calls = tmp_path / "calls"
    return result, (calls.read_text().splitlines() if calls.exists() else [])


def test_btrfs_target_is_rounded_down_to_the_sector(tmp_path):
    result, calls = run_btrfs(tmp_path, 70000, total=69632)     # 70000 // 4096 * 4096
    assert result.returncode == 0, result.stdout + result.stderr
    resizes = [c for c in calls if c.startswith("filesystem resize ")]
    assert len(resizes) == 1 and resizes[0].startswith("filesystem resize 2:69632 "), resizes


def test_btrfs_first_mount_is_read_only(tmp_path):
    result, calls = run_btrfs(tmp_path, 65536, total=65536)
    assert result.returncode == 0, result.stdout + result.stderr
    first_mount = [c for c in calls if c.startswith("mount ")][0]
    assert first_mount.startswith("mount -t btrfs -o ro,subvolid=5 view ")


def test_btrfs_device_listed_in_the_wrong_column_is_not_the_copy(tmp_path):
    result, calls = run_btrfs(tmp_path, 65536, total=65536, show="devid 2 size 1048576 used 65536 PATH view")
    assert result.returncode == 1
    assert "אינו העותק" in result.stdout
    assert not any(c.startswith("filesystem resize") or "remount" in c for c in calls)


def test_btrfs_zero_device_numbers_are_not_a_view(tmp_path):
    result, calls = run_btrfs(tmp_path, 65536, total=65536, stat="echo 0:0")
    assert result.returncode == 1
    assert "הכנת העגינה של btrfs נכשלה" in result.stdout
    assert not any(c.startswith("mount ") for c in calls)


# --- shrinkmem.sh: סגירת הרשומה והערה בשרת ------------------------------------------

MEM = f'. "{ROOT.as_posix()}/agent/lib/shrink/shrinkmem.sh"; '
MEM_PRE = (
    "json_escape() { printf '%s' \"$1\"; }; disk_serial() { printf '%s' \"$SERIAL\"; }; "
    "json_get() { cat \"$1\"; }; log() { echo \"$*\" >> \"$RUN_DIR/log\"; }; "
    "SERVER=http://srv HTTP_TIMEOUT=5 HTTP_RETRIES=0 MAC=aa:bb; mkdir -p targets/sda; "
)
# curl מזויף: גוף התשובה ל-`-o`, קוד ה-HTTP ל-stdout; CURL_RC != 0 = השרת לא נשאל
CURL = ('while [ $# -gt 0 ]; do case "$1" in -o) out=$2 ;; esac; shift; done; '
        '[ "$CURL_RC" = 0 ] || exit "$CURL_RC"; printf "%s" "$RESP" > "$out"; printf "%s" "$CODE"')


def mem(tmp_path, body, *, code="200", resp="true", curl_rc="0", serial="S1"):
    result = shell(tmp_path, MEM + MEM_PRE + body, {"curl": CURL},
                   CODE=code, RESP=resp, CURL_RC=curl_rc, SERIAL=serial)
    log = tmp_path / "log"
    return result, (log.read_text().splitlines() if log.exists() else [])


def test_close_record_success_reports_zero_and_forgets_the_id(tmp_path):
    result, log = mem(tmp_path, "echo 7 > targets/sda/shrink_id; shrink_close_record sda")
    assert result.returncode == 0, result.stderr
    assert log == ["shrink record 7 closed on the server for sda"]
    assert not (tmp_path / "targets/sda/shrink_id").exists()
    assert (tmp_path / "shrink_close.json").read_text() == '{"mac":"aa:bb","serial":"S1","id":7}'


@pytest.mark.parametrize("code,resp,curl_rc,http", [
    ("200", "false", "0", "200"),      # 200 בלי ok:true אינו סגירה
    ("500", "true", "0", "500"),       # ok:true עם קוד שגיאה אינו סגירה
    ("200", "true", "7", "000"),       # השרת לא נשאל בכלל
])
def test_close_record_that_the_server_did_not_confirm_is_a_failure(tmp_path, code, resp, curl_rc, http):
    result, log = mem(tmp_path, "echo 7 > targets/sda/shrink_id; shrink_close_record sda",
                      code=code, resp=resp, curl_rc=curl_rc)
    assert result.returncode == 1
    assert log == [f"WARNING: sda: the server did not close shrink record 7 (http {http}) "
                   "-- it stays in the console until cleared"]


@pytest.mark.parametrize("code,warned", [("200", False), ("500", True)])
def test_note_record_logs_a_warning_only_when_the_server_refused(tmp_path, code, warned):
    result, log = mem(tmp_path, "shrink_note_record sda why", code=code)
    assert result.returncode == 0, result.stderr
    want = ["WARNING: sda: the reason was not delivered to the server (shrink-note http 500)"] if warned else []
    assert log == want


OPEN_ROWS = "5|S1|3|2048|1000|t|g|n|a|1|x\n6||3|4096|1000|t|g|n|a|1|x\n"


@pytest.mark.parametrize("serial,want", [
    ("S1", (0, "5|S1|3|2048|1000|t|g|n|a|1|x")),
    ("S2", (1, "")),
    ("", (1, "")),                 # בלי סידורי אין התאמה -- גם לא לשורה שהסידורי שלה ריק
])
def test_pending_rows_are_matched_by_a_known_serial_only(tmp_path, serial, want):
    result, _ = mem(tmp_path, f"printf '{OPEN_ROWS}' > shrink_open; shrink_pending_for sda", serial=serial)
    assert (result.returncode, result.stdout.strip()) == want, result.stderr
