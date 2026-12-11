# smartgate.sh -- the SMART gate before writing (#652): the verdict per disk,
# disk_event, and the orange note. No question (#1732 red, #2042 orange; the
# question itself was removed in #2044). POSIX sh (busybox ash).
# נשען על smart.sh (smart_probe/smart_field -- הקריאה, הסיווג והמטמון), שנטען
# לפניו; פוצל ממנו ב-#1211 לפני קיר 300 השורות, בלי שינוי התנהגות.

smart_disk_label() {
    # $1 = disk name (sda). התווית שהמפעיל רואה על ה-TTY. שם ההתקן בקרנל
    # הוא סדר הגילוי ולא החריץ; ה-`port` הוא החריץ (#27), ולכן דיסק עם
    # port הוא "Disk N". בלי port (NVMe/USB/VM) — שם ההתקן, כי מספר שגוי
    # גרוע ממספר חסר (אותו כלל כמו `port` ב-hello). ה-TTY של הסוכן הוא
    # ASCII/אנגלית (הקונסולה הלינוקסית אינה מרנדרת RTL); הקונסולה
    # ה-web מציגה "דיסק N" מאותו port.
    _sl_p=$(disk_port "$1")
    case "$_sl_p" in
        ''|*[!0-9]*) printf '%s %s' "${2:-Disk}" "$1" ;;   # $2 = the word: 'דיסק' for the console prompt, default for the ASCII tty
        *)           printf '%s %s' "${2:-Disk}" "$_sl_p" ;;
    esac
}

smart_event_json() {
    # חוזה disk_event (interfaces.md סעיף 12): הסוכן מכריע מקומית, השרת
    # שומר לריבוט-החלפה ולצפיית #380. $1=session $2=disk $3=verdict
    # $4=reason $5=write.state $6=decision(''|replace|rescue|skip).
    _ej_dec="null"; [ -n "$6" ] && _ej_dec="\"$6\""
    _ej_port=$(disk_port "$2"); [ -n "$_ej_port" ] || _ej_port=null
    _ej_ser=$(disk_serial "$2")
    _ej_ser_j="null"; [ -n "$_ej_ser" ] && _ej_ser_j="\"$(json_escape "$_ej_ser")\""
    printf '{"session_id":"%s","mac":"%s","disk":"%s","port":%s,"serial":%s,"smart":{"verdict":"%s","reason":"%s","realloc":%s,"pending":%s,"uncorrectable":%s,"crc":%s,"attrs":%s},"write_state":"%s","decision":%s}' \
        "$1" "${MAC:-}" "$2" "$_ej_port" "$_ej_ser_j" \
        "$3" "$4" "$(smart_field "$2" 3)" "$(smart_field "$2" 4)" \
        "$(smart_field "$2" 5)" "$(smart_field "$2" 6)" "$(command -v smart_attrs_json >/dev/null 2>&1 && smart_attrs_json "$2" 1 || printf null)" "$5" "$_ej_dec"   # #1859: attrs
}

smart_send_event() {
    # שולח disk_event לשרת. best-effort כמו trace_step: אבחון שמפיל
    # שחזור הוא נזק. לעולם מחזיר 0, ומדווח אם לא נמסר.
    log "gap: smart_send_event $2 begin" >&2   # #3524: the stamps between confirmed and writing (stderr: this runs inside `$( )`)
    smart_event_json "$@" > "$RUN_DIR/disk_event.json" 2>/dev/null
    if http_post_json "$SERVER/api/v1/agent/disk-event" \
            "$RUN_DIR/disk_event.json" >/dev/null 2>&1; then
        log "gap: smart_send_event $2 end delivered" >&2
        return 0
    fi
    log "gap: smart_send_event $2 end not delivered" >&2
    # ‏#875: ל-stderr -- הפונקציה רצה בתוך smart_preflight, ש-smart_gate לוכד
    # ב-`$( )`; שורת יומן על stdout הייתה נכנסת לרשימת הדיסקים לכתיבה.
    log "disk_event for $2 was not delivered -- continuing" >&2
    return 0
}

