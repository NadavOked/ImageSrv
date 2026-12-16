#!/usr/bin/env bash
# server-upgrade.sh — מסלול השדרוג של #748/#1193. רץ דרך
# `systemd-run --collect`, מנותק מתהליך
# imagesrv-server, כי הצעד האחרון כאן הוא restart שלו.
#
# שימוש: server-upgrade.sh <tag> <repo-dir>
#
# מה שהוא עושה, בסדר הזה, ולמה בסדר הזה (‏#1131 ס' 5–6):
#   0. סבב פתוח/רץ = לא משדרגים (גם כשמופעל ידנית, לא רק מהקונסולה).
#   1. יעד החזרה — הקומיט שהעץ עליו לפני הריצה (‏#1546); השם מ-update_previous
#      רק כשהוא מצביע עליו.
#   2. fetch, אימות חתימת התג (#1277), checkout — מחוץ לארגז החול של שרת ה-web.
#   3. יחידות systemd — קודם, כדי ש-daemon-reload יראה כל שינוי בהן.
#   3א. ‏#1411: עדכוני האבטחה של Debian מהמאגר שבגרסה החתומה בלבד
#      (deploy/security-upgrade.sh) — שלב `packages`; כשל = חזרה לתג הקודם.
#   4. initrd (#1230) — tools/boot-payload-build.sh לפי הדגלים השמורים, מול
#      הקרנל שנגזר עכשיו. בלי דגלים — ברירת המחדל המתועדת (‏#1546), לא דילוג.
#   5. restart, ואז **ראיה חיובית** שהחדש רץ: is-active + `/health/live`
#      שמדווח בדיוק את התג + verify-boot-payload.sh.
#   5א. ‏#3224: חומת האש שנכתבה בגרסה שקדמה ל-known_macs נכתבת מחדש בעליית השרת
#      החדש; כאן הראיה — ההצהרה בקובץ והקבוצה בחומת האש החיה. כשל = חזרה לתג הקודם.
#   5ב. ‏#1361: restart למסך השרת (imagesrv-dcui) — אחרי האימות; כשל = אזהרה.
#   6. כשל בראיה → checkout לתג הקודם, יחידות, restart, וסטטוס `failed`
#      עם הסיבה ב-DB (דרך update._set_status) — הקונסולה מציגה אותו.
#   ‏#1301: כל מעבר שלב נכתב לסטטוס (stage + חותמת ב-stages), וכשל נושא reason
#      שמכונה קוראת — מסך העדכון בקונסולה מציג לפיהם, לא לפי הטקסט העברי.
#
# ‏#1074: שדרוג אינו מפעיל את חומת האש הראשית. שרת קיים לא ינותק. (‏#1334:
# חבילת nftables מותקנת בצעד 3ב — הטבלה של ה-VM בלבד, לא ה-ruleset הראשי.)
#
# ‏#1334, צעד 3ב: deploy/vmupdate-host.sh של התג החדש (חבילות + המשתמש
# imagesrv-vm). כשל **אינו** מפיל את העדכון — השרת מתעדכן, ו"עדכון ב-VM"
# לא זמין — וגם אינו נבלע: הסיבה נכתבת לסטטוס (`warning`), והקונסולה מציגה
# "אומת — אבל …". המנוע עצמו מסרב בשם (missing_tool/vm_user) עד שזה יתוקן.
#
# משתני סביבה (לבדיקות — בייצור ברירות המחדל): IMAGESRV_DATA_DIR,
# IMAGESRV_UNIT_DIR, IMAGESRV_JOURNALD_DIR, IMAGESRV_INITRD_FLAGS, IMAGESRV_ISO_MANIFEST,
# IMAGESRV_HTTP_ROOT, IMAGESRV_UPGRADE_LOG, IMAGESRV_CONSOLE_URL,
# IMAGESRV_LIVE_WAIT, IMAGESRV_SPLASH_DIR.
# ‏#2419: ‏`-E` (errtrace) — ה-ERR trap שלמטה חל גם בתוך פונקציות. בלעדיו כשל
# בתוך `stage()` (סמן השחזור) אחרי ה-checkout יצא ב-`set -e` בלי rollback.
set -Eeuo pipefail

die() { echo "server-upgrade: $*" >&2; exit 1; }

