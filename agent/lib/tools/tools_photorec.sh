# tools_photorec.sh -- #2804: photorec, the wizard of mockup 14 page 11. POSIX
# sh (busybox ash). A domain module of the toolbox (tools.sh), split out of
# tools_carve.sh: it is the one tool with a wizard, so it has its own file.
#
# The argument. A bare "/dev/sda" is the old one-button run (a whole disk,
# photorec's own file types). The wizard sends six ':'-fields, all from closed
# vocabularies (tools_gui_run lets through only A-Za-z0-9_./:@-):
#   <dev>:<fs>:<scope>:<families>:<options>:<mode>
#   dev       /dev/<disk> or /dev/<partition>
#   fs        ext (ext2/3/4) | other
#   scope     all | free (free space only -- needs a filesystem photorec reads)
#   families  - joined: img office pdf txt arch video audio exe rest
#   options   - joined: paranoid brute keep lowmem | none
#   mode      new | resume-<stamp of the earlier folder>
# Measured on the real photorec 7.2-0.1 (tr2, 23/11), not read from a manual:
#   * `/cmd <dev> partition_none,options,<..>,fileopt,everything,..,<wholespace|
#     freespace>,search` is the grammar; `partition_<n>` and `resume` are
#     "Syntax error" (exit 0, logged -- the verdict is read from the log);
#   * `options,expert` never returns (100% CPU until killed): not offered;
#   * a second run in the same folder starts again at Pass 0 -- photorec has no
#     scripted resume -- so "continue" re-scans into the SAME folder, keeping
#     what was saved (new recup_dir.N), and says so;
#   * the log has no percentage: progress shows the pass and the files found.

tools_photorec_list() {
    cat <<'EOF'
photorec|recover|שחזור קבצים לפי חתימה|ro|disk:הדיסק לחילוץ|מחלץ קבצים מדיסק גולמי לפי סוג (תמונות, מסמכים), גם בלי מחיצה תקינה.
EOF
}

# The families of the wizard's third step -> photorec's own file-type names
# (each accepted by `fileopt,everything,disable,<name>,enable`, 23/11; cr2 nef
# dng arw heic docx xlsx pptx wav mp4 avi are not names: docx/xlsx/pptx come out
# of `zip`, the old doc/xls/ppt of `doc`, wav/avi of `riff`, mp4 of `mov`).
_pr_fam() {
    case "$1" in
        img)    echo 'jpg png gif bmp tif psd raf orf ico' ;;
        office) echo 'doc zip' ;;
        pdf)    echo 'pdf' ;;
        txt)    echo 'txt' ;;
        arch)   echo 'zip rar 7z' ;;
        video)  echo 'mov riff mkv mpg flv' ;;
        audio)  echo 'mp3 riff flac ogg' ;;
        exe)    echo 'exe' ;;
        *) return 1 ;;
    esac
}

_pr_fileopt() {   # $1 = the families, '-' joined -> photorec's fileopt words (stdout)
    # Without "rest": everything off, the chosen families' types on. With it:
    # everything on, the types of the families NOT chosen off -- except a type
    # a chosen family also owns (zip is Office's and the archives').
    _prkeep=" "
    for _prf in img office pdf txt arch video audio exe; do
        case "-$1-" in *"-$_prf-"*) for _prt in $(_pr_fam "$_prf"); do case "$_prkeep" in *" $_prt "*) ;; *) _prkeep="$_prkeep$_prt " ;; esac; done ;; esac
    done
    _prl=""
    case "-$1-" in
        *-rest-*)
            _prb=enable; _prseen=" "
            for _prf in img office pdf txt arch video audio exe; do
                for _prt in $(_pr_fam "$_prf"); do
                    case "$_prkeep$_prseen" in *" $_prt "*) continue ;; esac
                    _prseen="$_prseen$_prt "; _prl="$_prl,$_prt,disable"
                done
            done ;;
        *) _prb=disable; for _prt in $_prkeep; do _prl="$_prl,$_prt,enable"; done ;;
    esac
    printf 'fileopt,everything,%s%s' "$_prb" "$_prl"
}

_pr_parse() {
    # $1 = the argument -> PR_SRC PR_FS PR_SCOPE PR_FAMS PR_OPTS PR_MODE PR_KIND.
    # rc 2 + a Hebrew line = refused (nothing runs).
    PR_FS=other; PR_SCOPE=all; PR_FAMS=""; PR_OPTS=none; PR_MODE=new; PR_KIND=disk
    case "$1" in
        *:*) ;;
        *) PR_SRC=$1; return 0 ;;
    esac
    PR_KIND=any
    IFS=: read -r PR_SRC PR_FS PR_SCOPE PR_FAMS PR_OPTS PR_MODE _prx <<EOF
