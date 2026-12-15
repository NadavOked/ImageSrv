# tools_carve.sh -- #2804: file recovery that writes what it finds to the
# destination (tooldest.sh): scalpel, foremost, extundelete, magicrescue +
# recoverjpeg (photorec has its own file, tools_photorec.sh); and testdisk's
# read-only partition search (#649), which saves only its log. POSIX sh (busybox ash).
#
# Every run: an explicit source (never the stick, never implied), stdin
# closed, a fresh time-stamped folder that is not on the source disk, and
# success only from the folder itself -- the files counted there after the
# run, not the tool's word. A tool's non-zero exit, or a destination that
# filled up, is "not complete" (rc 2), whatever was saved.

tools_carve_list() {
    cat <<'EOF'
scalpel|recover|חילוץ JPG/PDF/ZIP מדיסק|ro|disk:הדיסק לחילוץ|חילוץ לפי חתימה לסוגים נפוצים, להצלבה מול photorec.
foremost|recover|חילוץ קבצים לפי כותרות|ro|disk:הדיסק לחילוץ|חילוץ לפי כותרת/סיומת פנימית, כש-photorec החמיץ סוג.
extundelete|recover|שחזור קבצים מ-Linux|ro|part:מחיצת ext3/ext4|מחזיר קבצים שנמחקו מ-ext3/4, במחשב בנייה או שרת לינוקס.
magicrescue|recover|חילוץ נוסף להצלבה|ro|disk:הדיסק לחילוץ|כלי חילוץ נוסף (במיוחד JPEG) להשוואה מול התוצאות האחרות.
testdisk|recover|שחזור מחיצות וסקטור אתחול|rw|disk:הדיסק לחיפוש|מחזיר מחיצה או סקטור אתחול שאבדו, כשהדיסק "ריק" אבל הנתונים עדיין שם.
EOF
}

# The magicrescue recipes (JPEG, both magics) and the binary each one calls.
TOOLS_MR_RECIPES=${TOOLS_MR_RECIPES:-/usr/share/magicrescue/recipes}

_tc_means() { printf '\nמה זה אומר: %s\n' "$1"; }

_tc_count() {   # $1 = dir [, $2 = a name to leave out] -> the number of files that landed there, audit.txt aside
    # No folder = the tool created nothing = 0. A find that failed is not 0 (rc 1).
    [ -d "$1" ] || { echo 0; return 0; }
    _tcl=$(find "$1" -type f ! -name audit.txt ! -name "${2:-audit.txt}") || return 1
    printf '%s' "$_tcl" | grep -c . || :   # grep's 1 on no line is the answer 0
}

_tc_kb() { du -sk "$1" 2>/dev/null | awk '{ print $1 }'; }

_tc_scalpel_conf() {
    # Debian's /etc/scalpel/scalpel.conf has every type commented out, and
    # scalpel carves nothing without one. JPG, PDF and ZIP (the catalog's
    # title), the lines of that file's own examples.
    cat > "$1" <<'EOF'
	jpg	y	200000000	\xff\xd8\xff\xe0\x00\x10	\xff\xd9
	jpg	y	200000000	\xff\xd8\xff\xe1	\xff\xd9
	pdf	y	5000000	%PDF	%EOF\x0d	REVERSE
	pdf	y	5000000	%PDF	%EOF\x0a	REVERSE
	zip	y	10000000	PK\x03\x04	\x3c\xac
EOF
}

_tc_magicrescue() {
    # $1 = source, $2 = out dir. recoverjpeg first (self-contained), then
    # magicrescue with the JPEG recipes; a recipe whose program (jpegtran)
    # or file is not packed is said and the run is partial -- never skipped quietly.
    mkdir -p "$2/recoverjpeg" "$2/magicrescue" || return 2
    _tcrc=0
    printf '\n--- recoverjpeg ---\n'
    recoverjpeg -o "$2/recoverjpeg" "$1" </dev/null 2>&1 || { printf 'recoverjpeg נכשל (rc %s).\n' $?; _tcrc=2; }
    printf '\n--- magicrescue ---\n'
    _tcr=""
    for _tcx in jpeg-jfif jpeg-exif; do
        [ -f "$TOOLS_MR_RECIPES/$_tcx" ] && _tcr="$_tcr -r $TOOLS_MR_RECIPES/$_tcx"
    done
    if [ -z "$_tcr" ] || ! command -v jpegtran >/dev/null 2>&1; then
        printf 'magicrescue לא הורץ: המתכונים (%s) או jpegtran אינם ארוזים.\n' "$TOOLS_MR_RECIPES"
        return 2
    fi
    # shellcheck disable=SC2086 # _tcr is "-r <path>" pairs, split on purpose
    magicrescue -d "$2/magicrescue" $_tcr "$1" </dev/null 2>&1 || { printf 'magicrescue נכשל (rc %s).\n' $?; return 2; }
    return "$_tcrc"
}

