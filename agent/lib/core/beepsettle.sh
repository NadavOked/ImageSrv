# beepsettle.sh -- the end tune's outcome is in the final report (#2993). POSIX sh (busybox ash).
#
# The end tune is asked before the final report (round_beep / round_beep_result), and plays in the background. The report
# used to leave with "requested" and nothing more, so the server's one journal row of the round (`round_beeps`, server/agent/
# beeps.py) said "asked, outcome not known" -- also when the machine has no speaker (the build machine of 12/11), where the
# machine knew within milliseconds. beep_settle waits, at most BEEP_SETTLE_S, until every tune asked has its outcome line
# (played / unheard:<why>) in $RUN_DIR/beeps, which is what the report carries. A tune that has no outcome by then is
# reported as asked -- never as heard (principle 5) -- and the log says so.

BEEP_SETTLE_S="${BEEP_SETTLE_S:-3}"

beep_open() {   # -> how many of the tunes noted have no outcome yet: a number, 0 = none; nothing printed = the notes were not read
    awk -F'|' '$3 == "requested" { o++ } $3 != "requested" && $3 != "" { o-- } END { print o + 0 }' "$RUN_DIR/beeps" 2>/dev/null
}

beep_settle() {
    [ -s "$RUN_DIR/beeps" ] || return 0
    _bs_end=$(( $(date +%s) + BEEP_SETTLE_S ))
    while :; do
        _bs_open=$(beep_open)
        case "$_bs_open" in ''|*[!0-9]*|0) return 0 ;; esac   # none open, or not readable: nothing to wait for (a negative count has a '-')
        [ "$(date +%s)" -lt "$_bs_end" ] || { log "beep: no outcome for $_bs_open tune(s) after $BEEP_SETTLE_S s -- the report says them as asked"; return 0; }
        sleep 0.2 2>/dev/null || sleep 1
    done
}