$1
EOF
    [ -z "${_prx:-}" ] || { printf 'סירוב: בקשת השחזור כוללת שדות מיותרים.\n'; return 2; }
    case "$PR_FS" in ext|other) ;; *) printf 'סירוב: סוג מערכת הקבצים "%s" אינו מוכר.\n' "$PR_FS"; return 2 ;; esac
    case "$PR_SCOPE" in all|free) ;; *) printf 'סירוב: "%s" אינו מקום חיפוש מוכר.\n' "$PR_SCOPE"; return 2 ;; esac
    [ -n "$PR_FAMS" ] || { printf 'סירוב: לא נבחר אף סוג קבצים.\n'; return 2; }
    for _prf in $(printf '%s' "$PR_FAMS" | tr '-' ' '); do
        case "$_prf" in rest) ;; *) _pr_fam "$_prf" >/dev/null || { printf 'סירוב: משפחת הקבצים "%s" אינה מוכרת.\n' "$_prf"; return 2; } ;; esac
    done
    for _pro in $(printf '%s' "$PR_OPTS" | tr '-' ' '); do
        case "$_pro" in none|paranoid|brute|keep|lowmem) ;; *) printf 'סירוב: האפשרות "%s" אינה מוכרת.\n' "$_pro"; return 2 ;; esac
    done
    case "$PR_MODE" in new) ;; resume-[0-9]*) case "${PR_MODE#resume-}" in *[!0-9_-]*) PR_MODE=bad ;; esac ;; *) PR_MODE=bad ;; esac
    [ "$PR_MODE" != bad ] || { printf 'סירוב: אופן ההרצה (המשך או התחלה מחדש) אינו ברור.\n'; return 2; }
}

_pr_options() {   # PR_OPTS PR_FS -> the `options,..` words
    _prw=options
    case "-$PR_OPTS-" in *-brute-*) _prw="$_prw,paranoid_bf" ;; *-paranoid-*) _prw="$_prw,paranoid" ;; *) _prw="$_prw,paranoid_no" ;; esac
    case "-$PR_OPTS-" in *-keep-*) _prw="$_prw,keep_corrupted_file" ;; *) _prw="$_prw,keep_corrupted_file_no" ;; esac
    case "-$PR_OPTS-" in *-lowmem-*) _prw="$_prw,lowmem" ;; esac
    [ "$PR_FS" != ext ] || _prw="$_prw,mode_ext2"
    printf '%s' "$_prw"
}

_pr_free_ok() {   # "free space only" needs a filesystem photorec reads (ext, FAT, NTFS): read by blkid, not assumed
    _prt=$(blkid -s TYPE -o value "$PR_SRC" 2>/dev/null) || _prt=""
    case "$_prt" in ntfs|vfat|ext2|ext3|ext4) return 0 ;; esac
    printf 'סירוב: אי אפשר לחפש רק בשטח הפנוי ב-%s (%s). בחרו "בכל המחיצה".\n' "$PR_SRC" "${_prt:-מערכת הקבצים לא זוהתה}"
    return 2
}

# --- progress and stop (the GUI polls $GUI_DIR/tool-progress; "tool-stop" touches photorec.stop) ---

_pr_by_type() {   # $1 = folder -> "jpg:12,png:3" and the total on the next call's stdout is not needed: awk prints both
    find "$1/files" -type f ! -name report.xml 2>/dev/null | sed -n 's/.*\.\([A-Za-z0-9]\{1,8\}\)$/\1/p' | sort | uniq -c |
        awk '{ t += $1; s = s (NR > 1 ? "," : "") $2 ":" $1 } END { print t + 0 "|" s }'
}

_pr_watch() {   # one look per tick. $1 = out folder, $2 = photorec's pid, $3 = the tick number
    if [ -f "$RUN_DIR/photorec.stop" ]; then kill "$2" 2>/dev/null; return 0; fi
    if [ $(($3 % 2)) -eq 1 ] && [ -n "${GUI_DIR:-}" ] && [ -d "$GUI_DIR" ]; then
        _prp=$(sed -n -E 's/^Pass ([0-9]+) .*/\1/p' "$1/photorec.log" 2>/dev/null | tail -n 1)
        printf '%s|%s\n' "$_prp" "$(_pr_by_type "$1")" > "$GUI_DIR/tool-progress.next" &&
            mv "$GUI_DIR/tool-progress.next" "$GUI_DIR/tool-progress"
    fi
    return 0
}