# testdisk: what it may do, in one place. The words after the disk are the WHOLE of
# what this run asks of it -- find the partitions the disk lost (Analyse + Quick
# Search) and log them. There is no `write` here: which found partition goes back
# into the table, and as what, is the operator's choice (mockup 14 pages 10-11,
# steps 3-5), never a search's -- the write is its own form of the argument,
# /dev/X:gpt:START-SECTORS-CODE:..., handled by tooldest_table_write (#649,
# mockup 20), and sgdisk does it, never testdisk.
# MEASURED on testdisk 7.2 (Debian 13, 10/12, tests/fixtures/testdisk-7.2-2804/): the first word is the
# table type and testdisk does NOT guess it -- `partition_i386` for a DOS/MBR table (read: it listed the
# lost partition with its number and boot flag), `partition_none` for a disk with no table (read: it
# found the partition but could not number it). `partition_intel` and `intel` are "Syntax error in command
# line" with exit 0. `partition_gpt` is testdisk's own word for GPT but was NOT run on a real GPT disk yet.
TOOLS_TESTDISK_STEPS=${TOOLS_TESTDISK_STEPS:-analyse,search}
# A ceiling, because a curses tool whose stdin is /dev/null can wait forever (photorec's expert
# mode spun at 100% CPU until killed). 2 h is an ESTIMATE of a Quick Search of a big disk, not
# a measurement (#649: PR question): a run that hits it is "no result", never a shortened success.
TOOLS_TESTDISK_MAX_S=${TOOLS_TESTDISK_MAX_S:-7200}

_tc_td_table() {   # $1 = disk -> the first /cmd word for its table type; rc 2 = could not tell (nothing runs)
    command -v blkid >/dev/null 2>&1 || { printf 'לא נבדק: blkid חסר, ולכן אי אפשר לדעת את סוג טבלת המחיצות. testdisk לא הורץ.\n'; return 2; }
    _tctt=$(blkid -p -o value -s PTTYPE "$1" 2>/dev/null); _tctr=$?
    # blkid's 2 = it read the disk and found no table (a real answer); anything else that is not 0 is a failed look
    case "$_tctr:$_tctt" in
        0:dos) echo partition_i386 ;;
        0:gpt) echo partition_gpt ;;
        2:) echo partition_none ;;
        *) printf 'לא נבדק: סוג טבלת המחיצות של %s ("%s", blkid rc %s) אינו נתמך כאן. testdisk לא הורץ.\n' "$1" "$_tctt" "$_tctr"; return 2 ;;
    esac
}

_tc_td_found() {   # $1 = the log -> EVERY interface_write() listing (one per pass); rc 0 = some pass listed a partition, 4 = every pass listed none, 3 = no listing at all
    # testdisk runs the search twice and lists after each: the log has no "Results" section (measured). The
    # passes DISAGREE on real images (#5491, testdisk 7.2): the second search also finds a backup copy
    # (ext4 Backup_SB, NTFS "found using backup sector"), the copy collides with the partition, and the
    # second listing LOSES it or is empty ("No partition found") while the first listed it. So no pass is
    # chosen for the operator: identical passes print once, differing passes print ALL, labelled, under a
    # sentence that says they differ. "Found nothing" needs EVERY pass to say so (principle 5).
    awk '/^interface_write\(\)/ { n++; on = 1; next }
         /^(search_part\(\)|TestDisk exited normally)/ { on = 0 }
         on && $0 !~ /^[[:space:]]*$/ { s[n] = s[n] $0 "\n" }
         END {
             for (i = 1; i <= n; i++) {
                 if (s[i] != "") any = 1
                 if (s[i] != "" && s[i] !~ /^No partition found/) has = 1
                 if (s[i] != s[1]) differ = 1
             }
             if (!any) exit 3
             if (!differ) printf "%s", s[1]
             else {
                 print "הרשימות של testdisk שונות בין מעברי החיפוש (למשל עותק גיבוי שהתנגש במחיצה). מוצגות כולן; לא נבחרה אחת מהן:"
                 for (i = 1; i <= n; i++) printf "--- מעבר %d מתוך %d ---\n%s", i, n, (s[i] != "" ? s[i] : "(ריקה)\n")
             }
             exit has ? 0 : 4
         }' "$1"
}