[[ $# -eq 2 ]] || die "usage: server-upgrade.sh <tag> <repo-dir>"
TAG=$1
REPO_DIR=$2
DATA_DIR="${IMAGESRV_DATA_DIR:-/var/lib/imagesrv}"
DB="$DATA_DIR/imagesrv.db"
UNIT_DIR="${IMAGESRV_UNIT_DIR:-/etc/systemd/system}"
JOURNALD_DIR="${IMAGESRV_JOURNALD_DIR:-/etc/systemd/journald.conf.d}"
FLAGS_FILE="${IMAGESRV_INITRD_FLAGS:-/etc/imagesrv/initrd.flags}"
ISO_MANIFEST="${IMAGESRV_ISO_MANIFEST:-/etc/imagesrv/iso-release.json}"
HTTP_ROOT="${IMAGESRV_HTTP_ROOT:-/srv/imagesrv/boot}"
TFTP_ROOT="${IMAGESRV_TFTP_ROOT:-/srv/tftp}"   # #3222: grub/i386-pc/core.0
UPGRADE_STATE="${IMAGESRV_UPGRADE_STATE:-$DATA_DIR/server-upgrade.state}"
# ‏#2795: הסמן שורד חיתוך (fsync, ‏#2623) — אבל מה שהוא מתאר לא שרד: 13 יחידות
# ריקות ב-/etc/systemd/system (ריקה = masked, גם יחידת השחזור), אובייקטים ריקים
# ב-.git ו-65 קבצים ריקים בעץ (‏ESXi, 10/11, חיתוך 2 ש' אחרי `packages`).
# שלושה דברים, כל אחד סוגר חלון אחר:
#   * sync_upgrade_fs לפני כל מעבר של הסמן (stage, ‏payload_saved, הסרה) — שלב
#     שהסמן נקב בו הוא שלב שהכתיבות שלו על הדיסק.
#   * install_atomic ליחידות ולעותק סקריפט השחזור — חיתוך **בתוך** שלב (בין
#     ה-install ל-sync) משאיר בשם את הישן או את החדש, לא קובץ ריק.
#   * core.fsync ל-git — אובייקט ו-ref נכתבים לדיסק לפני שמשהו מצביע עליהם.
# עץ עבודה שנקטע באמצע checkout אינו נכתב אטומית (git אינו עושה fsync לקבצים);
# השחזור מחזיר אותו ב-`checkout -f` מהאובייקטים, שכבר על הדיסק.
RECOVER_COPY="${IMAGESRV_RECOVER_COPY:-/usr/local/sbin/imagesrv-upgrade-recover}"
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.fsync GIT_CONFIG_VALUE_0=objects,index,reference
sync_upgrade_fs() {   # syncfs לכל מערכת קבצים שהריצה כותבת אליה; כשל = 1, בשם
    local d
    for d in "$REPO_DIR" "$UNIT_DIR" "$HTTP_ROOT" "$(dirname "$FLAGS_FILE")" "$(dirname "$UPGRADE_STATE")"; do
        [[ -e "$d" ]] || continue
        sync -f "$d" || { echo "server-upgrade: sync -f $d נכשל — מה שנכתב שם עלול לא לשרוד חיתוך חשמל" >&2; return 1; }
    done
}
# ‏`install` ליעד מוחק ויוצר קובץ חדש, וחיתוך לפני שהנתונים שלו נכתבו משאיר קובץ
# ריק. כותבים לידו, fsync, ‏rename מעליו ו-fsync לתיקייה.
install_atomic() {   # install_atomic <mode> <src> <dest>
    local tmp="${3%/*}/.${3##*/}.tmp"
    install -m "$1" "$2" "$tmp" && sync "$tmp" && mv -f "$tmp" "$3" && sync "${3%/*}" \
        || { rm -f "$tmp"; return 1; }
}
# ‏#2626: מחיקת הסמן היא שינוי של התיקייה — בלי sync אליה, חיתוך חשמל מיד אחריה
# מחזיר את הסמן והשחזור באתחול ירוץ על עדכון שהצליח. כשל ב-sync נכתב ללוג
# ולא נבלע; הוא אינו מפיל את הריצה (היא בדרך החוצה, וה-ERR trap היה מחזיר
# אחורה עדכון שאומת) — ולכן הקריאות הן `drop_marker || :`.
drop_marker() {
    # ‏#2795: מה שהריצה השאירה (העץ, היחידות, המטען) — לפני שהסמן שמתאר אותו יורד.
    # כשל נאמר בלוג (בתוך sync_upgrade_fs), והסמן יורד בכל זאת: סמן שנשאר על עדכון
    # שאומת היה מחזיר אותו אחורה באתחול הבא.
    local t0=$SECONDS     # C-SYS-17 (#3127): how long the two syncs took -- said whether they worked or not
    sync_upgrade_fs || :
    rm -f "$UPGRADE_STATE"
    sync -f "$(dirname "$UPGRADE_STATE")"         || { echo "server-upgrade: sync של תיקיית הסמן נכשל — חיתוך חשמל עכשיו עלול להחזיר את $UPGRADE_STATE (אחרי $((SECONDS - t0)) s)" >&2; return 1; }
    echo "server-upgrade: marker dropped, syncs took $((SECONDS - t0)) s"
}
PREV=""         # התג הקודם — נקרא בשלב 1; ריק עד אז (set_status קורא אותו)
INITRD_NOTE=""   # נקבע בחזרה — האם המטען הקודם הוחזר
# ‏#1287: עותק המטען הקודם (initrd/vmlinuz) — מוחזר יחד עם הקוד בחזרה.
PAYLOAD_SAVE="$HTTP_ROOT/.pre-upgrade"
PAYLOAD_SAVED=0  # 1 רק אחרי שהעותק של **הריצה הזו** הושלם
# ‏#1957: הטיימרים שהריצה הזו הפעילה — החזרה מכבה את אלה שאין בעץ הישן.
ENABLED_TIMERS=()
FAILED_TIMER=""
TIMER_NOTE=""
LOG="${IMAGESRV_UPGRADE_LOG:-/var/log/imagesrv/server-upgrade.log}"
CONSOLE_URL="${IMAGESRV_CONSOLE_URL:-https://127.0.0.1}"
LIVE_WAIT="${IMAGESRV_LIVE_WAIT:-90}"
CERT="$DATA_DIR/console-tls/console.crt"
[[ -f "$CERT" ]] || CERT=""

mkdir -p "$(dirname "$LOG")" 2>/dev/null || true
exec >>"$LOG" 2>&1
echo "--- $(date -Is) upgrading to $TAG in $REPO_DIR ---"

cd "$REPO_DIR" || die "no such repo dir: $REPO_DIR"

# ‏#1301: הריצה הזו — מתי התחילה. אם update.py כתב זה עתה `running` לאותו תג
# (עם started_at/by/from), זו אותה ריצה והשעון בקונסולה ממשיך ממנו; אחרת
# (הפעלה ידנית) — עכשיו. כשל הקריאה אינו עוצר שדרוג: השעה מ-date.
RUN_STARTED="$(python3 - "$REPO_DIR" "$DB" "$TAG" <<'PYEOF'
import json, sys
repo, db, tag = sys.argv[1:4]
sys.path.insert(0, repo)
from server.db import connect, get_setting, now_iso
from server import update
try:
    old = json.loads(get_setting(connect(db), update.STATUS_KEY) or "null")
except ValueError:
    old = None
ok = isinstance(old, dict) and old.get("state") == "running" and old.get("tag") == tag
print(old["started_at"] if ok and old.get("started_at") else now_iso())
PYEOF
)" || RUN_STARTED=""
[[ -n "$RUN_STARTED" ]] || RUN_STARTED="$(date -u +%Y-%m-%dT%H:%M:%S+00:00)"
STAGE=""   # fetch | verify | install | restart | done — נכתב ב-stage()
STAGE_AT=$SECONDS   # C-SYS-18 (#3127): when the stage that is running began, for stage_took
# ‏#1334: אזהרה של הריצה (‏"עדכון ב-VM לא זמין: …") — נקבעת בצעד 3ב ועוברת בכל
# כתיבה מכאן והלאה, כך ש-stage()/done אינם מוחקים אותה. ריק = אין.
UPGRADE_WARNING=""

# סטטוס לקונסולה — אותו מפתח ואותה פונקציה של update.py, לא עותק.
# ‏#1301: בכל כתיבה — השלב, ‏started_at וחותמת לכל שלב (‏stages), ובכשל `reason`
# (‏round|fetch|signature|install|timeout|rollback) ו-`detail` (סיבת הכשל בלבד, בלי
# תוצאת החזרה). ‏`error` נשאר הטקסט המלא כמו קודם. רק ‏API יציב של server/ (db,
# ‏update.STATUS_KEY/_set_status): אחרי חזרה ה-python הוא של התג הקודם.
set_status() {   # set_status <state> [<error>] [<reason>] [<detail>]
    python3 - "$REPO_DIR" "$DB" "$TAG" "$PREV" "$RUN_STARTED" "$STAGE" "$1" "${2:-}" "${3:-}" "${4:-}" "$UPGRADE_WARNING" <<'PYEOF' || echo "server-upgrade: כתיבת הסטטוס ל-DB נכשלה"
import json, sys
repo, db, tag, prev, started, stage, state, error, reason, detail, warning = sys.argv[1:12]
sys.path.insert(0, repo)
from server.db import connect, get_setting, journal, now_iso
from server import update
conn = connect(db)
try:
    old = json.loads(get_setting(conn, update.STATUS_KEY) or "null")
except ValueError:
    old = None
same = isinstance(old, dict) and old.get("started_at") == started and old.get("tag") == tag
stages = dict(old.get("stages") or {}) if same else {}
if stage and stage not in stages:
    stages[stage] = now_iso()
doc = {"state": state, "tag": tag, "started_at": started, "stages": stages,
       "from": (old.get("from") if same else None) or prev or None,
       "by": old.get("by") if same else None}
if stage:
    doc["stage"] = stage
for key, value in (("error", error), ("reason", reason), ("detail", detail), ("warning", warning)):
    if value:
        doc[key] = value
update._set_status(conn, doc)
if state in ("failed", "done"):
    journal(conn, "update_apply_" + state,
            f"{tag}: {reason or stage}" + (f" — {error}" if error else ""),
            doc["by"] or "server-upgrade")
PYEOF
}
# ‏#1893: סמן עמיד (fsync + rename) של מה שהריצה הזו כבר עשתה — מה שיחידת
# imagesrv-upgrade-recover קוראת באתחול שאחרי הפסקת חשמל. ‏db_snap_ver ו-payload_saved
# הם של **הריצה הזו** בלבד: עותק DB או מטען שנשארו מעדכון קודם אינם דרך חזרה ממנה.
write_recovery_marker() {
    python3 - "$UPGRADE_STATE" "$REPO_DIR" "$PREV" "$TAG" "$STAGE" "$HTTP_ROOT" \
        "${DB_SNAP_VER:-}" "$PAYLOAD_SAVED" <<'PYEOF'
import json, os, sys
path, repo, previous, tag, stage, http_root, db_snap_ver, payload_saved = sys.argv[1:]
tmp = path + ".tmp"
os.makedirs(os.path.dirname(path), exist_ok=True)
with open(tmp, "w", encoding="utf-8") as f:
    # ‏#3871: "ports" אומר לשרת החדש שהסקריפט הזה מחפש אותו בפורטי 77xx. בלעדיו (סקריפט של תג ישן, #2350) השרת
    # אינו כותב מחדש את חומת האש ואת ה-bootstrap של GRUB, כי התג הקודם עומד לחזור (deploy_net.upgrade_hold).
    json.dump({"repo": repo, "previous": previous, "tag": tag, "stage": stage,
               "http_root": http_root, "db_snap_ver": db_snap_ver,
               "payload_saved": payload_saved == "1", "ports": "77xx"}, f)
    f.flush(); os.fsync(f.fileno())
os.replace(tmp, path)
# ‏#2623: ה-rename עצמו הוא שינוי של התיקייה — בלי fsync אליה, חיתוך חשמל מיד
# אחריו משאיר רק את `.tmp` (נמדד ב-VM, 07/11) והשחזור לא יודע שהיה עדכון.
dir_fd = os.open(os.path.dirname(path), os.O_RDONLY)
try:
    os.fsync(dir_fd)
finally:
    os.close(dir_fd)
PYEOF
}
# ‏#2795: sync לפני הסטטוס ולפני הסמן — שניהם אומרים "השלב הקודם נגמר".
# C-SYS-18 (#3127): the stage stamps in the status say when a stage began; nothing said how long it ran. One line per stage
# that ends (and for the one that fails, in rollback) -- the unit's journal, never a decision.
stage_took() { [[ -z "$STAGE" ]] || echo "server-upgrade: stage $STAGE $1 $((SECONDS - STAGE_AT)) s"; }
stage() { stage_took took; STAGE=$1; STAGE_AT=$SECONDS; sync_upgrade_fs; set_status running; write_recovery_marker; }

# 0. השרת עסוק? — ‏#1891: אותה הגדרה בדיוק כמו "החל עדכון" והאתחול המתוזמן
# (‏auto_reboot.busy_reason): סבב, סבב חדר גם בין גלים, קליטה רצה, העברה בין
# אתרים, שיכפול מקומי. בלי בדיקת "עדכון רץ" — זה העדכון עצמו; ובלי עדכון VM,
# העלאת אימג' וקבלה משרת אחר — הם חיים בתהליך השרת (‏server/system/inflight.py),
# ו"החל עדכון" בדק אותם לפני ששיגר אותנו. DB שלא נקרא =
# לא יודעים = לא משדרגים (עיקרון 5: "לא הצלחנו לבדוק" אינו "לא עסוק").
# מנהל שלחץ "עדכן בכל זאת" (‏`forced` בסטטוס של **הריצה הזו** — running, אותו
# תג) כבר ראה את החסימה ואישר; היא נרשמה ביומן, והסקריפט אינו מסרב שוב.
ROUND="$(python3 - "$REPO_DIR" "$DB" "$TAG" <<'PYEOF'
import sys, types
repo, db, tag = sys.argv[1:4]
sys.path.insert(0, repo)
from server import auto_reboot, update
from server.db import connect
conn = connect(db)
reason = auto_reboot.busy_reason(types.SimpleNamespace(conn=conn), include_update=False, site="server_upgrade")
doc = update.get_status(conn) or {}
forced = doc.get("state") == "running" and doc.get("tag") == tag and doc.get("forced")
if reason and forced:
    print(f"server-upgrade: עסוק ({reason}) — ממשיכים: המנהל אישר מעל החסימה", file=sys.stderr)
print("none" if not reason or forced else reason)
PYEOF
)" || die "לא הצלחתי לבדוק אם השרת עסוק ($DB) — לא משדרגים"
[[ "$ROUND" == "none" ]] || { set_status failed "$ROUND — השדרוג לא התחיל" round "$ROUND — השדרוג לא התחיל"; die "$ROUND — לא משדרגים"; }

# 1. התג הקודם — יעד החזרה. update.py שומר אותו לפני ה-checkout.
PREV="$(python3 - "$REPO_DIR" "$DB" <<'PYEOF'
import sys
repo, db = sys.argv[1:3]
sys.path.insert(0, repo)
from server.db import connect, get_setting
from server import update
print(get_setting(connect(db), update.PREVIOUS_KEY) or "")
PYEOF
)" || die "קריאת התג הקודם מה-DB נכשלה"
# ‏#1546: יעד החזרה הוא מה שהעץ עליו **עכשיו** — לא רק מה שב-DB. בהרצה ידנית
# ‏update_previous ריק (שרת חיפה, 17/10: כשל בלי checkout ובלי restart), ואחרי
# עדכון קודם הוא נשאר על התג שלפני **אותו** עדכון. השם מה-DB נשמר רק כשהוא
# מצביע על אותו קומיט. בלי HEAD קריא — לא משדרגים: אין לאן לחזור.
if ! PRE_HEAD="$(git rev-parse HEAD 2>&1)" || [[ -z "$PRE_HEAD" ]]; then
    why="git rev-parse HEAD נכשל לפני השדרוג (${PRE_HEAD:-בלי פלט}) — אין יעד חזרה, לא משדרגים"
    set_status failed "$why" install "$why"
    die "$why"
fi

if [[ -z "$PREV" ]]; then
    echo "אין תג קודם שמור (update_previous) — יעד החזרה הוא הקומיט הנוכחי $PRE_HEAD"
    PREV="$PRE_HEAD"
# ‏`|| true`: תג שלא נפתר אינו ראיה שזה אותו קומיט — ולכן יעד החזרה הוא HEAD.
elif [[ "$(git rev-parse --verify -q "$PREV^{commit}" || true)" != "$PRE_HEAD" ]]; then
    echo "update_previous ($PREV) אינו מה שהעץ עליו — יעד החזרה הוא הקומיט הנוכחי $PRE_HEAD"
    PREV="$PRE_HEAD"
