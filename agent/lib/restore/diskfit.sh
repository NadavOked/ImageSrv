# diskfit.sh -- check 2.7: does the image fit this disk. Asked by name and
# before the partition table is touched (#12). POSIX sh (busybox ash).
# ‏required_bytes הוא התאום של server/images.py:required_bytes (#82). פוצל
# מ-restore.sh ב-#1217 לפני קיר 300 השורות, בלי שינוי התנהגות; הקוראים הם
# run_restore (restore.sh) ו-run_restore_drawers (drawers.sh).

required_bytes() {
    # $1 = manifest file. כמה בייטים הכונן חייב להחזיק כדי שהפריסה
    # תיכתב עליו: סוף המחיצה האחרונה, ועוד מגה-בייט לעותק הגיבוי של
    # ה-GPT וליישור. **לא** ‏min_target_bytes שבמניפסט — בכל אימג'
    # שנקלט לפני #82 הוא גודל דיסק המקור, וזה חסם כל אימג' שנבנה
    # במכונה וירטואלית מלהיכנס לכונן פיזי מאותה מחלקה.
    #
    # אותו כלל בדיוק בשרת (server/images.py:required_bytes), ויש בדיקה
    # שמריצה את שניהם על אותם מניפסטים ומשווה מספר למספר. מניפסט בלי
    # גיאומטריה מלאה נופל אחורה לשדה המוצהר, שהוא השמרני מהשניים; בלי
    # שניהם הפלט ריק, והקורא נכשל במקום לנחש.
    jq -r '
      (.sector_size // 512) as $ss
      | [ .partitions[]
          | select((.start_sector != null) and (.size_bytes != null))
          | .start_sector * $ss + .size_bytes ] as $ends
      | if ($ends | length) == 0 or ($ends | length) != (.partitions | length)
        then (.min_target_bytes // empty)
        else ($ends | max) as $end
             | ($end + 262144) as $need         # ‏#1171: GPT backup, no MiB round-up
             | if (.source_disk_bytes != null) and (.source_disk_bytes >= $end)
                  and (.source_disk_bytes < $need)
               then .source_disk_bytes else $need end
        end' "$1" 2>/dev/null
}

disk_fits() {
    # $1 = disk name, $2 = manifest file. בדיקה 2.7: כונן קטן מדי נתפס
    # **בשמו ולפני שנגענו בו**, ולא כ"כשל טבלת מחיצות" עמום אחרי
    # ש-apply_gpt כבר הריץ --zap-all (מעבדה, #12). שני המספרים נכנסים
    # להודעה, כי "קטן מדי" בלי כמה וכמה אינו אבחנה.
    # ‏#1808: חבר במערך RAID — לפני כל כתיבה (שחזור לחבר אחד שובר את המערך).
    # מגירה שהמפעיל אישר בה כתיבה (drawergate.sh, נדב 22/10) — raid_wipe מוחק לפני הכתיבה.
    disk_busy_gate "$1" || return 1   # #2233: mounted, swap or held is never written (diskbusy.sh)
    _rm=$(raid_member_reason "$1")
    [ -z "$_rm" ] || [ -s "$RUN_DIR/targets/$1/raid_wipe" ] || { target_set "$1" "failed" "$_rm"; return 1; }
    _n=$(required_bytes "$2")
    # בלי `|| echo 0`: ‏blockdev שנכשל אינו כונן בגודל אפס. שניהם היו
    # נחסמים, אבל ההודעה הייתה אומרת "הכונן קטן מדי, יש בו 0 בייט" על
    # כונן שלא הצלחנו למדוד — וזה בדיוק קיפול שני מצבים לאחד. ה-stderr
    # ליומן ולא ל-/dev/null, כי הסיבה היא מה שמבדיל ביניהם.
    _h=$(blockdev --getsize64 "$DEVROOT/$1" 2>> "$LOG_FILE")
    # שני הערכים חייבים להיות מספרים לפני שמשווים אותם. קודם לכן ההשוואה
    # הייתה `[ -n "$_need" ] && [ ... ] 2>/dev/null` — כלומר מניפסט שלא
    # ידענו לקרוא ממנו את הדרישה **דילג על הבדיקה כולה** והמשיך לכתוב.
    # זה בדיוק עיקרון 5: "לא הצלחנו לבדוק" נראה כמו "בדקנו, הכל תקין".
    case "$_n" in ''|*[!0-9]*) _n="" ;; esac
    case "$_h" in ''|*[!0-9]*) _h="" ;; esac
    if [ -z "$_n" ] || [ -z "$_h" ]; then
        target_set "$1" "failed" \
            "לא ניתן לדעת אם האימג' נכנס: נדרש ${_n:-לא ידוע} בייט, בדיסק ${_h:-לא ידוע}"
        return 1
    fi
    # #3262 (Nadav 14/11): up to 64 MiB short, with room in the last partition and the switch ON
    # (default off) -- admitted; the fs is shrunk first, then the partition (tailshrink.sh). Not loaded = refused.
    if [ "$_h" -lt "$_n" ] && ! { command -v tail_shrink_admit > /dev/null 2>&1 && tail_shrink_admit "$1" "$2" "$_h"; }; then    # #1171: the gap itself in MiB, before the two 12-digit numbers
        target_set "$1" "failed" "הדיסק קטן מדי ב-⁦$(( (_n - _h + 1048575) / 1048576 )) MiB⁩\
 (נדרשים $_n בייט, בדיסק $_h; חסרים $((_n - _h)) בייט)$(fit_bitlocker_hint "$2")"
        return 1
    fi
    # #1897/#1354: ראש רק בחלוקה שהמפעיל אישר (#1898); ההכרעה עצמה ב-fit_layout_check.
    _sh=$([ ! -e "$RUN_DIR/targets/$1/share.ok" ] || echo 1)
    _fl=$(SHARE_HEAD=$_sh fit_layout_check "$2" "$_h" "$_n")
    [ "$_fl" = ok ] || { target_set "$1" "failed" "${_fl#*|}"; return 1; }
}