_pr_beat() {   # $1 = out folder, $2 = photorec's pid -> a number that moves while it lives: bytes it has read + bytes of its log
    # photorec has no percentage and a quiet pass finds nothing for hours, but a live scan READS the source
    # (rchar of /proc/<pid>/io). A process that reads nothing and writes no log line is the one that hung.
    _pxr=$(sed -n 's/^rchar: //p' "/proc/$2/io" 2>/dev/null); case "$_pxr" in ''|*[!0-9]*) _pxr=0 ;; esac
    _pxl=$(wc -c 2>/dev/null < "$1/photorec.log"); case "$_pxl" in ''|*[!0-9]*) _pxl=0 ;; esac
    echo $((_pxr + _pxl))
}

tools_gui_stop() { : > "$RUN_DIR/photorec.stop"; }

tools_photorec_prev() {
    # $GUI_DIR/photorec-prev: the newest run that did not finish (wizard.args
    # there, wizard.done not): stamp|<the arg it ran with>|<files so far>.
    # No file = none, or this machine has no destination to look in.
    rm -f "$GUI_DIR/photorec-prev" "$GUI_DIR/photorec-dest" || return 1
    tooldest_root || return 0
    # photorec-dest: where|folder|free -- the wizard's "where will it go" screen, before anything runs
    _prkb=$(tooldest_free_kb "${TD_ROOT%/*}") || _prkb=""
    if [ -n "$_prkb" ]; then
        if [ "$_prkb" -ge 1048576 ]; then _prfree="$((_prkb / 1048576)) GB"; else _prfree="$((_prkb / 1024)) MB"; fi
        printf '%s|%s|%s\n' "$TD_WHERE" "$TD_ROOT/photorec/" "$_prfree" > "$GUI_DIR/photorec-dest.next" &&
            mv "$GUI_DIR/photorec-dest.next" "$GUI_DIR/photorec-dest"
    fi
    _prd=""
    for _pri in "$TD_ROOT"/photorec/*/out; do
        [ -f "$_pri/wizard.args" ] && [ ! -f "$_pri/wizard.done" ] && _prd=$_pri
    done
    [ -n "$_prd" ] || return 0
    _prs=${_prd%/out}; _prs=${_prs##*/}
    _prn=$(_pr_by_type "$_prd"); _prn=${_prn%%|*}
    printf '%s|%s|%s\n' "$_prs" "$(cat "$_prd/wizard.args")" "$_prn" > "$GUI_DIR/photorec-prev"
}

# --- the run -------------------------------------------------------------------------------------

_pr_verdict() {   # $1 = out dir, $2 = photorec's exit code, $3 = files that were already there -> rc
    _prlog="$1/photorec.log"
    [ -f "$_prlog" ] || { printf 'photorec לא הותיר יומן (rc %s) — אין ראיה שהחיפוש רץ.\n' "$2"; return 2; }
    if grep -q '^Syntax error' "$_prlog"; then
        printf 'photorec דחה את שורת הפקודה (%s). לא נסרק דבר.\n' "$(grep '^Syntax error' "$_prlog" | head -n 1)"; return 2
    fi
    if [ -f "$RUN_DIR/photorec.stop" ]; then
        printf 'השחזור נעצר על ידי המפעיל. מה שנמצא עד אז נשמר, ולא נסרק כל המקור.\n'; return 2
    fi
    grep -q '^Pass [0-9]' "$_prlog" && grep -q '^PhotoRec exited normally' "$_prlog" ||
        { printf 'photorec לא סיים את החיפוש (rc %s; ביומן אין סיום תקין). מה שנשמר חלקי.\n' "$2"; return 2; }
    # brute force (and ext2 mode) run extra passes, each ending in a cumulative "Total:" line (measured 23/11): the last one counts
    _prt=$(sed -n -E 's/^Total: ([0-9]+) files? found.*/\1/p' "$_prlog" | tail -n 1)
    case "$_prt" in ''|*[!0-9]*) printf 'photorec: ביומן אין סיכום של מספר הקבצים. אין ראיה למה שנמצא.\n'; return 2 ;; esac
    _prf=$(_tc_count "$1/files" report.xml) || _prf=-1
    [ "$_prf" -ge 0 ] && [ $((_prf - $3)) = "$_prt" ] ||
        { printf 'photorec דיווח %s קבצים ונספרו ביעד %s — לא מתאים.\n' "$_prt" "$((_prf - $3))"; return 2; }
    printf 'photorec סיים את החיפוש; היומן שלו: %s\n' "$_prlog"
    return "$2"
}