fi

# 2. רק היחידה המנותקת רשאית לכתוב לעץ. כשל git נכתב לסטטוס כלשונו,
# ולפני שנגענו ביחידות, ב-initrd או בשירות הרץ.
stage fetch
if ! git_error="$(git -C "$REPO_DIR" fetch --no-tags origin "refs/tags/$TAG:refs/tags/$TAG" 2>&1)"; then
    why="git fetch $TAG נכשל: $git_error"
    set_status failed "$why" fetch "$why"
    drop_marker || :
    die "$why"
fi
# ‏#1277: התג חתום במפתח שהעץ **המותקן** סומך עליו — לפני ה-checkout, כלומר
# לפני שקוד מהתג רץ. המאמת וקובץ המפתחות נקראים מהעץ הנוכחי (ה-fetch אינו
# נוגע בעץ העבודה): גרסה שנחתמה במפתח זר אינה מביאה איתה את המפתח שיאשר
# אותה. "לא נבדק" (2) הוא סירוב בדיוק כמו "לא חתום" (1), והצלחה דורשת ראיה
# חיובית — קוד 0 **וגם** שורת `signed:` (עיקרון 5).
SIGNERS="$REPO_DIR/deploy/release-signers"
stage verify
if sig="$(python3 -I "$REPO_DIR/tools/verify-release-tag.py" "$REPO_DIR" "$TAG" "$SIGNERS" 2>&1)" \
        && [[ "$sig" == "signed: "* ]]; then
    echo "חתימה: $TAG $sig"
else
    why="התג $TAG לא אומת כחתום — העדכון נדחה, העץ לא הוחלף: ${sig:-המאמת לא החזיר דבר}"
    set_status failed "$why" signature "$why"
    drop_marker || :
    die "$why"
fi
# ‏#1894: עותק עקבי של ה-DB (‏sqlite backup — נכון גם תחת WAL ושרת רץ) לפני
# שקוד חדש נוגע בו. החזרה משחזרת אותו רק אם הגרסה החדשה באמת מיגרה (‏user_version
# עלה) — אחרת אין סיבה לאבד את מה שנרשם בינתיים. בלי עותק — לא משדרגים.
DB_SNAPSHOT="$DB.pre-upgrade"
DB_NOTE=""
# ‏#2508: עותק קיים **אינו נדרס** כשקוד התג אינו פותח את ה-DB הנוכחי (‏SCHEMA_VERSION
# שלו נמוך מ-user_version — חזרה לגרסה שלפני מיגרציה). אז העותק הקיים הוא הדרך
# היחידה חזרה, וההודעה של db.SchemaError (בקוד **הישן**, ולכן השם אינו משתנה)
# מפנה אליו; עותק של DB שהתג מסרב לו אינו דרך חזרה משום דבר, והחזרה בריצה הזו
# אינה משחזרת DB (‏DB_SNAP_VER ריק — גם בסמן של #1893). גרסת התג נקראת מ-git,
# ו"לא נקראה" עוצר כמו עותק שנכשל (עיקרון 5). תג בלי השורה קודם ל-#1894 ואינו מסרב.
DB_KEEP=""
if [[ -f "$DB_SNAPSHOT" ]]; then
    if ! target_db="$(git -C "$REPO_DIR" show "$TAG:server/db.py" 2>&1)" \
            || ! db_now="$(python3 -c 'import sqlite3, sys; print(sqlite3.connect(sys.argv[1]).execute("PRAGMA user_version").fetchone()[0])' "$DB" 2>&1)" \
            || [[ ! "$db_now" =~ ^[0-9]+$ ]]; then
        why="לא נקבע אם $TAG פותח את ה-DB הנוכחי (${db_now:-$target_db}) — לא משדרגים: העותק $DB_SNAPSHOT עלול להיות הדרך היחידה חזרה"
        set_status failed "$why" install "$why"
        drop_marker || :
        die "$why"
    fi
    target_schema="$(sed -n '/^SCHEMA_VERSION = [0-9]/{s/^SCHEMA_VERSION = \([0-9][0-9]*\).*/\1/p;q;}' <<<"$target_db")"
    if [[ -n "$target_schema" ]] && (( target_schema < db_now )); then
        DB_KEEP="$db_now"
    fi
fi
if [[ -n "$DB_KEEP" ]]; then
    DB_SNAP_VER=""
    DB_NOTE=" (‏$TAG אינו פותח DB מגרסת סכמה $DB_KEEP — העותק שלפני העדכון, $DB_SNAPSHOT, נשמר ולא נדרס; ‏#2508)"
    echo "ה-DB לא הועתק:$DB_NOTE"
elif ! DB_SNAP_VER="$(python3 - "$DB" "$DB_SNAPSHOT" <<'PYEOF' 2>&1
import os, sqlite3, sys
src, dst = sys.argv[1:3]
tmp = dst + ".tmp"
if os.path.exists(tmp):
    os.unlink(tmp)
old = os.umask(0o077)          # הקובץ מחזיק סודות (סיסמאות, MFA, console_secret)
try:
    source, copy = sqlite3.connect(src), sqlite3.connect(tmp)
    source.backup(copy)
    version = copy.execute("PRAGMA user_version").fetchone()[0]
    copy.close()
    source.close()
finally:
    os.umask(old)
os.replace(tmp, dst)
# ‏#2623: אותו כלל כמו הסמן — עותק שה-rename שלו לא נכתב לתיקייה נעלם בחיתוך חשמל,
# והשחזור מדלג עליו בשקט (‏`-f $DB.pre-upgrade`) ומשאיר DB שמיגרה.
dir_fd = os.open(os.path.dirname(os.path.abspath(dst)), os.O_RDONLY)
try:
    os.fsync(dir_fd)
finally:
    os.close(dir_fd)
print(version)
PYEOF
)" || [[ ! "$DB_SNAP_VER" =~ ^[0-9]+$ ]]; then
    why="העתקת ה-DB לפני העדכון ($DB_SNAPSHOT) נכשלה — לא משדרגים בלי דרך חזרה: $DB_SNAP_VER"
    set_status failed "$why" install "$why"
    drop_marker || :
    die "$why"
else
    echo "ה-DB הועתק ל-$DB_SNAPSHOT (גרסת סכמה $DB_SNAP_VER)"
fi

stage install
if ! git_error="$(git -C "$REPO_DIR" checkout --detach "$TAG" 2>&1)"; then
    why="git checkout --detach $TAG נכשל: $git_error"
    set_status failed "$why" install "$why"
    drop_marker || :
    die "$why"
fi
# ‏#1957: יחידות הגרסה — ‏*.service וגם *.timer. גרסה בלי טיימרים היא אפס
# טיימרים (nullglob), לא glob מילולי שנכשל ב-install.
timer_files() {
    local files
    shopt -s nullglob
    files=(deploy/*.timer)
    shopt -u nullglob
    (( ${#files[@]} == 0 )) || printf '%s\n' "${files[@]}"
}
# ‏#2795: כל יחידה אטומית (install_atomic). קודם העותק הקבוע של סקריפט השחזור מחוץ
# לעץ — יחידת השחזור מריצה אותו ולא את העץ שה-checkout דורס בלי הגנה, ויחידה
# שמצביעה עליו לא תגיע לדיסק לפניו.
install_units() {
    local timers f
    mapfile -t timers < <(timer_files)
    if [[ -f tools/server-upgrade-recover.sh ]]; then
        install -d "${RECOVER_COPY%/*}" && install_atomic 0755 tools/server-upgrade-recover.sh "$RECOVER_COPY" \
            || return 1
    fi
    for f in deploy/*.service "${timers[@]}"; do
        install_atomic 0644 "$f" "$UNIT_DIR/${f##*/}" || return 1
    done
}
# ‏#1957: טיימר שהגרסה מביאה (#1895: גיבוי המסד) מופעל גם בעדכון, לא רק
# בהתקנה נקייה. ‏enable --now על טיימר שכבר פעיל אינו משנה דבר.
enable_timers() {
    local t name
    while IFS= read -r t; do
        name="${t##*/}"
        ENABLED_TIMERS+=("$name")   # לפני הניסיון: גם הפעלה חלקית מכובה בחזרה
        systemctl enable --now "$name" || { FAILED_TIMER="$name"; return 1; }
    done < <(timer_files)
}
# ‏#1957: חזרה לגרסה שאין לה את הטיימר — הוא מכובה ומוסר, אחרת הוא ממשיך
# להריץ יחידה מול מודול שאינו קיים. רץ אחרי ה-checkout לעץ הישן.
drop_new_timers() {
    local name
    for name in "${ENABLED_TIMERS[@]}"; do
        [[ ! -f "deploy/$name" ]] || continue
        if ! { systemctl disable --now "$name" && rm -f "$UNIT_DIR/$name"; }; then
            TIMER_NOTE="$TIMER_NOTE (כיבוי $name נכשל — הוא עדיין מופעל)"
        fi
    done
}
# ‏#2000: נקרא רק מתוך `if` ב-rollback, ושם `set -e` כבוי — בלי `||` בכל צעד,
# כשל ב-install_units נבלע, ורק ה-restart קבע אם "החזרה הצליחה". הצעד שנכשל
# נשמר בשמו ב-ROLLBACK_STEP, והחזרה מדווחת עליו (עיקרון 5).
ROLLBACK_STEP=""
install_units_and_restart() {
    install_units || { ROLLBACK_STEP="התקנת היחידות של $PREV ל-$UNIT_DIR"; return 1; }
    systemctl daemon-reload || { ROLLBACK_STEP="systemctl daemon-reload"; return 1; }
    systemctl restart imagesrv-server || { ROLLBACK_STEP="systemctl restart imagesrv-server"; return 1; }
}

