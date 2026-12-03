# clonerwin.sh -- the speed a cloner's drawer shows is the room screen's: the bytes of the last window (#2980, item 3).
# POSIX sh (busybox ash). Sourced after clonergui.sh (guibridge.sh).
#
# Nadav 12/11: one round on two screens said 71 MB/s on the build machine ("10 השניות האחרונות", the room screen) and 67 MB/s on the
# cloner ("הקצב שנמדד בדיסק הזה"). Not the same number on purpose: the room's is the bytes of the last window of 10 s or more
# (server/agent/reports.py _stamp_window, RATE_WINDOW_S), and the cloner's was the average since the first sample its kiosk saw --
# which also counts the wait before the first byte and every pause since. Now both are the window's.
#
#   $GUI_DIR/win.<dev>   "<epoch of the window's start> <bytes then> <rate of the last closed window, bytes/s | nothing>"
#
# A window closes after CLONER_RATE_WINDOW_S (10, the server's constant: a test keeps the two equal) and its rate is kept until the next one
# closes; a counter that went back started over, and has no rate. Until the first window closes -- or when it moved no byte -- the rate stays the
# average (cloner_gui_avg), as before: this file only replaces a number it has measured. The end (_cg_eta) is the average's (#3270).
cloner_gui_window() {   # $1 = dev, $2 = bytes. Run after cloner_gui_avg (it sets _cg_now); replaces _cg_rate with the last closed window's
    _cw_t=; _cw_b=; _cw_r=
    [ -r "$GUI_DIR/win.$1" ] && read -r _cw_t _cw_b _cw_r < "$GUI_DIR/win.$1"
    case "$_cw_t:$_cw_b" in *[!0-9:]*|:*|*:) printf '%s %s\n' "$_cg_now" "$2" > "$GUI_DIR/win.$1"; return 0 ;; esac
    _cw_d=$((_cg_now - _cw_t))
    if [ "$_cw_d" -ge "${CLONER_RATE_WINDOW_S:-10}" ]; then
        _cw_r=; [ "$2" -gt "$_cw_b" ] && _cw_r=$((($2 - _cw_b) / _cw_d))
        printf '%s %s %s\n' "$_cg_now" "$2" "$_cw_r" > "$GUI_DIR/win.$1"
    fi
    case "$_cw_r" in ''|*[!0-9]*|0) ;; *) _cg_rate=$_cw_r ;; esac
    return 0
}
