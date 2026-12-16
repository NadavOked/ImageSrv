# capture.sh -- reads a source disk into a new image (flow 13.1). POSIX sh (busybox ash).
#
# The inverse of restore: partclone reads only the used blocks, zstd
# compresses, and each partition is uploaded as it is produced. Nothing is
# staged here -- a build machine has no room for a second copy of its own disk.
#
# The manifest is written last and uploaded last. That ordering is the server's
# signal that the capture is complete: it validates every sha256 against the
# manifest before the image enters the library.
#
# תיאור הדיסק במניפסט — ‏role, ‏fs, ‏uuid, ‏used_bytes, ‏os ו-expandable — יושב
# ב-manifest.sh; שני הקבצים נטענים יחד. כאן נשאר מה שמזרים את הבייטים עצמם.
# שערי הקריאה-בלבד (מהובר #651, BitLocker #671) יושבים ב-hibernation.sh;
# כיווץ מחיצת המקור לפני הזרם (#87), על עותק בזיכרון בלבד (#1466) — ב-shrink.sh.
# לאן התוצאה הולכת — ההעלאה, המניפסט וסיבת הכשל — ב-capturesink.sh (#1217).

# ‏#72, נמדד ולא נאמד (‏4GiB מראש `p3` של tiny11, שרת המעבדה): רמה 9 עולה
# פי 3.1 בזמן ומחזירה 1.1% — ‏~80MB על 7.3GB, ‏4 שניות בשידור שאורך 5:54.
CAPTURE_LEVEL="${CAPTURE_LEVEL:-3}"
# ‏-T0 = כל הליבות (הכרעת נדב 16/10). ‏"-T2 מהיר כמו -T0" נמדד על שרת המעבדה (2 ליבות).
# ‏HP-BUILD (‏i5-8400, ‏6 ליבות, קליטה של ~20GB, top כל 15ש', 16/10): ‏zstd ‏15-32% מהמכונה
# (= תקרת -T2) בזמן ש-33-56% idle; העלאה ~70MB/s, שיא 117. ‏OOM של #21 היה במכונת 512MB.
CAPTURE_THREADS="${CAPTURE_THREADS:-0}"
# ‏#87: הכונן ה**קטן ביותר** שהאימג' הזה חייב להיכנס אליו, בבייטים.
# ריק = לא נבדק — וזה נרשם במניפסט כ-`null` ולא כמספר, כי "לא בדקנו"
# ו"בדקנו, נכנס" הם שני מצבים שונים (עיקרון 5). הערך אינו נגזר מהמשפחה:
# ‏`family` היא תווית בת שתי מחלקות ולא מידה, ושני כוננים באותה משפחה
# נבדלים בעשרות ג'יגה. מי שיודע את המספר הוא מי שמדד כונן יעד אמיתי.
CAPTURE_TARGET_BYTES="${CAPTURE_TARGET_BYTES:-}"

capture_pcl_flags() {
    # $1 = partclone tool, $2 = fs. ONE place for both reads of a direct send
    # (directsend.sh): its receivers hash pass 2 against pass 1, and #1472 gave
    # pass 1 alone -a0 -z -- every direct send failed on partition 1 (#1574).
    # -I: preflight verified NTFS; hibernation is dropped only on RAM views.
    # ‏#1472: ‏-a0 -z 524288 כמו lccopy.sh (נמדד שם); ‏fanout -S מגבב את כל הזרם.
    _cf=""; [ "$2" = ntfs ] && _cf="-I"
    [ "$1" = partclone.dd ] || _cf="$_cf -a0 -z 524288"
    echo "$_cf"
}