# ‏#1287: הקבצים שהבנייה מחליפה — ה-vmlinuz וכל --output, באותו פענוח של
# tools/boot-payload-build.sh (שורה לבנייה, ‏# ושורה ריקה מדולגות). כאן ולא
# שם: יעד ישן שאין לו מצב "רשימה" היה חוסם חזרה לגרסה ישנה.
payload_files() {
    echo "$HTTP_ROOT/vmlinuz"
    if [[ "${payload_args[0]}" == --iso-default ]]; then
        printf '%s\n' "$HTTP_ROOT/initrd.img" "$HTTP_ROOT/initrd.img.gui"
        return
    fi
    local line words i
    while IFS= read -r line || [[ -n "$line" ]]; do
        [[ -n "$line" && "$line" != \#* ]] || continue
        read -r -a words <<<"$line"
        for i in "${!words[@]}"; do
            if [[ "${words[$i]}" == --output ]]; then echo "${words[$((i + 1))]:-}"; fi
        done
    done < "$FLAGS_FILE"   # קובץ שלא נקרא = סטטוס לא-אפס, לא רשימה חלקית
}

# מעתיק כל קובץ קיים ל-$PAYLOAD_SAVE/<n>, ורושם "<n> <נתיב>" ב-list. נקרא
# כ-`save_payload || rollback`, ושם `set -e` כבוי — לכן כל צעד נבדק בשמו.
save_payload() {
    local n=0 path files
    files="$(payload_files)" || return 1
    rm -rf "$PAYLOAD_SAVE" && mkdir -p "$PAYLOAD_SAVE" && : > "$PAYLOAD_SAVE/list" || return 1
    while IFS= read -r path; do
        [[ -n "$path" && -e "$path" ]] || continue
        cp -p "$path" "$PAYLOAD_SAVE/$n" && echo "$n $path" >> "$PAYLOAD_SAVE/list" || return 1
        n=$((n + 1))
    done <<<"$files"
    PAYLOAD_SAVED=1
    echo "המטען הקודם נשמר ב-$PAYLOAD_SAVE ($n קבצים)"
}

# מחזיר כל קובץ במקומו (העתקה ל-.restore ואז mv — מכונה שמורידה לא תקבל
# חצי קובץ) ומאמת ב-cmp. כל כשל = 1, והעותק נשאר לשחזור ידני.
restore_payload() {
    local n path
    while read -r n path; do
        cp -p "$PAYLOAD_SAVE/$n" "$path.restore" && mv -f "$path.restore" "$path" \
            && cmp -s "$PAYLOAD_SAVE/$n" "$path" || return 1
    done < "$PAYLOAD_SAVE/list" || return 1
    sync_upgrade_fs || return 1   # #2795: the restored files are on disk before their copy goes
    rm -rf "$PAYLOAD_SAVE"
}

# ‏#1301: <סוג> = ה-reason כשלא חזרנו — install (ברירת מחדל) או timeout (השרת החדש
# לא ענה בזמן). חזרה שהצליחה היא reason=rollback, כי זה מה שהמפעיל צריך לדעת: השרת
# עובד, על הגרסה הקודמת.
# ‏#1894: הגרסה החדשה עלתה ומיגרה את ה-DB (‏user_version גבוה מזה של העותק) — הקוד
# הישן מסרב לעלות על DB כזה (‏db.SchemaError), ולכן החזרה מחזירה גם אותו. השירות
# נעצר קודם: אין כותב בזמן השחזור. מה שנרשם מאז העדכון אובד — וזה נאמר בסטטוס.
restore_db_if_migrated() {
    local now out
    [[ -f "$DB_SNAPSHOT" && "${DB_SNAP_VER:-}" =~ ^[0-9]+$ ]] || return 0
    if ! now="$(python3 -c 'import sqlite3, sys; print(sqlite3.connect(sys.argv[1]).execute("PRAGMA user_version").fetchone()[0])' "$DB" 2>&1)" \
            || [[ ! "$now" =~ ^[0-9]+$ ]]; then
        DB_NOTE=" (גרסת הסכמה של ה-DB לא נקראה — ה-DB לא הוחזר; העותק ב-$DB_SNAPSHOT)"
        return 0
    fi
    (( now > DB_SNAP_VER )) || return 0
    if systemctl stop imagesrv-server && out="$(python3 - "$DB_SNAPSHOT" "$DB" <<'PYEOF' 2>&1
import sqlite3, sys
snap, live = sys.argv[1:3]
source, target = sqlite3.connect(snap), sqlite3.connect(live)
source.backup(target)
print(target.execute("PRAGMA user_version").fetchone()[0])
PYEOF
)" && [[ "$out" == "$DB_SNAP_VER" ]]; then
        DB_NOTE=" (ה-DB עבר מיגרציה בגרסה החדשה — סכמה $DB_SNAP_VER→$now — והוחזר לעותק שלפני העדכון; מה שנרשם מאז העדכון אבד)"
    else
        DB_NOTE=" (החזרת ה-DB לעותק שלפני העדכון נכשלה: ${out:-systemctl stop נכשל} — העותק ב-$DB_SNAPSHOT, והשרת הישן לא יעלה על ה-DB החדש)"
    fi
    echo "DB:$DB_NOTE"
}

# #2533: השולח של מנוע החתיכות (`/usr/local/bin/chunkcast`) נבנה מהעץ, ולכן הוא חוזר איתו: שרת
# שהוחזר לתג הקודם אינו נשאר עם בינארי של התג החדש (פרוטוקול אחר, דגלים אחרים).
CHUNKCAST_BIN="${IMAGESRV_SERVER_BIN_DIR:-/usr/local/bin}/chunkcast"
CHUNKCAST_SAVED=""   # "" = לא נגענו; none = לא היה בינארי לפני העדכון הזה; אחרת = העותק שנשמר
save_chunkcast() {
    if [[ -f "$CHUNKCAST_BIN" ]]; then
        cp -p "$CHUNKCAST_BIN" "$CHUNKCAST_BIN.before-upgrade" && CHUNKCAST_SAVED="$CHUNKCAST_BIN.before-upgrade"
    else
        CHUNKCAST_SAVED=none
    fi
}
restore_chunkcast() {
    case "$CHUNKCAST_SAVED" in
        "") ;;
        none) rm -f "$CHUNKCAST_BIN" ;;
        *) mv -f "$CHUNKCAST_SAVED" "$CHUNKCAST_BIN" \
               || echo "server-upgrade: the previous chunkcast was not put back -- it is at $CHUNKCAST_SAVED" ;;
    esac
    CHUNKCAST_SAVED=""
}

rollback() {   # rollback <סיבה> [<סוג>]
    local why="$1" cause="${2:-install}"
    trap - ERR
    echo "--- $(date -Is) upgrade to $TAG FAILED: $why ---"
    stage_took "failed after"
    echo "מחזיר ל-$PREV"
    ROLLBACK_STEP="git checkout --detach $PREV"
    if git checkout --detach "$PREV"; then
        drop_new_timers
        restore_db_if_migrated
        restore_chunkcast || :
        # המטען חוזר לפני ה-restart: השרת הישן עולה כבר מול ה-initrd שלו.
        if [[ "$PAYLOAD_SAVED" == 1 ]]; then
            if restore_payload; then
                INITRD_NOTE=" (וה-initrd הקודם הוחזר)"
            else
                INITRD_NOTE=" (החזרת ה-initrd הקודם נכשלה — העותק ב-$PAYLOAD_SAVE)"
            fi
            echo "מטען האתחול:$INITRD_NOTE"
        fi
        if install_units_and_restart; then
            set_status failed "$why · הוחזר ל-$PREV$INITRD_NOTE$DB_NOTE$TIMER_NOTE" rollback "$why"
            drop_marker || :
            die "$why — הוחזר ל-$PREV"
        fi
    fi
    set_status failed "$why · והחזרה ל-$PREV נכשלה גם היא: $ROLLBACK_STEP נכשל$INITRD_NOTE$DB_NOTE$TIMER_NOTE" "$cause" "$why"
    die "$why — והחזרה ל-$PREV נכשלה ($ROLLBACK_STEP)"
}

# ‏#1185: מכאן העץ כבר על התג החדש — והוא מה שהשרת יריץ באתחול הבא. לכן
# כל כשל מכאן והלאה חוזר לתג הקודם, גם כשל שאיש לא כתב לו `|| rollback`:
# בלי ה-trap, ‏`set -e` היה יוצא עם העץ על החדש, השירות/היחידות/ה-initrd
# על הישן, וסטטוס `running` לתמיד ("לא ידוע" שנראה כמו "בתהליך").
# ‏#2419: עם `set -E` ה-trap עובר גם לתת-מעטפות (`$(…)`, ‏`<(…)`) — שם הוא אינו
# עושה דבר: חזרה מתוך תת-מעטפת הייתה רצה פעמיים, והראשונה כשהפלט שלה נבלע
# במשתנה. הכשל של תת-המעטפת מגיע למעטפת הראשית כקוד יציאה, כמו לפני `-E`.
trap 'ERR_RC=$?; [[ $BASHPID == "$$" ]] && rollback "server-upgrade.sh נכשל בשורה $LINENO (קוד $ERR_RC) — הפירוט ב-$LOG"' ERR
current=$(git rev-parse HEAD 2>&1) || rollback "git rev-parse HEAD נכשל אחרי checkout: $current"
target=$(git rev-list -n 1 "$TAG" 2>&1) || rollback "git rev-list נכשל עבור $TAG אחרי checkout: $target"
# שתי תשובות ריקות אינן "אותו קומיט" -- ראיה חיובית בלבד (עיקרון 5).
[[ -n "$current" && "$current" == "$target" ]] \
    || rollback "העץ ב-$REPO_DIR אינו על $TAG (HEAD הוא ${current:-ריק}, התג הוא ${target:-ריק})"

# 3. יחידות + 4. initrd
install_units || rollback "התקנת יחידות systemd ל-$UNIT_DIR נכשלה"
# ‏#1816: ניסיון חוזר של dnsmasq כשכרטיס ההפצה עולה אחרי network.target — גם לשרת
# שהותקן לפניו (setup-boot-server.sh מתקין אותו רק בהתקנה). לפני ה-daemon-reload שלמטה.
# כשל אינו מחזיר את הקוד (dnsmasq עובד גם בלעדיו כשהכרטיס כבר קיים), אבל נאמר בסטטוס.
DNSMASQ_DROPIN="deploy/dnsmasq-imagesrv-restart.conf"
if [[ -f "$DNSMASQ_DROPIN" ]]; then
    if dq_out="$(install -D -m 0644 "$DNSMASQ_DROPIN" "$UNIT_DIR/dnsmasq.service.d/imagesrv-restart.conf" 2>&1)"; then
        echo "ניסיון חוזר ל-dnsmasq: $UNIT_DIR/dnsmasq.service.d/imagesrv-restart.conf"
    else
        dq_why="הניסיון החוזר של dnsmasq (#1816) לא הותקן: $(printf '%s\n' "${dq_out:-אין פלט}" | tail -n 1)"
        echo "server-upgrade: $dq_why"
        UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }$dq_why"
    fi