fit_layout_check() {
    # $1 manifest, $2 disk bytes, $3 required bytes. stdout: ok | short|<words> | unchecked|<words>.
    # #1897 (נדב 04/11): כל מחיצה שכווצה בקליטה חוזרת לגודלה במקור, ורק C: מתפשרת --
    # דיסק שקטן מזה נדחה בשם, לפני הטבלה; ואז #1354: נכנס = גם נשאר מקום לעבוד.
    # disk_fits קורא לה ומסך השיכפול המקומי (lc_min_free, #2404) -- אותה הכרעה, לא תאום.
    _fv=$(volumes_fit "$1" "$2" "$(_expand_candidate "$1" | cut -d'|' -f1)")
    case "$_fv" in ok) min_free_check "$1" "$2" "$3" ;; short\|*) echo "$_fv" ;;
        *) echo "unchecked|לא הצלחנו לבדוק אם המחיצות המכווצות יחזרו לגודלן במקור — לא נכתב" ;; esac
}

fit_bitlocker_hint() {   # $1 = manifest. #1840: an encrypted volume is copied as it is -- the refusal says so
    _fb=$(jq -r '[.partitions[] | select(.fs == "BitLocker") | .index | tostring] | join(", ")' "$1" 2>> "$LOG_FILE") || return 0
    [ -z "$_fb" ] || printf ' — מחיצה %s מוצפנת ב-BitLocker ומועתקת כמו שהיא, בלי כיווץ: נדרש דיסק בגודל המקור או גדול ממנו' "$_fb"
}

# --- #1897 (Nadav 04/11): the plan expand_last writes when the shrunk partitions
# go back to their source size -- the twin of share_tail/share_head/_move_to_tail
# (expandshare.sh; a test compares it with the sgdisk call) and of
# server/library/minfree.py:cand_room. returns: a partition capture shrank,
# after the candidate, or before it when the split was approved ($head 1, #1898).
# cand_room: the sectors the candidate gets on a disk of $d bytes.
RETURN_JQ='def returns($cp; $head): (.shrunk_from_bytes | type) == "number" and .shrunk_from_bytes > .size_bytes
    and .index != $cp.index and (.start_sector > $cp.start_sector or ($head == "1" and .start_sector < $cp.start_sector));
  def back($cp; $head): [.partitions[] | select(returns($cp; $head))];
  def mib_up: ((. + 2047) / 2048 | floor) * 2048;
  def cand_room($d; $cp; $head):
    (if $head != "1" then 0 else reduce ([.partitions[] | select(.start_sector < $cp.start_sector)] | sort_by(.start_sector))[] as $p
       (0; (if . > 0 then (($p.start_sector + .) | mib_up) - $p.start_sector else . end)
           + (if ($p | returns($cp; $head)) then ($p.shrunk_from_bytes - $p.size_bytes) / 512 | floor else 0 end)) end) as $off
    | (reduce ([.partitions[] | select(.start_sector > $cp.start_sector)] | sort_by(.start_sector) | reverse)[] as $p
        (($d / 512 | floor) - 34; ((if ($p | returns($cp; $head)) then $p.shrunk_from_bytes else $p.size_bytes end) / 512 | floor) as $z
         | ((. - $z + 1) / 2048 | floor) * 2048 - 1))
      - (($cp.start_sector + $off) | mib_up) + 1;'

