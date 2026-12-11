# capturegate.sh -- what a source disk must prove before a capture reads a
# byte of it. POSIX sh (busybox ash). capture.sh calls it; imagesrv-agent loads it
# with capture.sh. The RAID check it asks (#1808) sits in diskfit.sh: a write asks it too.
#
# ‏#1901: הדיסק שהמפעיל בחר (serial), לא רק השם — סדר sda/sdb מתחלף.
# ‏#1808: דיסק שחבר במערך RAID (Intel RST / ‏DDF / ‏md) אינו דיסק רגיל.
# ‏#1900: מערכת קבצים שהשרת לא יקבל, או מקור 4Kn — נדחים לפני הבייט הראשון,
# לא אחרי שעה של קריאה והעלאה.

#: ‏#1900: התאום של `server/images.py:FILESYSTEMS` (בלי ""; ‏_fs_of לא מדפיס
#: ריק). ‏`tests/test_capture_gates.py` משווה את שתי הרשימות — מקור אחד, לא שניים.
#: ‏#1840: ‏BitLocker נקלט גולמי (partclone.dd), כמו unknown — hibernation.sh.
CAPTURE_FILESYSTEMS="ntfs vfat ext4 btrfs xfs swap unknown BitLocker LVM2_member"   # #3415: xfs (partclone.xfs); #3627: an LVM PV, only after lvm_capture_reason passed it

capture_identity_reason() {
    # $1 = disk, $2 = the serial the server recorded when the capture was
    # ordered ("" / "null" = none was known). Prints the refusal, or nothing.
    _ci_now=$(disk_serial "$1")
    case "$2" in
        ''|null)
            # בלי serial מההזמנה: מותר רק כשאין עם מה להתבלבל (#1901, "מקרה מותר").
            _ci_n=$(list_disks | wc -l); _ci_n=$((_ci_n + 0))
            [ "$_ci_n" -eq 1 ] && return 0
            echo "לא ניתן לוודא ש-/dev/$1 הוא הדיסק שנבחר: לא נרשם לו מספר סידורי בהזמנה, ובמחשב $_ci_n דיסקים — לא נקלט" ;;
        *)
            [ "$_ci_now" = "$2" ] || { echo "/dev/$1 אינו הדיסק שנבחר: בהזמנה מספר סידורי $2, עכשיו ${_ci_now:-לא ידוע} (סדר הדיסקים השתנה?) — לא נקלט"; return 0; }
            # ‏#2486: תאום (אותו serial ואותו גודל, #2448) עונה לאותה הזמנה — אי אפשר לדעת איזה מהם נבחר.
            # ‏target_twin ולא target_unique: האחרון מסמן יעד שחזור (foreign), וכאן אין יעד כזה.
            command -v target_twin > /dev/null 2>&1 || { echo "בדיקת הדיסק התאום לא רצה (failmark.sh לא נטען) — לא נקלט"; return 0; }
            _ci_tw=$(target_twin "$1") || return 0
            echo "לדיסק /dev/$1 ולדיסק $_ci_tw אותו מספר סידורי ($2) ואותו גודל — אי אפשר לדעת איזה מהם נבחר; לא נקלט" ;;
    esac
}