else
    echo "$DNSMASQ_DROPIN אינו בתג $TAG — גרסה בלי ניסיון חוזר ל-dnsmasq"
fi
# #2634: no OS login on tty2-tty6 outside the recovery entry -- also for a server installed
# before it. A failure does not roll back (the server serves without it), but it is said.
GETTY_DROPIN="deploy/getty-recovery-only.conf"
if [[ -f "$GETTY_DROPIN" ]]; then
    if gt_out="$(install -D -m 0644 "$GETTY_DROPIN" "$UNIT_DIR/getty@.service.d/imagesrv-recovery-only.conf" 2>&1)"; then
        echo "login רק בשחזור: $UNIT_DIR/getty@.service.d/imagesrv-recovery-only.conf"
    else
        gt_why="חסימת ה-login ב-tty2-6 (#2634) לא הותקנה: $(printf '%s\n' "${gt_out:-אין פלט}" | tail -n 1)"
        echo "server-upgrade: $gt_why"
        UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }$gt_why"
    fi
else
    echo "$GETTY_DROPIN אינו בתג $TAG — גרסה בלי חסימת login ב-tty2-6"
fi
# ‏#5373 (#5363): rpcbind (Depends של nfs-common) מאזין על 0.0.0.0:111 — גם בשרת שהותקן לפני
# ההקשחה. אותו קובץ מקור כמו בהתקנה. כשל אינו מחזיר את הקוד (השרת עובד גם בלי ההקשחה),
# אבל נאמר בסטטוס. ה-restart של הסוקט בא אחרי ה-daemon-reload שלמטה.
RPCBIND_DROPIN="deploy/rpcbind-socket-loopback.conf"
RPCBIND_INSTALLED=0
if [[ -f "$RPCBIND_DROPIN" ]]; then
    if rb_out="$(install -D -m 0644 "$RPCBIND_DROPIN" "$UNIT_DIR/rpcbind.socket.d/imagesrv-loopback.conf" 2>&1)"; then
        RPCBIND_INSTALLED=1
        echo "rpcbind ב-loopback בלבד: $UNIT_DIR/rpcbind.socket.d/imagesrv-loopback.conf"
    else
        rb_why="הגבלת rpcbind ל-loopback (#5373) לא הותקנה: $(printf '%s\n' "${rb_out:-אין פלט}" | tail -n 1)"
        echo "server-upgrade: $rb_why"
        UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }$rb_why"
    fi
else
    echo "$RPCBIND_DROPIN אינו בתג $TAG — גרסה בלי הגבלת rpcbind ל-loopback"
fi
systemctl daemon-reload || rollback "systemctl daemon-reload נכשל"
# ‏#5373: הסוקט הפעיל לא קורא את ה-drop-in עד restart. try-restart: רק אם הוא פעיל — שרת בלי
# rpcbind (או שכבוי) לא מופעל כאן. כשל = אזהרה גלויה, לא חזרה.
if (( RPCBIND_INSTALLED )); then
    systemctl try-restart rpcbind.socket \
        || UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }הגבלת rpcbind ל-loopback (#5373) הותקנה, אבל systemctl try-restart rpcbind.socket נכשל — rpcbind עדיין על כל הכרטיסים עד אתחול הסוקט"
fi
enable_timers || rollback "הפעלת $FAILED_TIMER נכשלה (systemctl enable --now)"
# ‏#1893: יחידת השחזור (בתוך deploy/*.service שלמעלה) מופעלת כאן — לא לפני ה-fetch: עד שהעץ
# החתום נמשך ואומת לא נוגעים ב-systemd (#1193). היא שומרת על העדכון **הבא**; לעדכון הזה
# היא כבר פעילה מההתקנה (setup-boot-server.sh) או מהעדכון הקודם. כשל = אזהרה גלויה, לא חזרה.
systemctl enable imagesrv-upgrade-recover.service \
    || UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }יחידת השחזור של עדכון שנקטע (imagesrv-upgrade-recover) לא הופעלה — הפסקת חשמל בעדכון הבא לא תוחזר באתחול"
# ‏#1741 (‏S7): מסך האתחול/הכיבוי של השרת (בתוך deploy/*.service שלמעלה) — גם לשרת
# שהותקן לפניו. כשל = אזהרה גלויה, לא חזרה: בלעדיו האתחול מוצג בטקסט, כמו קודם.
systemctl enable imagesrv-shutdown-screen@reboot.service imagesrv-shutdown-screen@poweroff.service \
    || UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }מסך האתחול והכיבוי של השרת (imagesrv-shutdown-screen) לא הופעל — אתחול השרת יוצג בטקסט"

# 3א. ‏#1411: עדכוני האבטחה של Debian — רק מהמאגר שהגרסה החתומה נושאת
# (deploy/security-upgrade.sh; הגיבוב שלו בעץ התג, שאומת למעלה). לפני בניית
# ה-initrd, כדי שקרנל חדש מהמאגר ייכנס כבר לקבצי האתחול של המחשבים. כשל = חזרה
# לתג הקודם, כמו כל כשל התקנה. חבילות שכבר הותקנו אינן מוחזרות (apt אינו מוריד
# גרסה בבטחה) — הסיבה בסטטוס אומרת מה קרה. גרסה בלי הסקריפט = גרסה בלי היכולת.
SEC_UP="deploy/security-upgrade.sh"
if [[ -f "$SEC_UP" ]]; then
    stage packages
    sec_out="$(bash "$SEC_UP" "$TAG" "$REPO_DIR" 2>&1)" \
        || { echo "$sec_out"; rollback "$(printf '%s\n' "$sec_out" | tail -n 1)"; }
    echo "$sec_out"
    # כל האזהרות, לא רק האחרונה: שעון לא מסונכרן (#1773) וקרנל חדש יכולים לבוא יחד.
    sec_warn="$(sed -n 's/^אזהרה: //p' <<<"$sec_out" | awk 'NR > 1 { printf " · " } { printf "%s", $0 }')"
    if [[ -n "$sec_warn" ]]; then
        UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }$sec_warn"
        set_status running
    fi
else
    echo "$SEC_UP אינו בתג $TAG — גרסה בלי עדכוני מערכת"
fi

# 3ב. ‏#1334 — עדכון ב-VM. גרסה בלי הסקריפט = גרסה בלי היכולת (חזרה לתג ישן),
# לא כשל. ה-`if` מנטרל את ה-trap של ERR: הכשל כאן נרשם, לא מחזיר אחורה.
VMU_HOST="deploy/vmupdate-host.sh"
if [[ -f "$VMU_HOST" ]]; then
    if vmu_out="$(bash "$VMU_HOST" 2>&1)"; then
        echo "$vmu_out"
    else
        vmu_rc=$?
        echo "$vmu_out"
        vmu_why="עדכון ב-VM לא זמין: $(printf '%s\n' "$vmu_out" | tail -n 1) (deploy/vmupdate-host.sh, קוד $vmu_rc)"
        echo "server-upgrade: $vmu_why"
        UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }$vmu_why"
        set_status running
    fi
else
    echo "$VMU_HOST אינו בתג $TAG — גרסה בלי עדכון ב-VM"
fi

# 3ג. ‏#1737: תקרה ליומן המערכת — גם לשרת שהותקן לפניה. גרסה בלי הקובץ = בלי
# היכולת. כשל אינו מחזיר את הקוד אחורה (השרת עובד גם בלעדיה), אבל נאמר בסטטוס.
JOURNALD_CONF="deploy/journald-imagesrv.conf"
if [[ -f "$JOURNALD_CONF" ]]; then
    if jd_out="$(install -D -m 0644 "$JOURNALD_CONF" "$JOURNALD_DIR/90-imagesrv.conf" 2>&1 \
            && systemctl restart systemd-journald 2>&1)"; then
        echo "תקרת היומן: $JOURNALD_DIR/90-imagesrv.conf"
    else
        jd_why="תקרת היומן (journald) לא הוחלה: $(printf '%s\n' "${jd_out:-אין פלט}" | tail -n 1)"
        echo "server-upgrade: $jd_why"
        UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }$jd_why"
        set_status running
    fi
else
    echo "$JOURNALD_CONF אינו בתג $TAG — גרסה בלי תקרת יומן"
fi

# 3ד. ‏#3124 (B-NET-18): תקרת ה-SO_SNDBUF של `chunkcast send` — גם לשרת שהותקן לפניה. הוכחה היא ערך
# שנקרא חזרה (`sysctl -n`) ולא קוד היציאה של `sysctl -p`. כשל אינו מחזיר את הקוד (השולח עובד גם עם
# חוצץ קטן, פי 10 מהמתוכנן), אבל נאמר בסטטוס. גרסה בלי הקובץ = בלי היכולת.
SYSCTL_NET="deploy/91-imagesrv-net-buffers.conf"
SYSCTL_DIR="${IMAGESRV_SYSCTL_DIR:-/etc/sysctl.d}"
if [[ -f "$SYSCTL_NET" ]]; then
    wmem_want="$(sed -n 's/^net\.core\.wmem_max[[:space:]]*=[[:space:]]*//p' "$SYSCTL_NET")"
    wmem_got=""
    if sc_out="$(install -D -m 0644 "$SYSCTL_NET" "$SYSCTL_DIR/91-imagesrv-net-buffers.conf" 2>&1 \
            && sysctl -q -p "$SYSCTL_DIR/91-imagesrv-net-buffers.conf" 2>&1)" \
            && wmem_got="$(sysctl -n net.core.wmem_max 2>/dev/null)" \
            && [[ "$wmem_want" =~ ^[0-9]+$ && "$wmem_got" =~ ^[0-9]+$ ]] && (( wmem_got >= wmem_want )); then
        echo "תקרת ה-socket של השולח: net.core.wmem_max=$wmem_got"
    else
        sc_why="תקרת ה-socket של השולח (net.core.wmem_max, #3124) לא הוחלה: ${sc_out:+$(printf '%s\n' "$sc_out" | tail -n 1) · }נקרא חזרה ${wmem_got:-ריק}, נדרש ${wmem_want:-?}"
        echo "server-upgrade: $sc_why"
        UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }$sc_why"
        set_status running
    fi
else
    echo "$SYSCTL_NET אינו בתג $TAG — גרסה בלי תקרת socket לשולח"
fi