_pr_exec() {   # $1 = out dir, $2 = the /cmd string; photorec runs in $1 (its log lands there, not in RAM)
    ( bg_detach_fds; cd "$1" && exec photorec /log /d "$1/files/recup_dir" /cmd "$TD_SRC" "$2" </dev/null >/dev/null 2>&1) &
    _prpid=$!
    _pxtk=0; _pxseen=""; _pxmove=$(date +%s); _pxstuck=0
    # a long run is welcome while it moves; WAIT_TOOL_STALL_S (waits.sh) is for a process that went silent
    while kill -0 "$_prpid" 2>/dev/null; do
        _pr_watch "$1" "$_prpid" "$_pxtk"
        _pxnow=$(_pr_beat "$1" "$_prpid")
        if [ "$_pxnow" != "$_pxseen" ]; then _pxseen=$_pxnow; _pxmove=$(date +%s)
        elif [ $(($(date +%s) - _pxmove)) -ge "$WAIT_TOOL_STALL_S" ]; then
            log "פג הזמן: photorec -- $WAIT_TOOL_STALL_S שניות בלי התקדמות (לא נקרא בייט ולא נכתבה שורה ביומן) -- נהרג"
            printf 'photorec שתק %s שניות (לא קרא מהמקור ולא כתב ליומן) ונהרג. מה שנשמר עד אז נשאר.\n' "$WAIT_TOOL_STALL_S"
            kill -9 "$_prpid" 2>/dev/null; _pxstuck=1; break
        fi
        _nap "$_prpid"; _pxtk=$((_pxtk + 1))
    done
    # after a kill no wait: a process stuck in the kernel (state D) survives kill -9, and waiting for it is the hang this ends
    if [ "$_pxstuck" = 1 ]; then _prrc=$WAIT_TIMED_OUT
    else wait "$_prpid"; _prrc=$?   # wait-bounded: after-kill-0-gone
    fi
    rm -f "${GUI_DIR:-/nonexistent}/tool-progress"
    return "$_prrc"
}

