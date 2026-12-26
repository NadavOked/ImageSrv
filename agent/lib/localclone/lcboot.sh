# lcboot.sh -- #5228: lc_boot_choice, moved out of localclone.sh (300-line wall) with no change. POSIX sh (busybox ash).

lc_boot_choice() {
    # Sets LC_CHOICE (server|local|pull). The countdown is the agent's: the GUI
    # only draws the deadline written here, so a frozen screen cannot hold
    # the machine -- it is the server when the time is up.
    LC_CHOICE=server
    rm -f "$LC/boot.decision"
    if [ "${LC_PAUSED:-0}" != 0 ]; then echo "0|$LC_PAUSED" > "$LC/boot"
    else _bc_dl=0; _bc_w0=$(date +%s); echo "0|0" > "$LC/boot"; fi   # 0: counted from its first frame (lc_boot_due)
    echo boot > "$LC/screen"
    log "local clone: boot choice offered -- the ${LC_BOOT_S}s count starts with its first frame on the screen"
    attended_start "Local clone screen: from the server, or a local clone"; lc_quiet_reset
    while :; do
        if command -v watchdog_beat >/dev/null 2>&1; then watchdog_beat; fi
        lc_gui_alive || { log "local clone: the GUI is gone -- from the server"; return 0; }
        lc_power_check
        if lc_round_calls; then log "local clone: a round is open for this machine -- from the server"; return 0; fi   # #1560
        _bc_d=""; [ -f "$LC/boot.decision" ] && { _bc_d=$(cat "$LC/boot.decision"); rm -f "$LC/boot.decision"; }
        case "$_bc_d" in
            server) log "local clone: 'from the server' chosen"; return 0 ;;
            local) [ "$(cat "$LC/boot.local" 2>/dev/null)" = 1 ] || { log "local clone: 'local clone' refused -- one disk"; continue; }
                   log "local clone: 'local clone' chosen"; LC_CHOICE=local; return 0 ;;
            pull) log "local clone: 'restore an image from the server' chosen"; LC_CHOICE=pull; return 0 ;;
            pause) [ "$LC_PAUSED" = 1 ] || log "local clone: touched -- the countdown stops"
                   LC_PAUSED=1; echo "0|1" > "$LC/boot"; lc_quiet_reset ;;
        esac
        if [ "$LC_PAUSED" = 0 ] && lc_boot_due; then
            log "local clone: no touch for ${LC_BOOT_S}s -- from the server"; return 0
        fi
        if [ "$LC_PAUSED" != 0 ] && lc_quiet_over; then
            log "local clone: no touch for ${_lq_max}s on the paused choice -- from the server"; return 0
        fi
        lc_boot_nap
    done
}