# 3ה. ‏#3935 — עדכון apt של GRUB או של shim מגיע לכל ה-ESP של השרת, גם בשרת שהותקן לפני ה-hook (המתקין כותב אותו רק
# לשרת חדש). ‏`deploy/esp-sync-install.sh` של התג החדש מוצא את ה-ESP (/boot/efi, ובשרת RAID גם של כל כונן חבר) וכותב את
# הרשימה, הסקריפט וה-hook של apt, אותם קבצים של המתקין. אינו מריץ grub-install: ה-hook עושה זאת בעדכון הבא של החבילות.
# כשל אינו מחזיר את הקוד אחורה (השרת עולה גם בלעדיו), אבל נאמר בסטטוס. גרסה בלי הסקריפט = בלי היכולת.
ESP_SYNC_INSTALL="deploy/esp-sync-install.sh"
if [[ -f "$ESP_SYNC_INSTALL" ]]; then
    if es_out="$(sh "$ESP_SYNC_INSTALL" "$REPO_DIR" 2>&1)"; then
        echo "$es_out"
    else
        es_rc=$?
        echo "$es_out"
        es_why="עדכוני GRUB ו-shim מ-apt עלולים לא להגיע לכל ה-ESP (#3935): $(printf '%s
' "$es_out" | tail -n 1) (deploy/esp-sync-install.sh, קוד $es_rc)"
        echo "server-upgrade: $es_why"
        UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }$es_why"
        set_status running
    fi
else
    echo "$ESP_SYNC_INSTALL אינו בתג $TAG — גרסה בלי סנכרון ESP לעדכוני GRUB"
fi

# ‏#1230: "העדכון עבר והמכונות על initrd ישן" אסור — סוכן ישן מול שרת חדש.
# הבנייה היא tools/boot-payload-build.sh, אותו קוד של firstboot: הקרנל וה-
# epoch נגזרים עכשיו (לא מהקובץ), ו-vmlinuz של הקרנל הזה מועתק. שלושה מצבים:
#   * ‏$FLAGS_FILE קיים — הבניות שנרשמו בהתקנה (תפקיד + --output בלבד).
#   * חסר, בשרת שהותקן מה-ISO (יש $ISO_MANIFEST) — firstboot של לפני #1230
#     בנה בדיוק את ברירת המחדל של ה-ISO ולא רשם אותה. בונים אותה ורושמים.
#   * חסר, בשרת שהותקן ב-setup-boot-server.sh (‏#1546, שרת חיפה) — ברירת המחדל
#     **המתועדת** (docs/guides/server-install.md, ‏deploy/verify-boot-payload.sh):
#     ‏initrd.img + initrd.img.gui ב-$HTTP_ROOT — אותן שורות. זה לא ניחוש
#     דגלים: אלה הקבצים שהשרת מגיש. בנייה שנכשלת חוזרת לתג הקודם, בשם.
if [[ -e "$FLAGS_FILE" ]]; then
    payload_args=(--flags-file "$FLAGS_FILE")
else
    if [[ -e "$ISO_MANIFEST" ]]; then
        echo "$FLAGS_FILE חסר בשרת מה-ISO — בונה את ברירת המחדל של ה-ISO ורושם אותה"
    else
        echo "$FLAGS_FILE חסר ואין $ISO_MANIFEST — בונה את ברירת המחדל המתועדת (initrd.img + initrd.img.gui ב-$HTTP_ROOT) ורושם אותה"
    fi
    payload_args=(--iso-default --write-flags "$FLAGS_FILE")
    install -d "$(dirname "$FLAGS_FILE")"
    cat > "$FLAGS_FILE.new" <<EOF
# ImageSrv initrd builds (#1230): one build_initramfs.sh run per line.
--skip-apt --output $HTTP_ROOT/initrd.img
--skip-apt --with-gui --output $HTTP_ROOT/initrd.img.gui
EOF
    mv -f "$FLAGS_FILE.new" "$FLAGS_FILE"
fi
# ‏#1463: שלב משלו — הבנייה היא ~90% מהעדכון (498 ש' בשרת המעבדה, 16/10), ומסך העדכון
# נותן לו תקרה משלו. בלי זה `install` היה 8:43 מול תקרה של 10 דקות בלי מעבר שלב.
stage payload
save_payload || rollback "שמירת עותק של המטען הקודם ב-$PAYLOAD_SAVE נכשלה — לא בונים בלי דרך חזרה"
sync_upgrade_fs   # #2795: the saved copy is on disk before the marker says to restore it
write_recovery_marker   # #1893: from here a cut power restores this run's saved payload
# A verified prebuilt payload (the signed release's, or the current one when its
# inputs did not change) skips the ~8 min build. Every refusal is named here and
# rebuilds; a decision that could not be made rolls back (principle 5). A kernel
# that cannot be found here is not a decision: it rebuilds, named, and the build
# itself (same detection) fails by name as it always did.
KVER=$(find "${IMAGESRV_MODULES_DIR:-/lib/modules}" -mindepth 1 -maxdepth 1 -printf '%f\n' \
    | awk '$0 !~ /cloud/' | sort -V | tail -n1) || KVER=""
if [[ -z "$KVER" ]]; then
    payload_decision="rebuild"$'\t'"no installed non-cloud kernel found to match a prebuilt payload against"
    payload_rc=10
elif [[ -f deploy/boot-payload-release.sh ]]; then
    payload_decision=$(bash deploy/boot-payload-release.sh "$TAG" "$REPO_DIR" "$FLAGS_FILE" "$HTTP_ROOT" "$KVER" 2>&1) \
        && payload_rc=0 || payload_rc=$?
else
    payload_decision="rebuild"$'\t'"deploy/boot-payload-release.sh is not in $TAG (a version without a prebuilt payload)"
    payload_rc=10
fi
if [[ "$payload_rc" == 0 ]]; then
    echo "$payload_decision"
elif [[ "$payload_rc" == 10 ]]; then
    echo "server-upgrade: ${payload_decision#*$'\t'}; rebuilding boot payload"
    bash tools/boot-payload-build.sh --http-root "$HTTP_ROOT" --manifest "$ISO_MANIFEST" "${payload_args[@]}" \
        --write-flags "$FLAGS_FILE" || rollback "בניית ה-initrd נכשלה (הפירוט ב-$LOG)"
else
    rollback "החלטת מטען האתחול נכשלה: $payload_decision"
fi

# 4ב. ‏#404: ה-iPXE של האתחול החד-פעמי מ-ISO. השרת אינו בונה אותו: הוא נבנה פעם אחת בשרשרת השחרור.
# (1) מה-Release של התג: אם ה-manifest החתום (deploy/boot-payload.json) מצהיר על iPXE, ארבעת הקבצים מורדים,
# מאומתים מול הסכומים שב-manifest ומותקנים (deploy/ipxe-release.sh) -- גם על iPXE ישן יותר. כשל כאן (הורדה, אימות,
# התקנה) אינו נבלע ואינו מחליף קבצים: הוא נכתב לסטטוס כאזהרה ("אומת -- אבל ..."), והקבצים הקודמים נשארים. הוא גם אינו
# חוזר גרסה: ה-iPXE הוא תוספת, והתכונה עצמה מסרבת בגלוי כשהוא חסר או אינו מתאים.
ipxe_rel_rc=0
if [[ -f deploy/ipxe-release.sh ]]; then
    ipxe_rel_said=$(bash deploy/ipxe-release.sh "$TAG" "$REPO_DIR" "$HTTP_ROOT" 2>&1) || ipxe_rel_rc=$?
    case "$ipxe_rel_rc" in
        0|3) echo "server-upgrade: $(printf '%s' "$ipxe_rel_said" | tail -n1)" ;;
        *)   ipxe_why="iPXE לאתחול מ-ISO לא עודכן מה-Release: $(printf '%s' "$ipxe_rel_said" | tail -n1)"
             echo "server-upgrade: $ipxe_why"
             UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }$ipxe_why" ;;
    esac
fi
# (2) מהמטען ש-ה-ISO השאיר (tools/ipxe-install.sh). רק כשחסר ב-$HTTP_ROOT: שרת שכבר יש לו iPXE שומר עליו, ושרת
# שהותקן לפני שה-ISO נשא אותו נשאר בלעדיו, בשם. כשל כאן אינו חוזר גרסה: התכונה עצמה מסרבת בגלוי בלעדיו.
if [[ ! -s "$HTTP_ROOT/ipxe.efi" || ! -s "$HTTP_ROOT/ipxe.lkrn" ]]; then
    ipxe_rc=0
    ipxe_said=$(bash tools/ipxe-install.sh "${IMAGESRV_ISO_PAYLOAD_DIR:-/var/lib/imagesrv/iso-boot-payload}" "$HTTP_ROOT" 2>&1) || ipxe_rc=$?
    case "$ipxe_rc" in
        0) echo "server-upgrade: iPXE לאתחול מ-ISO הותקן: $(printf '%s' "$ipxe_said" | tr '\n' ' ')" ;;
        3) echo "server-upgrade: אין iPXE מוכן לאתחול מ-ISO (לא ב-ISO שהשרת הותקן ממנו): $(printf '%s' "$ipxe_said" | tail -n1)" ;;
        *) echo "server-upgrade: אזהרה: iPXE לאתחול מ-ISO לא הותקן: $(printf '%s' "$ipxe_said" | tail -n1)" ;;
    esac
fi
# 4ב2. ‏#2232: memtest86+ של בדיקת הזיכרון, מה-Release של התג, כמו ה-iPXE: ה-manifest החתום מצהיר על שלושת הקבצים
# (memtest.efi, memtest.bin, memtest.sha256), הם מורדים, מאומתים ומותקנים רק כשהכול תואם (deploy/memtest-release.sh).
# בלי זה שרת שהותקן או שודרג מ-Release לא קיבל אותם (בנייה מקומית לוקחת אותם מחבילת דביאן, אם היא מותקנת).
# כשל אינו נבלע ואינו חוזר גרסה: אזהרה בסטטוס, והקבצים הקודמים נשארים; בלעדיהם הכפתור עצמו מסרב בגלוי.
memtest_rel_rc=0
if [[ -f deploy/memtest-release.sh ]]; then
    memtest_rel_said=$(bash deploy/memtest-release.sh "$TAG" "$REPO_DIR" "$HTTP_ROOT" 2>&1) || memtest_rel_rc=$?
    case "$memtest_rel_rc" in
        0|3) echo "server-upgrade: $(printf '%s' "$memtest_rel_said" | tail -n1)" ;;
        *)   memtest_why="memtest86+ לבדיקת זיכרון לא עודכן מה-Release: $(printf '%s' "$memtest_rel_said" | tail -n1)"
             echo "server-upgrade: $memtest_why"
             UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }$memtest_why" ;;
    esac
fi