tools_photorec_run() {
    _id=${1:-}; _arg=${2:-}
    [ "$_id" = photorec ] || return 4
    _out="${RUN_DIR:?}/tool-photorec.out"
    {
        command -v photorec >/dev/null 2>&1 || { printf 'לא נבדק: הכלי photorec חסר.\n'; _tc_means 'הכלי לא הורץ; אין כאן תוצאה.'; return 2; }
        _pr_parse "$_arg" && tooldest_source "$PR_SRC" "$PR_KIND" || { _tc_means 'הכלי לא הורץ; לא נקרא ולא נשמר דבר.'; return 2; }
        [ "$PR_SCOPE" != free ] || _pr_free_ok || { _tc_means 'הכלי לא הורץ; לא נקרא ולא נשמר דבר.'; return 2; }
        case "$PR_MODE" in
            resume-*) _prstamp=${PR_MODE#resume-}
                tooldest_root || { printf 'סירוב: %s.\n' "$TD_WHY"; _tc_means 'הכלי לא הורץ; לא נקרא ולא נשמר דבר.'; return 2; }
                _prold="$TD_ROOT/photorec/$_prstamp/out"
                { [ -f "$_prold/wizard.args" ] && [ ! -f "$_prold/wizard.done" ] && [ "$(cut -d: -f1 "$_prold/wizard.args")" = "$PR_SRC" ]; } ||
                    { printf 'סירוב: אין שחזור קודם של %s שלא הסתיים בתיקייה %s.\n' "$PR_SRC" "$_prstamp"; _tc_means 'הכלי לא הורץ; לא נקרא ולא נשמר דבר.'; return 2; } ;;
            *) _prstamp=$(tooldest_stamp) ;;
        esac
        tooldest_prepare "photorec/$_prstamp" "$TOOLS_DEST_MIN_KB" || { _tc_means 'הכלי לא הורץ; לא נקרא ולא נשמר דבר.'; return 2; }
        _prdir="$TD_DIR/out"; mkdir -p "$_prdir/files" || return 2
        printf 'מקור: %s · %s בתים. הכלי רק קורא ממנו.\n\n' "$TD_SRC" "$TD_SRC_BYTES"
        _prbefore=0
        case "$PR_MODE" in resume-*)
            _prbefore=$(_tc_count "$_prdir/files" report.xml) || _prbefore=-1
            [ "$_prbefore" -ge 0 ] || { printf 'סירוב: לא ניתן לספור מה שכבר נשמר בתיקייה.\n'; return 2; }
            _prk=1; while [ -f "$_prdir/photorec.log.$_prk" ]; do _prk=$((_prk + 1)); done
            [ ! -f "$_prdir/photorec.log" ] || mv "$_prdir/photorec.log" "$_prdir/photorec.log.$_prk" || return 2
            printf 'ממשיך באותה תיקייה: photorec סורק שוב מההתחלה, ו-%s הקבצים שכבר נשמרו נשארים.\n' "$_prbefore" ;;
        esac
        printf '%s\n' "$_arg" | sed 's/:resume-[0-9_-]*$/:new/' > "$_prdir/wizard.args"; rm -f "$_prdir/wizard.done" "$RUN_DIR/photorec.stop"
        if [ "$PR_KIND" = disk ]; then _prcmd="partition_none,wholespace,search"      # the old one-button run: photorec's own types
        else
            [ "$PR_SCOPE" = free ] && _prsp=freespace || _prsp=wholespace
            _prcmd="partition_none,$(_pr_options),$(_pr_fileopt "$PR_FAMS"),$_prsp,search"
        fi
        _prt0=$(date +%s); _pr_exec "$_prdir" "$_prcmd"; _prrc=$?
        _prmsg=$(_pr_verdict "$_prdir" "$_prrc" "$_prbefore"); _prvr=$?
        printf '%s\n' "$_prmsg"
        _prn=$(_tc_count "$_prdir/files" report.xml); case "$_prn" in ''|*[!0-9]*) _prn=-1 ;; esac
        [ "$_prvr" -ne 0 ] || : > "$_prdir/wizard.done"   # only a search that reached its end is "finished": a stopped or cut one is offered for resuming
        printf '\nנספרו ביעד: %s קבצים, ⁦%s KB⁩ (%s).\n' "$_prn" "$(_tc_kb "$_prdir")" "$_prdir"
        _prty=$(_pr_by_type "$_prdir"); [ -z "${_prty#*|}" ] || printf 'לפי סוג: %s\n' "$(printf '%s' "${_prty#*|}" | sed 's/:/ /g; s/,/ · /g')"
        _prfd=$(cd "$_prdir/files" 2>/dev/null && ls -d recup_dir.* 2>/dev/null) || _prfd=""
        if [ -n "$_prfd" ]; then   # the folders photorec opened, for the result screen
            _prf1=$(printf '%s\n' "$_prfd" | head -n 1); _prf2=$(printf '%s\n' "$_prfd" | tail -n 1)
            if [ "$_prf1" = "$_prf2" ]; then printf 'תיקיות: %s\n' "$_prf1"; else printf 'תיקיות: %s … %s\n' "$_prf1" "$_prf2"; fi
        fi
        printf 'משך: %s שניות\n' $(($(date +%s) - _prt0))
        if [ "$_prn" -lt 0 ]; then _tc_means 'לא ניתן היה לספור את מה שנשמר ביעד — אין ראיה שמשהו חולץ.'; return 2
        elif tooldest_filled; then _tc_means "היעד התמלא (או שתיקיית השחזור חרגה מהתקרה) והחילוץ חלקי. מה שנשמר ($_prn קבצים) חלקי; לא בטוח שנסרק כל המקור."; return 2
        elif [ "$_prvr" -ne 0 ]; then _tc_means "החילוץ לא הסתיים כראוי. מה שנשמר ($_prn קבצים) חלקי בלבד."; return 2
        elif [ "$((_prn - _prbefore))" -eq 0 ]; then
            _tc_means 'הסריקה הסתיימה ולא חולץ אף קובץ. זה לא אומר שאין שם קבצים — רק שהכלי הזה לא זיהה אותם; כדאי לנסות כלי חילוץ אחר.'; return 1
        fi
        _tc_means "חולצו $_prn קבצים, והם ביעד שלמעלה. קובץ שחולץ אינו בהכרח שלם (ובחילוץ לפי חתימה גם שמו אינו המקורי) — כל קובץ צריך לפתוח ולבדוק. מהמקור לא נכתב דבר."
        return 0
    } > "$_out" 2>&1
}