capture_source_reason() {
    # $1 = disk; $2 (a capture task, and a direct send since #1955) = the
    # serial it was ordered for. Prints the refusal, or nothing.
    if command -v idle_wc_ready > /dev/null 2>&1; then _cs=$(idle_wc_ready "$1" src) || { echo "$_cs — לא נקלט"; return; }; fi   # #3271 H2: never a disk under the waiting-screen write check, or with its pattern left on it (idlegate.sh)
    if [ $# -ge 2 ]; then
        _cs=$(capture_identity_reason "$1" "$2"); [ -z "$_cs" ] || { echo "$_cs"; return; }
    fi
    _cs=$(raid_member_reason "$1") || { echo "בדיקת ה-RAID לא רצה (diskfit.sh לא נטען) — לא נקלט"; return; }
    [ -z "$_cs" ] || { echo "$_cs"; return; }
    # ‏#1900: השרת מקבל רק מניפסט של 512 (images.py). ריק = לא זמין — capture_disk מסרב לו בשמו.
    _cs=$(logical_block_size "$DEVROOT/$1")
    [ -z "$_cs" ] || [ "$_cs" = 512 ] \
        || echo "מקור 4Kn (סקטור לוגי של $_cs בייט) אינו נתמך — אימג' נשמר בסקטורים של 512 בלבד; לא נקלט"
}

capture_fs_reason() {
    # $1 = partition index, $2 = fs as _fs_of prints it, $3 = its node. #1900: refused here,
    # before the space check and the first byte -- not by the server at the end.
    [ "$2" != vfat ] || { capture_fat_reason "$1" "$3"; return; }   # #1823
    if [ "$2" = LVM2_member ]; then   # #3627: the gate and the layout of the PV; no LVM library = refused by name, never streamed as a raw partition
        if command -v lvm_capture_reason > /dev/null 2>&1; then lvm_capture_reason "$1" "$3"
        else echo "מחיצה $1: LVM — ספריית ה-LVM של הסוכן לא נטענה — לא נקלט"; fi
        return
    fi
    case " $CAPTURE_FILESYSTEMS " in *" $2 "*) return 0 ;; esac
    echo "מחיצה $1: מערכת הקבצים $2 אינה נתמכת לקליטה (נתמכות: ntfs, vfat, ext4, btrfs, xfs, LVM2_member) — לא נקלט"
}

_cg_le() { # $1 file, $2 offset, $3 bytes -- little-endian unsigned; rc 1 = a short read
    _le_n=$3; _le_v=0; _le_m=1
    # shellcheck disable=SC2046 # one word per byte
    set -- $(od -An -tu1 -j "$2" -N "$3" "$1" 2>/dev/null)
    [ "$#" -eq "$_le_n" ] || return 1
    for _le_b; do _le_v=$((_le_v + _le_b * _le_m)); _le_m=$((_le_m * 256)); done
    echo "$_le_v"
}

capture_fat_reason() {
    # $1 = partition index, $2 = node. #1823: partclone.fat refuses a FAT whose FAT[1]
    # lacks the clean-shutdown bit (or the no-I/O-error bit) -- -I does not help there:
    # get_used_block() checks it unconditionally (fatclone.c, master, read 03/11/2026).
    # Read the way it reads it; a check that could not read is a refusal (principle 5).
    _cf_bad="מחיצה $1 (FAT): לא הצלחנו לקרוא את כותרת ה-FAT — לא נקלט"
    _cf_bps=$(_cg_le "$2" 11 2) && _cf_spc=$(_cg_le "$2" 13 1) && _cf_rsv=$(_cg_le "$2" 14 2) \
        && _cf_nf=$(_cg_le "$2" 16 1) && _cf_root=$(_cg_le "$2" 17 2) && _cf_t16=$(_cg_le "$2" 19 2) \
        && _cf_f16=$(_cg_le "$2" 22 2) && _cf_t32=$(_cg_le "$2" 32 4) && _cf_f32=$(_cg_le "$2" 36 4) \
        && [ "$_cf_bps" -gt 0 ] && [ "$_cf_spc" -gt 0 ] || { echo "$_cf_bad"; return; }
    if [ "$_cf_f16" -ne 0 ]; then   # FAT12/16: by cluster count, like partclone (FAT12 is not checked)
        [ "$_cf_t16" -ne 0 ] || _cf_t16=$_cf_t32
        [ $(((_cf_t16 - _cf_rsv - _cf_nf * _cf_f16 - (_cf_root * 32 + _cf_bps - 1) / _cf_bps) / _cf_spc)) -ge 4085 ] || return 0
        _cf_w=2; _cf_clean=32768; _cf_io=16384
    elif [ "$_cf_f32" -ne 0 ]; then _cf_w=4; _cf_clean=134217728; _cf_io=67108864
    else echo "מחיצה $1 (FAT): סוג ה-FAT לא זוהה מהכותרת — לא נקלט"; return; fi
    _cf_e=$(_cg_le "$2" $((_cf_rsv * _cf_bps + _cf_w)) "$_cf_w") || { echo "$_cf_bad"; return; }
    [ $((_cf_e & _cf_clean)) -ne 0 ] \
        || { echo "מחיצה $1 (FAT/ESP) מסומנת כלא נקייה — המחשב לא כובה כראוי. הפעילו את Windows, כבו אותו כרגיל, וקלטו שוב; המקור לא נכתב — לא נקלט"; return; }
    [ $((_cf_e & _cf_io)) -ne 0 ] \
        || echo "מחיצה $1 (FAT/ESP): Windows רשם בה שגיאת קלט/פלט — בדקו את הדיסק לפני הקליטה; המקור לא נכתב — לא נקלט"
}

