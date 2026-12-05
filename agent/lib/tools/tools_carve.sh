# tools_carve.sh -- #2804: file recovery that writes what it finds to the
# destination (tooldest.sh): scalpel, foremost, extundelete, magicrescue +
# recoverjpeg, photorec; and testdisk's read-only partition search (#649), which
# saves only its log. POSIX sh (busybox ash).
#
# Every run: an explicit source (never the stick, never implied), stdin
# closed, a fresh time-stamped folder that is not on the source disk, and
# success only from the folder itself -- the files counted there after the
# run, not the tool's word. A tool's non-zero exit, or a destination that
# filled up, is "not complete" (rc 2), whatever was saved.

tools_carve_list() {
    cat <<'EOF'
photorec|recover|שחזור קבצים לפי חתימה|ro|disk:הדיסק לחילוץ|מחלץ קבצים מדיסק גולמי לפי סוג (תמונות, מסמכים), גם בלי מחיצה תקינה.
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

_tc_photorec() {
    # $1 = source, $2 = out dir. photorec 7.2 prints curses escapes to stdout
    # even with /cmd, writes photorec.log into the CURRENT folder, and exits 0
    # on a syntax error in the command line (it logs it and "exited normally";
    # measured 23/11, 7.2-0.1) -- so the verdict is read from that log: the
    # search must have started (a Pass line), reached the end ("exited
    # normally"), without a syntax error, and the log's file count must be
    # what is at the destination. No file types are chosen here: its own.
    mkdir -p "$2/files" || return 2
    (cd "$2" && photorec /log /d "$2/files/recup_dir" /cmd "$1" partition_none,wholespace,search \
        </dev/null >/dev/null 2>&1); _tcp=$?
    _tclog="$2/photorec.log"
    [ -f "$_tclog" ] || { printf 'photorec לא הותיר יומן (rc %s) — אין ראיה שהחיפוש רץ.\n' "$_tcp"; return 2; }
    # grep's 1 = absent. An unreadable log (2) reads as absent too: the safe side, rc 2 below.
    if grep -q '^Syntax error' "$_tclog"; then
        printf 'photorec דחה את שורת הפקודה (%s). לא נסרק דבר.\n' "$(grep '^Syntax error' "$_tclog" | head -n 1)"; return 2
    fi
    grep -q '^Pass [0-9]' "$_tclog" && grep -q '^PhotoRec exited normally' "$_tclog" ||
        { printf 'photorec לא סיים את החיפוש (rc %s; ביומן אין סיום תקין). מה שנשמר חלקי.\n' "$_tcp"; return 2; }
    _tct=$(sed -n -E 's/^Total: ([0-9]+) files? found.*/\1/p' "$_tclog")
    case "$_tct" in ''|*[!0-9]*) printf 'photorec: ביומן אין סיכום של מספר הקבצים. אין ראיה למה שנמצא.\n'; return 2 ;; esac
    _tcf=$(_tc_count "$2/files" report.xml) || _tcf=-1
    [ "$_tcf" = "$_tct" ] || { printf 'photorec דיווח %s קבצים ונספרו ביעד %s — לא מתאים.\n' "$_tct" "$_tcf"; return 2; }
    printf 'photorec סיים את החיפוש; היומן שלו: %s\n' "$_tclog"
    return "$_tcp"
}

# testdisk: what it may do, in one place. The words after the disk are the WHOLE of
# what this run asks of it -- find the partitions the disk lost (Analyse + Quick
# Search) and log them. There is no `write` here: which found partition goes back
# into the table, and as what, is the operator's choice (mockup 14 pages 10-11,
# steps 3-5), never a search's -- the write is its own form of the argument,
# /dev/X:gpt:START-SECTORS-CODE:..., handled by tooldest_table_write (#649,
# mockup 20), and sgdisk does it, never testdisk. NOT measured on the real binary (#649: no real
# testdisk was run when this was written) -- the words and the log lines read
# below are from its manual and source, which is why every check fails closed.
TOOLS_TESTDISK_CMD=${TOOLS_TESTDISK_CMD:-partition_none,analyse,search}
# A ceiling, because a curses tool whose stdin is /dev/null can wait forever (photorec's expert
# mode spun at 100% CPU until killed). 2 h is an ESTIMATE of a Quick Search of a big disk, not
# a measurement (#649: PR question): a run that hits it is "no result", never a shortened success.
TOOLS_TESTDISK_MAX_S=${TOOLS_TESTDISK_MAX_S:-7200}