smart_preflight() {
    # $1 = session id, $2.. = disks. השער לפני כתיבה: probe לכל דיסק,
    # disk_event לכל דיסק; fail (אדום) מדולג; warn/failed_last (כתום) נכתב
    # בלי שאלה עם הערה (#2042). מדפיס את רשימת הדיסקים שייכתבו בפועל.
    # ‏ok/unchecked לא נשאלים — unchecked נכתב, זה קריטי (עיקרון 5).
    _pf_ses="$1"; shift
    log "gap: disk_failures_refresh begin" >&2
    # #874: זיכרון השרת מה-hello האחרון; כשל = הקובץ הקודם. #3128 (B-HW-06): וכשל נאמר ביומן -- "אין כשלים" ו"לא נקרא" אינם אותו דבר.
    touch_begin; disk_failures_refresh && _pf_rc=0 || _pf_rc=$?; touch_end B-HW-06.failures "$_pf_rc"   # #3118: how long the read of the server's memory took, and its answer
    [ "$_pf_rc" = 0 ] || log "WARNING: disk_failures_refresh failed -- the server's failed-clone marks are from the previous read (or none)" >&2
    log "gap: disk_failures_refresh end" >&2
    # #1859/#2711: what rose since this serial's previous round -- compared with what is read NOW. A cloner
    # woken into a round sent its one hello before any probe (smart_attrs null: the cache is per boot), and the
    # server compares nothing it was not sent. Probe first, then one NON-joining hello (attended_hello: the beat
    # a running task sends -- a joining one mid-round marks the member lost, #1728 -- whose answer never touches
    # response.json), and read smart_learned from that answer. Not delivered = said (principle 5).
    for _pf_d in "$@"; do
        log "gap: smart_probe $_pf_d begin cache=$([ -f "$RUN_DIR/smart/$_pf_d.v" ] && echo hit || echo miss)" >&2
        smart_probe "$_pf_d" > /dev/null
        log "gap: smart_probe $_pf_d end" >&2
    done
    if command -v smart_learned_refresh > /dev/null 2>&1; then
        GAP_TRACE=1   # #3524: attended_hello says its two halves (build, POST) -- only here: the beat of a waiting screen would fill the log
        if command -v attended_hello > /dev/null 2>&1 && attended_hello "" >&2 &&
                smart_learned_refresh "$RUN_DIR/attended.resp"; then :
        else
            log "SMART: not compared with the previous round after the probe -- the hello did not go through; the boot answer stands" >&2
            touch_begin; smart_learned_refresh && _pf_rc=0 || _pf_rc=$?; touch_end B-HW-06.learned "$_pf_rc"   # #3118: the same, for the boot answer's comparison
            [ "$_pf_rc" = 0 ] || log "WARNING: smart_learned_refresh failed -- no comparison with the previous round was read (#3128)" >&2
        fi
        GAP_TRACE=; log "gap: attended_hello + smart_learned_refresh end" >&2
    fi
    _pf_write=""
    for _pf_d in "$@"; do
        # תיקיית היעד קיימת כבר מ-target_init; ה-mkdir הופך את השער לעצמאי --
        # target_set חייב תיקייה, וקפיאה על היעדרה תהיה כשל שקט (עיקרון 5).
        mkdir -p "$RUN_DIR/targets/$_pf_d"; rm -f "$RUN_DIR/targets/$_pf_d/smart_note" "$RUN_DIR/targets/$_pf_d/smart_note.done"   # #2042: this round's note only
        log "gap: smart_probe2 $_pf_d begin" >&2
        _pf_v=$(smart_probe "$_pf_d")
        _pf_r=$(smart_field "$_pf_d" 2)
        log "gap: smart_probe2 $_pf_d end $_pf_v" >&2
        # SMART תקול (‏fail) = **אדום**. נכשל בשיכפול הקודם (זיכרון השרת, ‏#874)
        # כש-SMART אינו fail = **כתום**, "נסה שוב". עצירה באמצע (הזרם לא הגיע, הסבב נעצר)
        # אינה צובעת -- השרת אינו מחזיר אותה (‏disk_failures.py).
        # ‏#1732 (נדב 18/10, אחרי התייעצות עם איש מקצוע) מחליף את ה"כתוב בכל
        # זאת" של #1580: אדום **לעולם אינו יעד** -- לא נשאל, לא ממתינים לו,
        # מדולג בגלוי. מותר רק כמקור (העתקה ממנו, קליטה, חילוץ).
        if [ "$_pf_v" != fail ] && _pf_c=$(disk_failure_cause "$_pf_d"); then
            # #2995: a write that ends done answers "failed the previous clone" -- what stays on a
            # done target is SMART's own warning, or nothing (smart_note_apply reads smart_note.done)
            if [ "$_pf_v" = warn ]; then smart_note_he warn "$_pf_r" "$_pf_d"; fi > "$RUN_DIR/targets/$_pf_d/smart_note.done"
            _pf_v=failed_last; _pf_r="$_pf_c"
        # #1859: what rose since this serial's previous round (the server compared) -- orange, asked
        elif { [ "$_pf_v" = ok ] || [ "$_pf_v" = warn ]; } && command -v smart_learned_reason >/dev/null 2>&1 &&
                _pf_l=$(smart_learned_reason "$_pf_d"); then
            _pf_v=warn; _pf_r="$_pf_l"
        fi
        case "$_pf_v" in
            ok|unchecked)
                smart_send_event "$_pf_ses" "$_pf_d" "$_pf_v" "$_pf_r" pending ""
                # #2168: what the server learned is orange on an unchecked disk too (ro unread, a
                # timeout...). The event stays `unchecked <reason>`, not warn: its counters were not
                # all read, and warn is a CRC baseline on the server (room_precheck.crc_baseline).
                if [ "$_pf_v" = unchecked ] && command -v smart_learned_reason >/dev/null 2>&1 &&
                        _pf_l=$(smart_learned_reason "$_pf_d"); then
                    smart_note_he warn "$_pf_l" > "$RUN_DIR/targets/$_pf_d/smart_note"
                    log "$(smart_disk_label "$_pf_d"): orange (unchecked $_pf_r, learned $_pf_l) -- written without asking (#2168)" >&2
                fi
                _pf_write="$_pf_write $_pf_d"
                ;;
            fail)
                target_set "$_pf_d" "skipped" "$(smart_red_he "$_pf_d")$([ "$_pf_r" = readonly ] || [ "$_pf_r" = f1_observed ] || printf ' (%s)' "$(smart_reason_he "$_pf_r")")"   # #1742; #1861: no raw word
                smart_send_event "$_pf_ses" "$_pf_d" "$_pf_v" "$_pf_r" skipped skip
                log "$(smart_disk_label "$_pf_d"): SMART failed ($_pf_r) -- never written (#1732), skipped" >&2
                ;;
            warn|failed_last)
                # #2042 (נדב 23/10): כתום נכתב **בלי שאלה** -- סבב, שחזור, משיכה והפצה ישירה. שאלה
                # על WD אחד (187=1682) עצרה גל שלם 113 ש'. אין הכרעת אדם: decision null. ההערה
                # הכתומה נשמרת כאן ונצמדת ליעד שהסתיים done (smart_note_apply) -- "הושלם עם אזהרה".
                smart_send_event "$_pf_ses" "$_pf_d" "$_pf_v" "$_pf_r" pending ""
                smart_note_he "$_pf_v" "$_pf_r" "$_pf_d" > "$RUN_DIR/targets/$_pf_d/smart_note"
                log "$(smart_disk_label "$_pf_d"): orange ($_pf_v $_pf_r) -- written without asking (#2042)" >&2
                _pf_write="$_pf_write $_pf_d"
                ;;
        esac
    done
    # רווח מוביל מוסר; מילה אחת או ריק חוזרים כמות שהם.
    echo $_pf_write
}