volumes_fit() {
    # $1 manifest, $2 disk bytes, $3 the index expand_last stretches. stdout: ok |
    # short|<words: each partition that goes back, by name and size>. Only the
    # candidate gives way, down to its size in the image. jq failing prints
    # nothing -- the caller refuses (principle 5).
    jq -r --argjson d "$2" --arg c "$3" --arg head "${SHARE_HEAD:-}" "$RETURN_JQ"'
      def gb: . / 1e8 | floor / 10;
      ([.partitions[] | select((.index | tostring) == $c)] | .[0]) as $cp
      | if $cp == null then "ok" else back($cp; $head) as $b | (cand_room($d; $cp; $head) * 512) as $r
        | if ($b | length) == 0 or $r >= $cp.size_bytes then "ok"
          else "short|הדיסק קטן מדי ב-⁦\(($cp.size_bytes - $r + 1048575) / 1048576 | floor) MiB⁩: "
               + ([$b[] | "מחיצה \(.index) חוזרת לגודלה במקור, ⁦\(.shrunk_from_bytes | gb) GB⁩"] | join("; "))
               + " — ולמחיצה \($cp.index) נשארים ⁦\([$r, 0] | max | gb) GB⁩, והיא צריכה ⁦\($cp.size_bytes | gb) GB⁩" end end' "$1" 2>> "$LOG_FILE"
}

# --- #1354: מינימום מקום פנוי במחיצת המערכת אחרי השחזור ----------------------
# הערך הוא הגדרה בקונסולה (min_free_gb, server/minfree.py) ומגיע בכל תשובת
# hello. ברירת המחדל כאן היא התאום של MIN_FREE_GB_DEFAULT שם -- יש טסט
# שמשווה. ערך שלא הגיע או אינו תקין = ברירת המחדל, **לא 0** (עיקרון 5):
# 0 הוא "הכלל כבוי", והוא נבחר רק במפורש בקונסולה.
MIN_FREE_GB_DEFAULT=20
MIN_FREE_GB_MAX=500

min_free_take() {
    # $1 = hello answer. The last value the server sent, kept for this boot --
    # the local clone (no server) uses it. Missing = no file.
    _mt=$(json_get "$1" ".min_free_gb")
    case "$_mt" in null|'') return 0 ;; esac
    if ! _min_free_valid "$_mt"; then
        log "min_free_gb from the server is not 0-$MIN_FREE_GB_MAX ($_mt) -- the default ${MIN_FREE_GB_DEFAULT}GB" >&2
        rm -f "$RUN_DIR/min_free_gb"; return 0
    fi
    echo "$_mt" > "$RUN_DIR/min_free_gb"
}

_min_free_valid() {
    # 1-3 digits, no leading zero (ash reads 020 as octal), at most the max.
    case "$1" in 0) return 0 ;; ''|0*|*[!0-9]*|????*) return 1 ;; esac
    [ "$1" -le "$MIN_FREE_GB_MAX" ]
}

min_free_gb() {
    _mg=$(cat "$RUN_DIR/min_free_gb" 2>/dev/null)
    _min_free_valid "$_mg" && { echo "$_mg"; return 0; }
    log "no min_free_gb from the server -- using the default ${MIN_FREE_GB_DEFAULT}GB" >&2
    echo "$MIN_FREE_GB_DEFAULT"
}