_tc_testdisk() {
    # $1 = source disk, $2 = out dir (its log lands there: it writes testdisk.log
    # into the CURRENT folder, as photorec does). Reads the verdict from that
    # log, never from the exit code (photorec 7.2 exits 0 on a syntax error).
    mkdir -p "$2" || return 2
    command -v capped_run >/dev/null 2>&1 || { printf 'לא נבדק: אין מגבלת זמן לריצה (capped_run); testdisk לא הורץ.\n'; return 2; }
    # exec: the sh the ceiling kills IS testdisk, not its parent (a POSIX sh cannot kill a group)
    capped_run "$TOOLS_TESTDISK_MAX_S" /dev/null sh -c 'cd "$1" && TERM=${TERM:-linux}; export TERM; exec testdisk /log /cmd "$2" "$3"' sh "$2" "$1" "$TOOLS_TESTDISK_CMD"; _tcp=$?
    [ "${CAPPED_TIMED_OUT:-0}" != 1 ] || { printf 'testdisk לא סיים תוך %s שניות ונעצר. אין תוצאה.\n' "$TOOLS_TESTDISK_MAX_S"; return 2; }
    _tclog="$2/testdisk.log"
    [ -f "$_tclog" ] || { printf 'testdisk לא הותיר יומן (rc %s) — אין ראיה שהחיפוש רץ.\n' "$_tcp"; return 2; }
    # grep's 1 = absent; an unreadable log (2) reads as absent too: the safe side, rc 2 below.
    if grep -q '^Syntax error' "$_tclog"; then
        printf 'testdisk דחה את שורת הפקודה (%s). לא נסרק דבר.\n' "$(grep '^Syntax error' "$_tclog" | head -n 1)"; return 2
    fi
    grep -q '^TestDisk exited normally' "$_tclog" || { printf 'testdisk לא סיים כראוי (rc %s; ביומן אין סיום תקין). אין תוצאה.\n' "$_tcp"; return 2; }
    _tcl=$(grep -n '^Results' "$_tclog" | tail -n 1 | cut -d: -f1)
    case "$_tcl" in ''|*[!0-9]*) printf 'testdisk: ביומן אין סעיף Results — אין ראיה שהחיפוש הסתיים.\n'; return 2 ;; esac
    printf '%s\n' '--- מה שנמצא (מהיומן של testdisk) ---'
    sed -n "${_tcl},\$p" "$_tclog" | head -n 40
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
    elif grep -q '^No partition found' "$TD_DIR/out/testdisk.log"; then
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
        photorec) _tc_photorec "$2" "$3" ;;
    esac
}

tools_carve_run() {
    _id=${1:-}; _arg=${2:-}
    [ "$_id" != testdisk ] || { _tc_testdisk_run "$_arg"; return $?; }
    case "$_id" in
        scalpel|foremost|extundelete) _tcb=$_id; _tck=disk ;;
        magicrescue) _tcb="magicrescue recoverjpeg"; _tck=disk ;;
        photorec) _tcb=$_id; _tck=disk ;;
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
        _tcfiles=$_tcdir; _tcskip=audit.txt
        [ "$_id" != photorec ] || { _tcfiles="$_tcdir/files"; _tcskip=report.xml; }   # its log and report are not recovered files
        _tcn=$(_tc_count "$_tcfiles" "$_tcskip"); case "$_tcn" in ''|*[!0-9]*) _tcn=-1 ;; esac
        _tckb=$(_tc_kb "$_tcdir"); case "$_tckb" in ''|*[!0-9]*) _tckb=0 ;; esac
        printf '\nנספרו ביעד: %s קבצים, %s KB (%s).\n' "$_tcn" "$_tckb" "$_tcdir"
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