#: ‏#1824: סוגי המחיצות של דיסק דינמי (LDM) — metadata ו-data (‏sgdisk 4201/4200).
CAPTURE_LDM_GUIDS="5808C8AA-7E8F-42E0-85D2-E1E90434CFB3 AF9B60A0-1431-4F62-BC68-3311714A69AD"

capture_layout_reason() {
    # $1 = disk, $2 = parts file (index|type_guid|...). After the per-partition
    # gates (hibernation, BitLocker), before the space check. Prints
    # "code|reason" -- or nothing; a check that could not run is a refusal too.
    # ‏#1824: מחיצת LDM אינה Basic Data — ‏_partition_role קורא לה data ו-partclone.dd
    # היה מעתיק חצי ממערך דינמי כאילו היה דיסק שלם.
    # ‏#1822: ‏Windows על GPT עולה רק מ-ESP. בלי ESP בדיסק הזה הוא נמצא על דיסק אחר,
    # והאימג' לא יעלה אחרי שחזור. ‏data ולינוקס (‏bios_grub) בלי ESP — נקלטים.
    _cl_esp=0
    while IFS='|' read -r _cl_i _cl_g _cl_r; do
        case " $CAPTURE_LDM_GUIDS " in *" $(printf '%s' "$_cl_g" | tr 'a-f' 'A-F') "*)
            echo "source_dynamic|זה דיסק דינמי של Windows (מחיצה $_cl_i) — אפשר לקלוט רק דיסק Basic; לא נקלט"; return 0 ;; esac
        [ "$(_partition_role "$_cl_g")" = esp ] && _cl_esp=1
    done < "$2"
    [ "$_cl_esp" = 1 ] && return 0
    while IFS='|' read -r _cl_i _cl_g _cl_r; do
        [ "$(_partition_role "$_cl_g")" = windows ] || continue
        _cl_n=$(partition_node "$1" "$_cl_i")
        _cl_s=$(_system_role "$_cl_i" "$_cl_n" "$(_fs_of "$_cl_n")") || { echo "source_disk|$_cl_s — לא נקלט"; return 0; }
        [ "$_cl_s" = windows ] && { echo "source_no_esp|על הדיסק הזה מותקן Windows (מחיצה $_cl_i) אבל אין בו מחיצת אתחול (EFI) — היא על דיסק אחר, ואימג' ממנו לא יעלה אחרי שחזור; לא נקלט"; return 0; }
    done < "$2"
    return 0
}