# 4א. ‏#3739: תמונת מסך האתחול של השרת (imagesrv-boot-splash, מותקנת ב-install_units). הגואי מצייר
# אותה (--splash-raw), וה-binary נבנה בעץ רק בשלב הקודם; שרת שלא הותקן מה-ISO (שרת המעבדה:
# setup-boot-server.sh רץ לפני הבנייה הראשונה) לא קיבל אותה מעולם, והיחידה נכשלה בכל אתחול
# ב-"no prebuilt screen". עכשיו היא מצוירת כאן, ואומתה לפי הגודל. כשל = אזהרה, לא חזרה: בלעדיה
# האתחול מוצג בטקסט. בלי binary ובלי תמונה = אזהרה בשם; תמונה קיימת (המתקין החי) נשארת.
SPLASH_DIR="${IMAGESRV_SPLASH_DIR:-/usr/share/imagesrv}"
SPLASH_RAW="$SPLASH_DIR/splash-640x240.raw"
SPLASH_GUI="native-gui/imagesrv-station-gui"
splash_why=""
if [[ -x "$SPLASH_GUI" ]]; then
    sp_rc=0; sp_new="$SPLASH_DIR/.splash-new.$$"   # not a splash-*x*.raw name: a half-drawn file is never picked, and an old picture survives a failure
    sp_out="$(install -d "$SPLASH_DIR" && "$SPLASH_GUI" --splash-raw "$sp_new" --size 640x240 2>&1)" || sp_rc=$?
    sp_size=0; [[ ! -f "$sp_new" ]] || sp_size="$(stat -c %s "$sp_new")" || sp_size=0
    if [[ "$sp_rc" == 0 && "$sp_size" == $((640 * 240 * 4)) ]] && mv -f "$sp_new" "$SPLASH_RAW"; then
        echo "server-upgrade: מסך האתחול של השרת צויר ($SPLASH_RAW)"
    else
        rm -f "$sp_new"
        splash_why="תמונת מסך האתחול לא צוירה (קוד $sp_rc, גודל $sp_size): $(printf '%s\n' "${sp_out:-אין פלט}" | tail -n 1)"
    fi
elif ! compgen -G "$SPLASH_DIR/splash-*x*.raw" >/dev/null; then
    splash_why="אין $SPLASH_GUI ואין תמונת מסך אתחול ב-$SPLASH_DIR — imagesrv-boot-splash ייכשל באתחול"
fi
if [[ -n "$splash_why" ]]; then
    echo "server-upgrade: $splash_why"
    UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }$splash_why"
fi

# 4b. #2533: chunkcast על השרת עצמו -- השולח של מנוע החתיכות, המנוע היחיד מאז #3173. גם כשהמטען
# נלקח מוכן ולא נבנה: ה-initrd נושא את המקלט, והשרת צריך את השולח. נדב 21/11: כישלון כאן **מחזיר את
# העדכון לאחור** -- שרת בלי שולח אינו יכול לשדר אף גל, והגרסה הקודמת עוד יכולה. הראיה היא קוד היציאה
# 0 של הסקריפט, שהריץ את הבינארי החדש (`--version`, כמו ChunkEngine.binary_problem); השורה האחרונה
# שלו היא הסיבה, והפלט כולו ביומן העדכון.
save_chunkcast || echo "server-upgrade: the chunkcast of before this upgrade was not saved; a rollback will leave the new one"
tools_rc=0
tools_said=$(bash tools/server-tools-build.sh --source "$REPO_DIR" 2>&1) || tools_rc=$?
printf '%s\n' "$tools_said"
[[ "$tools_rc" == 0 ]] \
    || rollback "מנוע השידור (chunkcast) לא נבנה בשרת או לא רץ (קוד $tools_rc): ${tools_said##*$'\n'} -- בלעדיו השרת לא יכול לשכפל (הפירוט ב-$LOG)"

# 5. restart + ראיה חיובית
stage restart
systemctl restart imagesrv-server || rollback "systemctl restart imagesrv-server נכשל"
systemctl is-active --quiet imagesrv-server || rollback "imagesrv-server אינו active אחרי restart"
bash deploy/console-live.sh "$CONSOLE_URL" "$TAG" "$LIVE_WAIT" "$CERT" \
    || rollback "השרת לא ענה ב-/health/live עם הגרסה $TAG תוך $LIVE_WAIT ש'" timeout

# כתובת הסוכן ל-verify-boot-payload: ‏IMAGESRV_URL מהיחידה (cli — המעבדה),
# אחרת מה שהקונסולה רשמה (deploy:url), אחרת loopback (רשת הפצה שטרם
# הוגדרה, #1088). ‏sed ולא grep -o: "לא נמצא" הוא תשובה, לא כישלון (pipefail).
AGENT_URL="$(systemctl show -p Environment --value imagesrv-server \
    | sed -n 's/.*IMAGESRV_URL=\([^ "]*\).*/\1/p' | head -n1)"
if [[ -z "$AGENT_URL" ]]; then
    AGENT_URL="$(python3 - "$DB" <<'PYEOF'
import sqlite3, sys
conn = sqlite3.connect(sys.argv[1])
row = conn.execute("SELECT value FROM settings WHERE key = 'deploy:url'").fetchone()
print(row[0] if row and row[0] else "http://127.0.0.1:7712")
PYEOF
)" || AGENT_URL="http://127.0.0.1:7712"
fi
# ‏#3871: הכתובת השמורה (ביחידה או ב-deploy:url) נושאת את פורט הסוכן של יום ההתקנה. השרת החדש מאזין בפורט של
# היום ומוסר לתחנות את הכתובת איתו (server.main, `_on_agent_port`); הבדיקה כאן פונה לאותה כתובת, ואומרת זאת.
# חישוב שנכשל אינו "אותה כתובת": הוא מחזיר לתג הקודם (עיקרון 5).
SERVED_URL="$(python3 - "$REPO_DIR" "$AGENT_URL" <<'PYEOF'
import sys
sys.path.insert(0, sys.argv[1])
from server.core import ports
from server.net import deploy_net
print(deploy_net.with_agent_port(sys.argv[2], ports.AGENT))
PYEOF
)" && [[ -n "$SERVED_URL" ]] || rollback "לא ניתן לחשב את כתובת הסוכן שהשרת מוסר לתחנות מתוך $AGENT_URL"
if [[ "$SERVED_URL" != "$AGENT_URL" ]]; then
    echo "server-upgrade: הכתובת השמורה $AGENT_URL נושאת פורט קודם; השרת מוסר לתחנות $SERVED_URL (#3871)"
    AGENT_URL="$SERVED_URL"
fi
# ‏#3486: /boot מוגש רק ממאזין ה-boot (ports.BOOT, ‏7711; `--boot-port` ביחידה משנה), לא
# מפורט הסוכן — וזו הכתובת ש-GRUB מקבל ב-grub.cfg, ולכן זו שמאמתים.
BOOT_PORT="$(systemctl show -p Environment --value imagesrv-server \
    | sed -n 's/.*--boot-port \([0-9][0-9]*\).*/\1/p' | head -n1)"
BOOT_URL="$(python3 - "$REPO_DIR" "$AGENT_URL" "$BOOT_PORT" <<'PYEOF'
import sys
from urllib.parse import urlsplit
sys.path.insert(0, sys.argv[1])
from server.core import ports
host = urlsplit(sys.argv[2]).hostname
host = f"[{host}]" if ":" in host else host
print(f"http://{host}:{int(sys.argv[3] or ports.BOOT)}")
PYEOF
)" && [[ -n "$BOOT_URL" ]] || rollback "לא ניתן לחשב את כתובת ה-/boot מתוך $AGENT_URL (#3486)"
bash deploy/verify-boot-payload.sh --app-dir "$REPO_DIR" --http-root "$HTTP_ROOT" --server-url "$BOOT_URL" \
    || rollback "verify-boot-payload.sh נכשל מול $BOOT_URL"

# 5א. ‏#3224: חומת האש של גרסה קודמת. השדרוג שומר את nftables.conf הישן, והקבוצה
# known_macs (#1079/#2485) לא הייתה בו — פורטי השידור נשארו פתוחים לכל מחשב. השרת
# החדש כותב את הקובץ מחדש בעלייה (server/app.py, `_rewrite_stale_firewall`: `nft -c`
# לפני הטעינה, והחזרה לקודם בכישלון, #1121), וכאן **ראיה חיובית** שזה קרה: ההצהרה
# בקובץ שיעלה באתחול, והקבוצה בחומת האש החיה. ‏/health/live עונה רק אחרי העלייה, כלומר
# אחרי הכתיבה. אין כאן הדלקה של nftables (#1074/#2440): חומת אש שהמפעיל כיבה או
# שלא הותקנה (`--no-firewall`) נשארת כמו שהיא — נאמר בלוג, לא נבדק, ולא כשל.
# כל תשובה אחרת מ-grep/nft היא כשל בשם, לא "בסדר": `1` = אין הצהרה (חומת אש ישנה),
# `2` = לא הצלחנו לקרוא — ושתי הדרכים מחזירות לתג הקודם.
NFT_CONF="${IMAGESRV_NFT_CONF:-/etc/nftables.conf}"
if [[ ! -e "$NFT_CONF" ]]; then
    echo "server-upgrade: אין $NFT_CONF — אין חומת אש של ImageSrv (--no-firewall), אין מה לאמת"
else
    fw_mine=0; grep -q ImageSrv "$NFT_CONF" || fw_mine=$?
    case $fw_mine in
        0)
            fw_decl=0; grep -q 'set known_macs' "$NFT_CONF" || fw_decl=$?
            [[ $fw_decl == 0 ]] \
                || rollback "חומת האש לא נכתבה מחדש: $NFT_CONF נשאר של גרסה קודמת, בלי known_macs (קוד grep $fw_decl) — הסיבה ביומן השרת (firewall_rewrite_failed)" firewall
            # ‏#3871: סימן הפורטים. קובץ בלעדיו פותח את הפורטים הקודמים: הקונסולה (443), הסוכן ו-Trident סגורים,
            # ומה שאיש אינו מאזין בו עוד נשאר פתוח. ‏`1` = אין סימן, `2` = לא נקרא; שניהם מחזירים לתג הקודם.
            fw_mark=0; grep -q '^# פורטים 77xx (#3871)' "$NFT_CONF" || fw_mark=$?
            [[ $fw_mark == 0 ]] \
                || rollback "חומת האש לא נכתבה מחדש: $NFT_CONF נשאר על הפורטים שלפני 77xx (קוד grep $fw_mark) — הסיבה ביומן השרת (firewall_rewrite_failed)" firewall
            # ‏#3486: סימן המאזין הנפרד של /boot. קובץ בלעדיו סוגר את פורט האתחול, ו-GRUB לא מגיע לתפריט.
            grep -Fxq '# Agent API requires TLS (#3580)' "$NFT_CONF" || rollback "חסרה שורת אימות TLS של הסוכן" firewall
            fw_boot=0; grep -q '^# /boot במאזין משלו (#3486)' "$NFT_CONF" || fw_boot=$?
            [[ $fw_boot == 0 ]] \
                || rollback "חומת האש לא נכתבה מחדש: $NFT_CONF נשאר בלי פורט ה-/boot (קוד grep $fw_boot) — הסיבה ביומן השרת (firewall_rewrite_failed)" firewall
            nft list set inet imagesrv known_macs >/dev/null 2>&1 \
                || rollback "הקבוצה known_macs אינה טעונה בחומת האש החיה (nft list set inet imagesrv known_macs נכשל)" firewall ;;
        1) echo "server-upgrade: $NFT_CONF אינו של ImageSrv — לא נוגעים (#2440)" ;;
        *) rollback "לא ניתן לקרוא את $NFT_CONF (grep קוד $fw_mine) — אי אפשר לאמת שחומת האש עודכנה" firewall ;;
    esac