# #1875: which partition is the system partition -- ONE rule, read by
# system_free_after (min-free), hostname.sh (_mount_windows) and, as a twin,
# server/minfree.py:system_partition. Evidence first: capture records
# "system": true where Windows/System32/config/SYSTEM sits (manifest.sh).
# A manifest without the mark (captured before #1875): the LARGEST windows
# partition -- an OEM/tools partition is small, C: holds the system. Two at the
# same top size, or one without a size, is real doubt: {ambiguous}, which
# min-free reports as unchecked, never as a wrong "short" (principle 5). No
# windows partition: the one linux partition; #1899: more than one without a
# mark (a separate /boot) is {ambiguous} too -- the first was /boot.
# #5127: an LVM image (volumes in .lvm) -- its system partition is the root VOLUME, by name (else the one non-swap volume, else
# {ambiguous}); it grows when the PV under it is the one expand_last stretches (follow). Twin: minfree.py:_lvm_system.
SYSTEM_PART_JQ='def plain_system_part:
  [.partitions[] | select((.start_sector | type) == "number")] as $p
  | [$p[] | select(.system == true)] as $m
  | (if ($m | length) > 0 then $m else [$p[] | select(.role == "windows")] end) as $w
  | if ($w | length) == 1 then $w[0]
    elif ($w | length) > 1 then
      if ([$w[] | .size_bytes | type == "number"] | all) | not then {ambiguous: true, role: $w[0].role}
      else ($w | map(.size_bytes) | max) as $top | [$w[] | select(.size_bytes == $top)]
           | if length == 1 then .[0] else {ambiguous: true, role: $w[0].role} end end
    else [$p[] | select(.role == "linux")]
         | if length == 1 then .[0] elif length > 1 then {ambiguous: true, role: "linux"} else null end end;
  def lvm_root: [(.lvm.volumes // [])[] | select(.fs != "swap")] as $n
    | (([$n[] | select(.lv == "root")] | .[0]) // (if ($n | length) == 1 then $n[0] else {ambiguous: true, role: "linux"} end));
  def system_part: if ((.lvm.volumes // []) | length) > 0 then lvm_root else plain_system_part end;
  def follow: (.pv_index // .index);'

system_partition() {
    # $1 manifest. stdout: the index | ambiguous | nothing (no windows/linux).
    jq -r "$SYSTEM_PART_JQ"' system_part | if . == null then empty
        elif .ambiguous then "ambiguous" else .index end' "$1" 2>> "$LOG_FILE"
}

system_free_after() {
    # $1 manifest, $2 disk bytes, $3 required bytes, $4 the index expand_last
    # stretches ("" = none). stdout: free|role -- the bytes left free in the
    # system partition (system_part above) after the restore; unknown|role when
    # its used_bytes was not measured; ambiguous|windows when it cannot be told;
    # none| when there is no windows/linux partition at all. #1897 (Nadav 04/11):
    # when shrunk partitions go back to their source size (back, RETURN_JQ), it
    # is the candidate -- it gets cand_room -- or one of them, at its source
    # size. Otherwise it grows only when it is the one expand_last stretches,
    # past its 1 GiB threshold, as before. Twin: server/library/minfree.py:free_after.
    jq -r --argjson d "$2" --argjson n "$3" --arg c "$4" --arg head "${SHARE_HEAD:-}" "$SYSTEM_PART_JQ$RETURN_JQ"'
      system_part as $s
      | if $s == null then "none|"
        elif $s.ambiguous then "ambiguous|" + $s.role
        elif ($s.used_bytes | type) != "number" or $s.used_bytes < 0
             or ($s.size_bytes | type) != "number" then "unknown|" + $s.role
        else ([.partitions[] | select((.index | tostring) == $c)] | .[0]) as $cp
             | (if $cp == null then 0
                elif (back($cp; $head) | length) > 0 then
                  if ($s | follow) == $cp.index then cand_room($d; $cp; $head) * 512 - $s.size_bytes
                  elif ($s | returns($cp; $head)) then $s.shrunk_from_bytes - $s.size_bytes else 0 end
                elif (($s | follow) | tostring) == $c and $d - $n > 1073741824 then $d - $n
                else 0 end) as $grow
             | "\($s.size_bytes - $s.used_bytes + $grow | floor)|" + $s.role end' "$1" 2>> "$LOG_FILE"
}

min_free_check() {
    # $1 manifest, $2 disk bytes, $3 required bytes. stdout: ok |
    # short|<words> | unchecked|<words>. "Not measured" is not "fits"
    # (principle 5), and the words carry the number. The partition that grows
    # is expand_last's own choice (_expand_candidate, EXPAND_OVERRIDE included).
    _mr_gb=$(min_free_gb); [ "$_mr_gb" -gt 0 ] || { echo ok; return 0; }
    _mr=$(system_free_after "$1" "$2" "$3" "$(_expand_candidate "$1" | cut -d'|' -f1)")
    _mr_free=${_mr%%|*}; _mr_role=${_mr#*|}
    _mr_where="ב-C:"; [ "$_mr_role" = linux ] && _mr_where="במחיצת הלינוקס הראשית"
    case "$_mr_free" in
        none) echo ok; return 0 ;;
        ambiguous)   # #1875/#1899: the twins of server/minfree.py's AMBIGUOUS_WHY
            if [ "$_mr_role" = linux ]; then
                echo "unchecked|לא נבדק אם יישארו ⁦${_mr_gb}GB⁩ פנויים $_mr_where — לא ידוע איזו מחיצת לינוקס היא השורש (אין סימון מהקליטה, ויש יותר מאחת)"
            else
                echo "unchecked|לא נבדק אם יישארו ⁦${_mr_gb}GB⁩ פנויים $_mr_where — לא ידוע איזו מחיצת windows היא C: (אין סימון מהקליטה, ואין אחת גדולה מכולן)"
            fi
            return 0 ;;
        ''|unknown|*[!0-9]*)
            echo "unchecked|לא נבדק אם יישארו ⁦${_mr_gb}GB⁩ פנויים $_mr_where — לא נמדד כמה תפוס בה (used_bytes חסר)"
            return 0 ;;
    esac
    if [ "$_mr_free" -lt $((_mr_gb * 1073741824)) ]; then
        echo "short|לא נכנס — יישארו רק ⁦$(awk -v b="$_mr_free" 'BEGIN { printf "%.1f", b / 1073741824 }') GB⁩ פנויים $_mr_where, המינימום ⁦${_mr_gb}GB⁩"
    else
        echo ok
    fi
}

# --- #1808: a member of a RAID set (Intel RST / DDF / md) is not a plain disk.
# Asked before a capture reads (capturegate.sh) and before a restore writes
# (disk_fits). Never assembles or writes through the array.

raid_member_probe() {
    # $1 = disk. Prints `none`, the member TYPE (isw_raid_member, ...), or
    # `?<why>` when the check itself failed (principle 5: never `none`).
    # blkid rc 2 is also its answer to "could not open/read" (measured,
    # util-linux 2.41.5) -- so the tail of the disk, where IMSM and DDF keep
    # their anchors, is read here first: that read is the positive evidence.
    _rp_n=$(cat "$SYSROOT/sys/block/$1/size" 2>/dev/null)
    case "$_rp_n" in ''|*[!0-9]*) echo "?גודל הדיסק לא זמין"; return ;; esac
    [ "$_rp_n" -ge 16 ] || { echo "?הדיסק קטן מ-16 סקטורים"; return; }
    _rp_raw="$RUN_DIR/raidtail.$$"; _rp_txt="$RUN_DIR/raidtail.txt.$$"
    dd if="$DEVROOT/$1" bs=512 skip=$((_rp_n - 16)) count=16 > "$_rp_raw" 2>> "$LOG_FILE" \
        && [ "$(wc -c < "$_rp_raw")" -eq 8192 ] \
        || { rm -f "$_rp_raw"; echo "?קריאת סוף הדיסק נכשלה"; return; }
    tr -d '\0' < "$_rp_raw" > "$_rp_txt" || { rm -f "$_rp_raw" "$_rp_txt"; echo "?פענוח סוף הדיסק נכשל"; return; }
    LC_ALL=C grep -qF 'Intel Raid ISM Cfg Sig. ' "$_rp_txt"; _rp_rc=$?
    rm -f "$_rp_raw" "$_rp_txt"
    case "$_rp_rc" in 0) echo isw_raid_member; return ;; 1) ;; *) echo "?חיפוש החתימה נכשל (grep rc=$_rp_rc)"; return ;; esac
    _rp_t=$(blkid -p -u raid -o value -s TYPE "$DEVROOT/$1" 2>> "$LOG_FILE"); _rp_rc=$?
    case "$_rp_rc" in
        0) case "$_rp_t" in *_raid_member) echo "$_rp_t" ;; *) echo none ;; esac ;;
        2) echo none ;;
        *) echo "?blkid rc=$_rp_rc" ;;
    esac
}

raid_member_reason() {
    # $1 = disk. The refusal before any read for a capture or write for a
    # restore, or nothing. Never assembles or writes through the array (#1808).
    _rr=$(raid_member_probe "$1")
    case "$_rr" in
        none) ;;
        \?*) echo "לא הצלחנו לבדוק אם /dev/$1 חבר במערך RAID: ${_rr#?} — לא נגענו בדיסק" ;;
        isw_raid_member) echo "/dev/$1 חבר במערך RAID של Intel ($_rr) — העבירו את ה-BIOS ל-AHCI; לא נגענו בדיסק" ;;
        *) echo "/dev/$1 חבר במערך RAID ($_rr) — לא נגענו בדיסק" ;;
    esac
}

raid_member_json() {
    # $1 = disk. The hello field (build machine only, like `scheme`): the
    # member TYPE, false = checked and none, null = could not check.
    [ "${D_ROLE:-}" = build ] || return 0
    _rj=$(raid_member_probe "$1")
    case "$_rj" in none) printf ',"raid_member":false' ;; \?*) printf ',"raid_member":null' ;;
        *) printf ',"raid_member":"%s"' "$(json_escape "$_rj")" ;; esac
}