smart_note_he() {
    # $1 = verdict (warn|failed_last), $2 = reason, $3 = the disk (for the wear figure). #2042: the orange note of a disk written
    # without asking -- the reason in words (smart_reason_he: the knowledge table's), never the raw word.
    if [ "$1" = failed_last ]; then smart_why_he "$1" "$2"; return 0; fi
    _sn_w=""; [ "$2" != ssd_worn ] || _sn_w=$(smart_wear_pct "${3:-}" 2>/dev/null) || _sn_w=""   # #2948: $3 = the disk; the figure only when measured
    _sn_r=$(smart_reason_he "$2" "$_sn_w"); printf 'SMART: %s' "${_sn_r:-אזהרה}"
}

smart_note_apply() {
    # $@ = disks. #2042: a target that ended done and was orange before the write carries
    # its note in `error` -- "done with a warning" (#856/#943), after an earlier warning.
    # Not done (failed, cancelled) = its own reason stands. #2995: "failed the previous clone"
    # is not a warning on a disk written now -- its smart_note.done (SMART's own note, or empty) rides instead.
    for _na_d in "$@"; do
        _na_t="$RUN_DIR/targets/$_na_d"; _na_n="$_na_t/smart_note"
        [ ! -e "$_na_t/smart_note.done" ] || _na_n="$_na_t/smart_note.done"   # #2995: failed_last ends at done
        [ -s "$_na_n" ] && [ "$(cat "$_na_t/state" 2>/dev/null)" = "done" ] || continue
        _na_w=$(cat "$_na_n")
        [ -s "$_na_t/error" ] && _na_w="$(cat "$_na_t/error") | $_na_w"
        target_set "$_na_d" "done" "$_na_w"
    done
    return 0
}

smart_gate() {
    # $1 = session, $2.. = disks. השער השלם, כדי שמסלולי השחזור יישארו
    # קצרים: מריץ את ה-preflight, מדפיס את רשימת הדיסקים לכתיבה, ומחזיר
    #   0 = כתוב את הרשימה שהודפסה
    #   1 = לא נשאר מה לכתוב (הכול דולג)
    # ‏#2044: אין עוד "החלף" (rc 2) -- אין שאלה, ולכן אין מי שבוחר בו.
    _sg_ses="$1"; shift
    _sg_list=$(smart_preflight "$_sg_ses" "$@")
    [ -n "$_sg_list" ] || return 1
    echo "$_sg_list"
}