_tc_testdisk() {
    # $1 = source disk, $2 = out dir (its log lands there: it writes testdisk.log
    # into the CURRENT folder, as photorec does). Reads the verdict from that
    # log, never from the exit code (testdisk 7.2 exits 0 on a syntax error). _tc_td_none=1: the log says it found nothing.
    _tc_td_none=0
    mkdir -p "$2" || return 2
    command -v capped_run >/dev/null 2>&1 || { printf 'לא נבדק: אין מגבלת זמן לריצה (capped_run); testdisk לא הורץ.\n'; return 2; }
    _tcw=$(_tc_td_table "$1") || { printf '%s\n' "$_tcw"; return 2; }
    # exec: the sh the ceiling kills IS testdisk, not its parent (a POSIX sh cannot kill a group)
    capped_run "$TOOLS_TESTDISK_MAX_S" /dev/null sh -c 'cd "$1" && TERM=${TERM:-linux}; export TERM; exec testdisk /log /cmd "$2" "$3"' sh "$2" "$1" "$_tcw,$TOOLS_TESTDISK_STEPS"; _tcp=$?
    [ "${CAPPED_TIMED_OUT:-0}" != 1 ] || { printf 'testdisk לא סיים תוך %s שניות ונעצר. אין תוצאה.\n' "$TOOLS_TESTDISK_MAX_S"; return 2; }
    _tclog="$2/testdisk.log"
    [ -f "$_tclog" ] || { printf 'testdisk לא הותיר יומן (rc %s) — אין ראיה שהחיפוש רץ.\n' "$_tcp"; return 2; }
    # grep's 1 = absent; an unreadable log (2) reads as absent too: the safe side, rc 2 below.
    if grep -q '^Syntax error' "$_tclog"; then
        printf 'testdisk דחה את שורת הפקודה (%s). לא נסרק דבר.\n' "$(grep '^Syntax error' "$_tclog" | head -n 1)"; return 2
    fi
    grep -q '^TestDisk exited normally' "$_tclog" || { printf 'testdisk לא סיים כראוי (rc %s; ביומן אין סיום תקין). אין תוצאה.\n' "$_tcp"; return 2; }
    grep -q '^search_part()' "$_tclog" || { printf 'testdisk: ביומן אין search_part() — אין ראיה שהחיפוש רץ.\n'; return 2; }
    _tcl=$(_tc_td_found "$_tclog"); _tcr=$?
    case "$_tcr" in 0|4) ;; *) printf 'testdisk: ביומן אין רשימה אחרי החיפוש (interface_write) — אין ראיה שהחיפוש הסתיים.\n'; return 2 ;; esac
    printf '%s\n' '--- מה שנמצא (מהיומן של testdisk) ---'
    printf '%s\n' "$_tcl" | head -n 80   # up to one listing per pass
    if [ "$_tcr" -eq 4 ]; then _tc_td_none=1; fi   # every pass said "No partition found", not only the last
    return "$_tcp"
}