capture_disk() {
    # $1 = task id, $2 = disk name, $3 = the serial it was ordered for (#1901; a direct send too, #1955). Emits the manifest path on success.
    _task="$1"; _disk="$2"
    rm -f "$RUN_DIR/capture.reason" "$RUN_DIR/capture.unhib" "$RUN_DIR/src_unhib" "$RUN_DIR/capture.bitlocker" "$RUN_DIR/capture.lvmpv" "$RUN_DIR"/lvm.layout.*
    _node_base="$DEVROOT/$_disk"
    capture_stage ntfs_check   # #980 §4: the source checks (GPT, partitions, NTFS hibernation)

    # ‏target_init לפני הבדיקה הראשונה: על יעד שלא נרשם אין לאן לכתוב סיבה,
    # וארבעת הסירובים שלמטה קורים לפני שבייט אחד זז — עד #106 הם הגיעו
    # לקונסולה כ-failed ריק. ‏GPT בלבד נשארת החלטת אפיון; מה שהשתנה הוא
    # שהסירוב אומר *מה כן נמצא*, כי "mbr" הוא אבחנה ו-"failed" אינו.
    # (‏node_is_block ולא `[ -b ]` ישיר, מאותה סיבה שב-restore.sh.)
    target_init "$_disk" 0
    node_is_block "$_node_base" || { _capture_failed "$_disk" "אין דיסק כזה: /dev/$_disk"; return 1; }
    _why=$(capture_source_reason "$_disk" ${3+"$3"}) || _why="שערי המקור לא רצו (capturegate.sh) — לא נקלט"; [ -z "$_why" ] || { _capture_failed "$_disk" "$_why"; return 1; }   # #1901 serial, #1808 RAID, #1900 4Kn (capturegate.sh)
    _sector_size=$(logical_block_size "$_node_base")
    [ -n "$_sector_size" ] \
        || { _capture_failed "$_disk" "גודל הסקטור הלוגי של /dev/$_disk לא זמין"; return 1; }
    _scheme=$(disk_scheme "$_node_base")
    [ "$_scheme" = "gpt" ] || { _capture_failed "$_disk" "הכונן אינו GPT (נמצא: $_scheme)"; return 1; }
    _boot_code=$(capture_gpt_boot_code "$_node_base") || { _capture_failed "$_disk" "$_disk: לא הצלחנו לקרוא את קוד האתחול של GPT (440 בתים)"; return 1; }
    case "$(writemark_state "$_disk")" in   # #1798: a write that was cut is never a source (direct send too)
        clean) ;; incomplete) _capture_failed "$_disk" "$WRITEMARK_HE: הכתיבה האחרונה לדיסק נקטעה — לא נקלט"; return 1 ;;
        *) _capture_failed "$_disk" "לא הצלחנו לבדוק אם הכתיבה האחרונה לדיסק הושלמה — לא נקלט"; return 1 ;;
    esac

    _sectors=$(cat "$SYSROOT/sys/block/$_disk/size" 2>/dev/null || echo 0)
    _disk_bytes=$((_sectors * 512))
    # שתי משפחות בלבד (סעיף 9): מתחת ל-300GB = 256, אחרת 500.
    if [ "$_disk_bytes" -lt 322122547200 ]; then _family=256; else _family=500; fi

    echo "capturing" > "$RUN_DIR/state"
    # מה שבאמת ירוץ, ליד ה-stderr של zstd ביומן: ‏zstd שהודר בלי ריבוי
    # תהליכונים מזהיר ומתעלם מ-`-T`, וזה ההפרש בין "ביקשנו" ל"רצנו".
    log "compressing with chunkcut -l $CAPTURE_LEVEL -T $CAPTURE_THREADS (zstd frames of 4MiB, #2533)"

    _parts="$RUN_DIR/parts.txt"
    # ה-GUID הייחודי של הדיסק ושל כל מחיצה חייבים לשרוד את השחזור:
    # ה-BCD של Windows מאתר את מחיצת המערכת לפי הזוג הזה, וטבלה עם
    # GUIDים חדשים = ‏winload.efi 0xc000000e על כל מחשב משוחזר (#26). GUID מחיצה שלא נקרא — unique_guid_gate (#1212).
    # ‏#1212: קוד היציאה של sgdisk נבדק כאן ולא נבלע בצינור, וכל GUID נבדק כ-GUID — "" אינו נכנס למניפסט.
    _table=$(touch_run B-DSK-32.p sgdisk -p "$_node_base" 2>> "$LOG_FILE") || { _capture_failed "$_disk" "sgdisk -p נכשל (rc=$?) — טבלת המחיצות לא נקראה, לא נקלט"; return 1; }
    _disk_guid=$(sgdisk_field "$_table" 'Disk identifier (GUID)')
    printf '%s\n' "$_table" | awk '/^ *[0-9]+ / { print $1 }' > "$RUN_DIR/idx.txt"   # the indexes, from the table itself
    : > "$_parts"; : > "$RUN_DIR/partition.attrs"; : > "$RUN_DIR/uguid.fail"
    while read -r _idx; do
        [ -n "$_idx" ] || continue
        _info=$(touch_run B-DSK-32.i sgdisk -i "$_idx" "$_node_base" 2>> "$LOG_FILE") || { _capture_failed "$_disk" "מחיצה $_idx: sgdisk -i נכשל (rc=$?) — לא נקלט"; return 1; }
        _guid=$(sgdisk_field "$_info" 'Partition GUID code'); _first=$(sgdisk_field "$_info" 'First sector'); _size=$(sgdisk_field "$_info" 'Partition size')
        valid_guid "$_guid" || { _capture_failed "$_disk" "מחיצה $_idx: סוג ה-GPT שנקרא ('$_guid') אינו GUID — לא נקלט"; return 1; }
        _uguid=$(read_unique_guid "$_node_base" "$_idx") || { echo "$_idx|$?|$_uguid" >> "$RUN_DIR/uguid.fail"; _uguid=""; }
        _shrink_entry "$_disk" "$_idx" > "$RUN_DIR/partition.entry" \
            || { _capture_failed "$_disk" "$SHRINK_ERROR"; return 1; }
        printf '%s|%s\n' "$_idx" "$(awk -F'|' '{print $NF}' "$RUN_DIR/partition.entry")" >> "$RUN_DIR/partition.attrs"
        echo "$_idx|$_guid|$_uguid|$_first|$_size" >> "$_parts"
    done < "$RUN_DIR/idx.txt"
    # כותרת GPT תקינה וטבלה ריקה — מצב אחר לגמרי מ"אינו GPT" (עיקרון 5).
    [ -s "$_parts" ] || { _capture_failed "$_disk" "לא נמצאו מחיצות על /dev/$_disk"; return 1; }
    valid_guid "$_disk_guid" || { _capture_failed "$_disk" "ה-GUID של הדיסק לא נקרא מ-sgdisk -p ('$_disk_guid') — לא נקלט (#26)"; return 1; }   # every image: the server refuses "" too
    _why=$(unique_guid_gate "$_parts" "$RUN_DIR/uguid.fail"); [ -z "$_why" ] || { _capture_failed "$_disk" "$_why"; return 1; }

    while IFS='|' read -r _idx _guid _uguid _first _sizesec; do
        _node=$(partition_node "$_disk" "$_idx"); _fs=$(_fs_of "$_node")
        _why=$(capture_bitlocker_gate "$_idx" "$_fs" "$_node"); [ -z "$_why" ] || { _capture_failed "$_disk" "$_why"; return 1; }   # #1806: every partition, before a byte; #1840: encrypted = read raw
        case "$_fs" in ntfs|ntfs-3g)
            _why=$(capture_ntfs_hibernation_reason "$_node" "$RUN_DIR/ntfs-check.$_idx"); _hn_status=$?
            capture_ntfs_gate "$_disk" "$_idx" "$_node" "$_hn_status" "$_why" || { _capture_failed "$_disk" "$CAPTURE_NTFS_ERROR" "$CAPTURE_NTFS_CODE"; return 1; } ;;
            unreadable) _capture_failed "$_disk" "מחיצה $_idx: לא הצלחנו לקרוא את מערכת הקבצים שלה (blkid) — לא נקלט"; return 1 ;;   # #1905: never raw, never past the hibernation gate
            *) _why=$(capture_fs_reason "$_idx" "$_fs" "$_node") || _why="בדיקת מערכת הקבצים לא רצה (capturegate.sh) — לא נקלט"; [ -z "$_why" ] || { _capture_failed "$_disk" "$_why"; return 1; } ;; esac   # #1900: before the space check, not at the end
    done < "$_parts"; _why=$(capture_layout_reason "$_disk" "$_parts") || _why="source_disk|בדיקת הדיסק הדינמי ומחיצת האתחול לא רצה (capturegate.sh) — לא נקלט"; [ -z "$_why" ] || { _capture_failed "$_disk" "${_why#*|}" "${_why%%|*}"; return 1; }   # #1824 LDM, #1822 no ESP
    capture_lvm_prepare "$_disk" || { _capture_failed "$_disk" "$LVM_ERROR"; return 1; }   # #3627: the PV head and every LV as read-only nodes of ours (lvmcapture.sh); nothing without a PV
    # ‏#87: אחרי שער המהובר ולפני חישוב הפריסה — הכיווץ משכתב את $_parts,
    # וכל מה שלמטה (הרצפה, השער החמישי, המניפסט) רואה את הפריסה המצומצמת.
    capture_stage shrink; cd_init_said "$_disk" "$_parts" "$_sector_size"   # #1505: the console's partition table
    capture_space_preflight "$_task" "$_disk" "$_parts" "$_sector_size" \
        || { _capture_failed "$_disk" "$CAPTURE_SPACE_ERROR" "${CAPTURE_SPACE_CODE:-network_server}"; return 1; }
    capture_prepare_views "$_disk" "$_parts" "$_sector_size" \
        || { _capture_failed "$_disk" "${SHRINK_ERROR:-הכיווץ נכשל בלי סיבה (shrink.sh לא נטען?)}"; return 1; }
    capture_lvm_rows "$_parts"   # #3627: after the shrink, which rewrites $_parts: the LV streams join the loop below

    # ‏min_target_bytes הוא מה שהאימג' באמת צריך — סוף המחיצה האחרונה שבטבלה
    # ועוד 256KiB לגיבוי ה-GPT (#1171) — ולא גודל דיסק המקור (#82): דיסק VM
    # ‏"256GB" הוא 256 GiB, שבעה אחוזים יותר מכל כונן פיזי מאותה מחלקה, וכל עוד
    # הדרישה הייתה גודל המקור אף אימג' זהב שנבנה ב-VM לא נכנס לשום ברזל. הרצפה
    # היא הגודל שבו נקלטה כל מחיצה ולא כמה תפוס בה — partclone מסרב לשחזר לתוך
    # מחיצה קטנה ממנה — ולכן אין כאן used_bytes; אותו כלל בשרת
    # (server/images.py). השדות: $4 סקטור התחלה, $5 גודל בסקטורים.
    _min_target=$(awk -F'|' -v disk="$_disk_bytes" -v sector="$_sector_size" '
        { e = ($4 + $5) * sector; if (e > end) end = e }
        END { need = end + 262144            # ‏#1171: עותק הגיבוי של ה-GPT, בלי עיגול
              if (disk >= end && disk < need) need = disk
              printf "%.0f\n", need }' "$_parts")
    # "לא הצלחנו לחשב" אינו "אין מחיצות" ואינו כשל מחיצה (עיקרון 5).
    [ -n "$_min_target" ] || { _capture_failed "$_disk" "לא הצלחנו לחשב את פריסת המחיצות"; return 1; }

    _floor_json=$(capture_floor_json "$_min_target" "$_disk" "$_parts" "$_sector_size") || { _capture_failed "$_disk" "$_floor_json"; return 1; }   # #87, the fifth gate (capturegate.sh)

    capture_stage stream; cd_init_said "$_disk" "$_parts" "$_sector_size"; capture_resume_load "$_task"   # sizes after the shrink; #5001: what the server kept of a cut capture
    capture_bitlocker_note "$_disk" || { _capture_failed "$_disk" "לא הצלחנו לרשום את אזהרת ה-BitLocker — לא נקלט"; return 1; }; command -v capture_agents_note >/dev/null 2>&1 && capture_agents_note "$_disk" "$_parts"   # #1840: before the first byte; #2558: the security-agents note (never blocks)
    _json_parts=""
    _total=0
    # ‏#85: ה-ESP נקרא שוב אחרי הלולאה, לגזירת החותם של מטעני האתחול.
    _esp_node=""
    while IFS='|' read -r _idx _guid _uguid _first _sizesec; do
        capture_partition || return 1   # #2527: one partition -- its read, upload and manifest row (capturepart.sh)
    done < "$_parts"
    # ‏#1466: הבייטים עברו; העותק בזיכרון משוחרר (המקור לא נכתב). כשל = אזהרה בלבד.
    capture_stage restore_size
    [ "${CAPTURE_SINK:-upload}" = discard ] || shrink_restore_source "$_disk"   # #1171: a direct send reads the view again; direct_send_task releases it
    capture_unhib_note "$_disk" || { _capture_failed "$_disk" "לא הצלחנו לרשום שההשהיה בוטלה בעותק — המקור לא נכתב"; return 1; }
    _json_parts=${_json_parts%,}; _os=$(_image_os "$_json_parts")   # #3627: the os from every row, the LVs too
    capture_lvm_json "$_json_parts" "$_disk" || { _capture_failed "$_disk" "$LVM_ERROR"; return 1; }   # the virtual rows leave "partitions" for "lvm"
    _json_parts=$(_mark_expandable "$LVM_PARTS_JSON")
    # ‏#85, אחרי שהבייטים כבר עברו: החותם הוא מידע על האימג', לא שער עליו.
    # ‏boot_ca_json לעולם אינו נכשל — הוא מחזיר `null` וסיבה.
    _bootca=$(boot_ca_json "$_esp_node")
    # תשובה ריקה היתה מייצרת `,,` — מניפסט שאינו JSON, אחרי שכל הבייטים
    # כבר עברו והשרת כבר קיבל אותם. "לא הצלחנו לגזור" הוא מצב מוכר ויש
    # לו ייצוג; מניפסט פגום אינו מצב, הוא תקלה שמתגלה בסוף שעה של קריאה.
    [ -n "$_bootca" ] \
        || _bootca='"boot_ca":null,"boot_ca_error":"החותם לא נגזר בקליטה הזו"'

    # הנתיב קבוע והקורא מכיר אותו. בלי echo של הנתיב ל-stdout: log()
    # מדבר גם הוא ל-stdout, ולכידת $(capture_disk) החזירה פעם בליל
    # שורות לוג במקום נתיב — וה-curl של המניפסט נכשל בשקט (מעבדה, #12).
    printf '{"schema":1,"image_format":2,"family":%s,"os":"%s",%s,"source_disk_bytes":%s,"min_target_bytes":%s,"target_floor_bytes":%s,"scheme":"gpt","sector_size":%s,"disk_guid":"%s","partitions":[%s],"total_compressed_bytes":%s,"compression":"zstd-%s"%s}\n' \
        "$_family" "$_os" "$_bootca" "$_disk_bytes" "$_min_target" "$_floor_json" "$_sector_size" "$_disk_guid" "$_json_parts" "$_total" "$CAPTURE_LEVEL" "$(capture_unhib_json)$_boot_code$LVM_SECTION_JSON" \
        > "$RUN_DIR/new-manifest.json"
}
