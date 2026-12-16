# endorphan.sh -- a drawer the server's own restart failed does not hold the cloner (#4698). POSIX sh.
#
# #2024 holds a cloner on its results until "כבה" when a drawer has a problem: a disk that was bad, waiting to be
# replaced. A server that restarted mid-broadcast is not a bad disk (metal 03/12, run n1202-020): it failed every
# live drawer ("השרת סגר את הסבב", verdict.sh), the cloner sat on "ממתין ל'כבה'" and missed the wave 2 the server
# opened. The server says why it closed the round (#1928: the `reason` of its not_open answer, progress.sh writes it to
# session-closed.why); "השרת עלה מחדש" is that reason for a restart (server/agent/reports.py ORPHANED_REASON). Every other
# cause of a hold stays as it was: a drawer that failed for its own reason, no target named, an unreadable result.
# #5613 (bench 16/12): the same for a round the OPERATOR stopped ("המפעיל <user> עצר את הסבב", the same `reason`, reports.py
# _closed_reason): the drawers' "the server closed the round -- the write stopped" is the operator's own decision, not a bad
# disk, and the cloner stayed on "ממתין ל'כבה'" and did not join the next round until it was rebooted.

end_orphaned() {
    # 0 = the server said this round closed because it restarted, or because the operator stopped it (#5613).
    # An unreadable or missing reason is "no" -- it holds.
    case "$(head -n 1 "$RUN_DIR/session-closed.why" 2>/dev/null)" in
        *"השרת עלה מחדש"*) return 0 ;;
        "המפעיל "*" עצר את הסבב"*) return 0 ;;
    esac
    return 1
}

end_orphan_error() {
    # $1 = a target's error. 0 = it is the drawer's "the server closed the round" line, and the server restarted or the operator stopped.
    end_orphaned || return 1
    case "$1" in *"השרת סגר את הסבב"*) return 0 ;; esac
    return 1
}