fi

# 5ב. ‏#1361: מסך השרת (imagesrv-dcui על tty1) הוא תהליך python נפרד, והוא
# מריץ את הקוד שנטען באתחול — בלי restart המפעיל רואה את המסך הישן עד
# האתחול הבא. אחרי האימות בלבד: כשל כאן אינו כשל שדרוג (השרת החדש רץ
# ואומת), ולכן אינו מחזיר אחורה — אבל גם אינו נבלע: הוא נכתב לאזהרה.
# שלושה מצבים, כל אחד בשם: אין יחידה (שרת שלא הותקן מה-ISO) · עצורה
# בכוונה (inactive) · כל השאר → restart + ראיה חיובית (is-active).
# "לא הצלחנו לבדוק" אינו "אין מסך" (עיקרון 5).
DCUI_UNIT=imagesrv-dcui.service
dcui_warn() {
    echo "server-upgrade: $1"
    UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }$1"
}
dcui_show="$(systemctl show -p LoadState -p ActiveState "$DCUI_UNIT" 2>&1)" \
    || dcui_show="systemctl show נכשל: $dcui_show"
dcui_load="$(sed -n 's/^LoadState=//p' <<<"$dcui_show")"
dcui_active="$(sed -n 's/^ActiveState=//p' <<<"$dcui_show")"
if [[ "$dcui_load" == not-found ]]; then
    echo "$DCUI_UNIT אינו מותקן בשרת הזה — אין מסך שרת להפעיל מחדש"
elif [[ "$dcui_load" != loaded || -z "$dcui_active" ]]; then
    dcui_warn "מסך השרת לא הופעל מחדש — לא נבדק אם הוא קיים: ${dcui_show:-systemctl show לא החזיר דבר}"
elif [[ "$dcui_active" == inactive ]]; then
    echo "$DCUI_UNIT עצור (inactive) — לא מופעל מחדש"
elif systemctl restart "$DCUI_UNIT" && systemctl is-active --quiet "$DCUI_UNIT"; then
    echo "מסך השרת ($DCUI_UNIT) הופעל מחדש על $TAG"
else
    dcui_warn "מסך השרת לא הופעל מחדש: $DCUI_UNIT אינו active אחרי restart — הוא מציג את הגרסה הקודמת עד אתחול"
fi

# 5ג. ‏#2452: נעילת ה-GRUB של השרת עצמו (#2450) גם בשרת שמשתדרג, לא רק בהתקנה
# חדשה — deploy/grub-lock-host.sh של התג: סיסמה רק כשאין (לא דורס), ‏01_imagesrv_lock,
# ‏update-grub וקריאה חוזרת של grub.cfg. אחרי האימות בלבד, וכשל אינו כשל שדרוג (השרת
# החדש רץ ואומת) — אבל גם אינו נבלע: הוא נאמר כאן בשמו, באזהרה ובאירוע יומן.
# הצלחה = קוד 0 **וגם** שורת `grub-locked:` אחרונה (עיקרון 5). הקריאה היא רשימת
# `||`: לא set -e ולא ה-ERR trap (חזרה לתג הקודם) חלים בתוכה.
lock_server_grub() {
    local host=deploy/grub-lock-host.sh out last why lock_rc=0 lock_at=$SECONDS
    if [[ ! -f "$host" ]]; then
        echo "$host אינו בתג $TAG — גרסה בלי נעילת ה-GRUB של השרת"
        return 0
    fi
    if out="$(sh "$host" "$REPO_DIR" 2>&1)"; then
        last="$(printf '%s\n' "$out" | tail -n 1)"
        echo "$out"
        echo "server-upgrade: grub lock: exit 0 after $((SECONDS - lock_at)) s"   # #3118 (C-SYS-20)
        [[ "$last" != "grub-locked: "* ]] || return 0
        last="אין שורת grub-locked בפלט (קוד 0)"
    else
        lock_rc=$?
        echo "$out"
        echo "server-upgrade: grub lock: exit $lock_rc after $((SECONDS - lock_at)) s"   # #3118 (C-SYS-20)
        last="$(printf '%s\n' "${out:-אין פלט}" | tail -n 1)"
    fi
    why="ה-GRUB של השרת לא ננעל (#2452): $last"
    echo "server-upgrade: $why"
    UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }$why"
    python3 - "$REPO_DIR" "$DB" "$TAG: $why" <<'PYEOF' || echo "server-upgrade: רישום grub_server_lock_failed ביומן נכשל"
import sys
repo, db, detail = sys.argv[1:4]
sys.path.insert(0, repo)
from server.db import connect, journal
journal(connect(db), "grub_server_lock_failed", detail, "server-upgrade")
PYEOF
    return 1
}
lock_server_grub || echo "server-upgrade: השדרוג ממשיך — הסיבה באזהרה וביומן"

# 5ד. #3502: אימג'ים בלי אינדקס או רשימת BLAKE3 נגזרים ברקע מיד בעלייה, ואימג' ישן שמחכה לה הוא גל שימתין
# (עד 486 שניות בברזל 15/11). נאמר כאן כמה ובערך כמה זמן. כשל בבדיקה אינו כשל שדרוג (השרת החדש רץ ואומת), אבל
# "לא נבדק" נאמר בשמו, באזהרה -- לא נבלע ולא נקרא "אין מי שמחכה".
INDEXWAIT=server/library/indexwait.py
IMAGES_DIR="${IMAGESRV_IMAGES_DIR:-/srv/imagesrv/images}"
if [[ ! -f "$INDEXWAIT" ]]; then
    echo "$INDEXWAIT אינו בתג $TAG — גרסה בלי הדפסת אימג'ים שמחכים לרשימה"
elif [[ ! -d "$IMAGES_DIR" ]]; then
    echo "תיקיית הספרייה $IMAGES_DIR אינה קיימת — אין אימג'ים שמחכים לרשימה"
elif ! python3 -m server.library.indexwait "$IMAGES_DIR" 2>&1; then
    why="לא נבדק או חסר כלי: אימג'ים בלי רשימת BLAKE3 (#3502) -- הפירוט בשורות למעלה"
    echo "server-upgrade: $why"
    UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }$why"
fi

# 5ה. ‏#3222: ה-core של GRUB ל-Legacy BIOS (#3208) נבנה רק בהתקנה חדשה. שרת שמשתדרג
# בונה אותו מחדש כשרשימת המודולים או גרסת grub-pc-bin השתנו (deploy/rebuild-bios-core.sh
# של התג; קורא בחזרה גודל ו-sha256 לפני שהוא מחליף), אחרת תיקון sleep.mod (#1734/#2977)
# לא מגיע אליו. אין core קיים = אין מה לבנות. כשל משאיר את הישן, ואינו כשל שדרוג — אבל
# נאמר בשמו, באזהרה ובאירוע יומן, כמו נעילת ה-GRUB.
rebuild_bios_core() {
    local script=deploy/rebuild-bios-core.sh out why
    if [[ ! -f "$script" ]]; then
        echo "$script אינו בתג $TAG — גרסה בלי בנייה מחדש של ה-core ל-BIOS"
        return 0
    fi
    if [[ ! -e "$TFTP_ROOT/grub/i386-pc/core.0" ]]; then
        echo "אין $TFTP_ROOT/grub/i386-pc/core.0 — השרת הזה לא בנה core ל-BIOS, אין מה לבנות מחדש"
        return 0
    fi
    if out="$(bash "$script" "$TFTP_ROOT" deploy/setup-boot-server.sh 2>&1)"; then
        echo "$out"
        return 0
    fi
    echo "$out"
    why="ה-core של ה-BIOS לא נבנה מחדש (#3222): $(printf '%s
' "${out:-אין פלט}" | tail -n 1)"
    echo "server-upgrade: $why"
    UPGRADE_WARNING="${UPGRADE_WARNING:+$UPGRADE_WARNING · }$why"
    python3 - "$REPO_DIR" "$DB" "$TAG: $why" <<'PYEOF' || echo "server-upgrade: רישום bios_core_rebuild_failed ביומן נכשל"
import sys
repo, db, detail = sys.argv[1:4]
sys.path.insert(0, repo)
from server.db import connect, journal
journal(connect(db), "bios_core_rebuild_failed", detail, "server-upgrade")
PYEOF
    return 1
}
rebuild_bios_core || echo "server-upgrade: השדרוג ממשיך — הסיבה באזהרה וביומן"

stage_took took
echo "--- $(date -Is) upgrade to $TAG done and verified ---"
STAGE="done"
# ‏#1893: הסמן יורד **לפני** "done" — חשמל שנופל ביניהם משאיר `running` (נעשה stale
# אחרי STALE_UPDATE_MINUTES), ולא מחזיר באתחול עדכון שכבר אומת.
drop_marker || :
set_status "done"
# אחרי האימות בלבד. כשל כאן אינו כשל שדרוג (השרת החדש רץ ואומת) — נרשם
# בלוג, והריצה הבאה מוחקת את העותק לפני שהיא שומרת חדש (PAYLOAD_SAVED).
trap - ERR
rm -rf "$PAYLOAD_SAVE" || echo "server-upgrade: לא נמחק $PAYLOAD_SAVE — העותק נשאר על הדיסק"
rm -f "$CHUNKCAST_BIN.before-upgrade" || :