_tc_testdisk_run() {
    case "$1" in /dev/*:*) tooldest_table_write "$1"; return $? ;; esac   # #649: /dev/X:gpt:START-SECTORS-CODE:... = write the chosen partitions (mockup 20)
    # $1 = the disk. Its own flow: the folder holds a log, not recovered files, so the
    # carvers' "N files counted" verdict does not apply.
    command -v testdisk >/dev/null 2>&1 || { printf 'לא נבדק: הכלי testdisk חסר.\n'; _tc_means 'הכלי לא הורץ; אין כאן תוצאה.'; return 2; }
    tooldest_source "$1" disk || { _tc_means 'הכלי לא הורץ; לא נקרא ולא נשמר דבר.'; return 2; }
    tooldest_prepare "testdisk/$(tooldest_stamp)" "$TOOLS_DEST_FULL_KB" || { _tc_means 'הכלי לא הורץ; לא נקרא ולא נשמר דבר.'; return 2; }
    printf 'מקור: %s · %s בתים. הכלי רק מחפש, ולא כותב לטבלת המחיצות.\n\n' "$TD_SRC" "$TD_SRC_BYTES"
    _tc_testdisk "$TD_SRC" "$TD_DIR/out"; _tcrc=$?
    if [ "$_tcrc" -ne 0 ]; then
        _tc_means 'החיפוש לא הסתיים, ולכן אין רשימת מחיצות. שום דבר לא נכתב לדיסק.'; return 2
    elif tooldest_filled; then
        _tc_means 'היעד התמלא; היומן חלקי.'; return 2
    elif [ "$_tc_td_none" = 1 ]; then
        _tc_means 'החיפוש הסתיים ולא נמצאה מחיצה. זה לא אומר שאין שם נתונים — כדאי להריץ את חילוץ הקבצים לפי חתימה.'; return 1
    fi
    _tc_means "החיפוש הסתיים, והרשימה שלמעלה היא מה ש-testdisk מצא. לא נכתב דבר לדיסק. החזרת מחיצה לטבלה היא החלטה של מפעיל ואינה חלק מהריצה הזו. היומן המלא: $TD_DIR/out/testdisk.log"
    return 0
}

_tc_carve() {
    # $1 = id, $2 = source, $3 = out dir (does not exist yet: scalpel and
    # foremost refuse a folder that is not empty).
    case "$1" in
        scalpel)
            _tcconf="$RUN_DIR/tool-scalpel.conf"; _tc_scalpel_conf "$_tcconf" || return 2
            scalpel -c "$_tcconf" -o "$3" "$2" </dev/null 2>&1 ;;
        foremost) foremost -t all -i "$2" -o "$3" </dev/null 2>&1 ;;
        extundelete)
            # -o: never the implied RECOVERED_FILES/ in the current folder. Its
            # stdout is not a terminal here, so a mounted partition is an error, not a question.
            mkdir -p "$3" || return 2
            extundelete --restore-all -o "$3" "$2" </dev/null 2>&1 ;;
        magicrescue) _tc_magicrescue "$2" "$3" ;;
    esac
}

tools_carve_run() {
    _id=${1:-}; _arg=${2:-}
    [ "$_id" != testdisk ] || { _tc_testdisk_run "$_arg"; return $?; }
    case "$_id" in
        scalpel|foremost|extundelete) _tcb=$_id; _tck=disk ;;
        magicrescue) _tcb="magicrescue recoverjpeg"; _tck=disk ;;
        *) return 4 ;;
    esac
    [ "$_id" != extundelete ] || _tck=part
    _out="${RUN_DIR:?}/tool-$_id.out"
    {
        for _tcn in $_tcb; do
            command -v "$_tcn" >/dev/null 2>&1 || { printf 'לא נבדק: הכלי %s חסר.\n' "$_tcn"; _tc_means 'הכלי לא הורץ; אין כאן תוצאה.'; return 2; }
        done
        tooldest_source "$_arg" "$_tck" || { _tc_means 'הכלי לא הורץ; לא נקרא ולא נשמר דבר.'; return 2; }
        tooldest_prepare "$_id/$(tooldest_stamp)" "$TOOLS_DEST_MIN_KB" || { _tc_means 'הכלי לא הורץ; לא נקרא ולא נשמר דבר.'; return 2; }
        _tcdir="$TD_DIR/out"
        printf 'מקור: %s · %s בתים. הכלי רק קורא ממנו.\n\n' "$TD_SRC" "$TD_SRC_BYTES"
        _tc_carve "$_id" "$TD_SRC" "$_tcdir"; _tcrc=$?
        _tcn=$(_tc_count "$_tcdir" audit.txt); case "$_tcn" in ''|*[!0-9]*) _tcn=-1 ;; esac
        _tckb=$(_tc_kb "$_tcdir"); case "$_tckb" in ''|*[!0-9]*) _tckb=0 ;; esac
        printf '\nנספרו ביעד: %s קבצים, ⁦%s KB⁩ (%s).\n' "$_tcn" "$_tckb" "$_tcdir"
        if [ "$_tcn" -lt 0 ]; then
            _tc_means 'לא ניתן היה לספור את מה שנשמר ביעד — אין ראיה שמשהו חולץ.'; return 2
        elif tooldest_filled; then
            _tc_means "היעד התמלא (או שתיקיית השחזור חרגה מהתקרה) והחילוץ חלקי. מה שנשמר ($_tcn קבצים) חלקי; לא בטוח שנסרק כל המקור."; return 2
        elif [ "$_tcrc" -ne 0 ]; then
            _tc_means "הכלי לא הסתיים כראוי (rc $_tcrc). מה שנשמר ($_tcn קבצים) חלקי בלבד."; return 2
        elif [ "$_tcn" -eq 0 ]; then
            _tc_means 'הסריקה הסתיימה ולא חולץ אף קובץ. זה לא אומר שאין שם קבצים — רק שהכלי הזה לא זיהה אותם; כדאי לנסות כלי חילוץ אחר.'; return 1
        fi
        _tc_means "חולצו $_tcn קבצים, והם ביעד שלמעלה. קובץ שחולץ אינו בהכרח שלם (ובחילוץ לפי חתימה גם שמו אינו המקורי) — כל קובץ צריך לפתוח ולבדוק. מהמקור לא נכתב דבר."
        return 0
    } > "$_out" 2>&1
}