capture_floor_json() {
    # $1 = min_target bytes, $2 = disk, $3 = the parts file, $4 = the sector size. Moved out of capture_disk (#3627: it was
    # on the wall). stdout: the floor as the manifest writes it (`null` = none asked), or -- rc 1 -- the refusal.
    _min_target=$1; _disk=$2; _parts=$3; _sector_size=$4
    # ‏#87, השער החמישי: פריסה שאינה נכנסת לכונן היעד נתפסת **כאן**, לפני
    # שבייט אחד זז, ולא מול כיתה. דיסק בנייה גדול מכונן הכיתה — או דיסק
    # ‏VM ‏"256GB" שהוא 256 GiB — מייצר אימג' תקין לגמרי שאין לאן לכתוב
    # אותו, ובדיקה 2.7 בשחזור תחסום אותו בצדק על כל תחנה בנפרד. הסירוב
    # נושא את שלושת המספרים שהופכים אותו לפעולה: מה צריך, מה יש, וכמה
    # לכווץ. הכיווץ עצמו כבר רץ למעלה (shrink.sh) — מה שנשאר גדול מדי, נשאר.
    _floor_json="null"
    if [ -n "$CAPTURE_TARGET_BYTES" ]; then
        # רצפה שאינה מספר אינה "אין רצפה": ערך שגוי שמדלג על הבדיקה הוא
        # בדיוק "לא הצלחנו לבדוק" שנראה כמו "בדקנו, הכל תקין".
        #
        # ‏`0?*` פוסל אפסים מובילים, וזה **לא קפדנות**: הערך נכתב למניפסט
        # כמספר JSON, ו-`010000000000` אינו JSON תקין. ההשוואה המספרית
        # למטה דווקא מצליחה, ולכן הקליטה הייתה רצה עד סופה — המניפסט
        # נכתב אחרון — ורק אז השרת היה דוחה את האימג'. שעה של קריאת
        # דיסק, ואז כישלון שאין לו שום קשר נראה לערך שהוקלד.
        case "$CAPTURE_TARGET_BYTES" in
            *[!0-9]* | 0?*)
                echo "רצפת כונן היעד אינה מספר בייטים תקין (ספרות בלבד, בלי אפסים מובילים): $CAPTURE_TARGET_BYTES"
                return 1 ;;
        esac
        if [ "$_min_target" -gt "$CAPTURE_TARGET_BYTES" ]; then
            echo "הפריסה גדולה מכונן היעד: האימג' צריך $_min_target בייט, הקטן שביעדים${CAPTURE_TARGET_NAME:+ ($CAPTURE_TARGET_NAME)} מחזיק $CAPTURE_TARGET_BYTES — יש לכווץ $((_min_target - CAPTURE_TARGET_BYTES)) בייט לפני הקליטה$(shrink_unshrinkable_hint "$_disk" "$_parts" "$_sector_size")"
            return 1
        fi
        _floor_json="$CAPTURE_TARGET_BYTES"
    fi
    echo "$_floor_json"
}

# --- #3627: LVM. The work is in lvm/lvmcapture.sh; these are the entries capture.sh calls. They do nothing on a disk
# with no PV, and sit here because every harness of capture.sh loads this file.
capture_lvm_prepare() {
    _lw_d=$1; set -- "$RUN_DIR"/lvm.layout.*   # $1 = disk
    LVM_ERROR=""
    [ -f "$1" ] || { rm -f "$RUN_DIR/lvm.rows" "$RUN_DIR/lvm.vols" "$RUN_DIR/lvm.pvs"; return 0; }
    lvm_capture_prepare "$_lw_d"
}
capture_lvm_rows() { [ ! -s "$RUN_DIR/lvm.rows" ] || lvm_capture_rows "$1"; }   # $1 = the parts file
capture_lvm_json() {
    # $1 = the loop's partition objects, $2 = disk. LVM_PARTS_JSON = the real partitions, LVM_SECTION_JSON = the lvm section.
    LVM_PARTS_JSON=$1; LVM_SECTION_JSON=""; LVM_ERROR=""
    [ -s "$RUN_DIR/lvm.vols" ] || return 0
    lvm_capture_json "$1" || { LVM_ERROR="LVM: מקטע ה-lvm של המניפסט לא נבנה — לא נקלט"; return 1; }
    lvm_capture_release "$2" || { LVM_ERROR="LVM: צמתי ה-dm של המקור לא שוחררו ($LVM_RELEASE_ERR) — לא נקלט"; return 1; }
}
capture_lvm_abort() {   # $1 = disk. A capture that failed lets go of its nodes; one that stays is in the log
    [ -f "$RUN_DIR/targets/$1/lvm.nodes" ] || return 0
    lvm_capture_release "$1" || log "lvm: nodes still held after a failed capture: $LVM_RELEASE_ERR"
}
