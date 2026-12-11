# rxstall.sh -- the link is up, the cloner sends, and nothing comes in (#3105). POSIX sh (busybox ash).
# Needs netprobe.sh (_np_iface, _np_have, SYSFS_ROOT, ETHTOOL) and netcache.sh (_np_mono).
#
# Metal 13/11 (cloner 2, e1000e, two cable pulls): the card sent ARP and took nothing in; only a power cycle brought it back. The
# hello never got through, so the machine told no one. The agent had no check of "link up, nothing arrives" -- cablelive.sh judges
# carrier_changes, and a counter that rose with the link back looks like a healthy network.
#
# Why this is decided HERE and not in the brain (#3663): a card that hears nothing cannot ask the server. The facts are the card's own
# counters, rx_packets and tx_packets of the NIC that has carrier, read after every hello that failed (the main loop, never a round,
# never a task -- the stream a card is carrying keeps rx_packets moving, so a reset can not land on a working stream).
#
# Declared only on positive evidence, both at once: we SENT (tx_packets rose since the window began) and nothing came IN
# (rx_packets did not move) for RXSTALL_S. A quiet network the cloner sends nothing into is not a verdict (nothing to hear), and
# neither is a missing carrier (that is the cable's). N = RXSTALL_S = 30 s: the hello loop gives up (die_local "server unreachable")
# after 30 failed hellos, 2 s apart -- at least 60 s -- so half of it. The number of the metal check (#3105 item 5), not a measured one:
# the stall was never reproduced (argus 17/11: 30/30 pulls fine).
#
# Two states, not one (principle 5): "the card hears nothing" is said for what it is -- an idle network with the server down looks
# the same from the counters. One reset per boot, `ethtool -r` (renegotiates the link: the address and the default route stay, which
# `ip link down/up` would lose); if rx moves after it, the log says the reset brought the card back.

RXSTALL_S="${RXSTALL_S:-30}"

# 0 = rx_packets and tx_packets read; sets _rx_if _rx_n _rx_t. 1 = no NIC with carrier (the cable's case) or a counter that cannot be read.
_rxs_read() {
    _rx_if=$(_np_iface) || return 1
    [ "$(cat "$SYSFS_ROOT/class/net/$_rx_if/carrier" 2>/dev/null)" = 1 ] || return 1   # _np_iface answers $IFACE without asking the carrier
    _rx_n=$(cat "$SYSFS_ROOT/class/net/$_rx_if/statistics/rx_packets" 2>/dev/null) || return 1
    _rx_t=$(cat "$SYSFS_ROOT/class/net/$_rx_if/statistics/tx_packets" 2>/dev/null) || return 1
    case "$_rx_n$_rx_t" in ''|*[!0-9]*) return 1 ;; esac
}

# After a hello that failed. Window = "$RUN_DIR/rxstall": rx tx uptime of its start.
rx_stall_check() {
    _rs_f="$RUN_DIR/rxstall"
    _rxs_read || { rm -f "$_rs_f" "$RUN_DIR/rxstall.said"; return 0; }   # no carrier, or counters that did not read: no verdict
    _rs_now=$(_np_mono) || return 0
    _rs_n=; _rs_t=; _rs_s=; [ ! -r "$_rs_f" ] || read -r _rs_n _rs_t _rs_s < "$_rs_f"
    case "$_rs_n$_rs_t$_rs_s" in ''|*[!0-9]*) _rs_n=; esac
    if [ -z "$_rs_n" ] || [ "$_rx_n" != "$_rs_n" ]; then
        if [ -e "$RUN_DIR/rxstall.said" ]; then
            rm -f "$RUN_DIR/rxstall.said"
            if [ -e "$RUN_DIR/rxstall.reset" ]; then log "rxstall: $_rx_if hears again after the reset (rx_packets $_rs_n -> $_rx_n)"
            else log "rxstall: $_rx_if hears again (rx_packets $_rs_n -> $_rx_n)"; fi
        fi
        echo "$_rx_n $_rx_t $_rs_now" > "$_rs_f"; return 0   # something came in (or the first sample): a new window
    fi
    [ "$_rx_t" -gt "$_rs_t" ] && [ $((_rs_now - _rs_s)) -ge "$RXSTALL_S" ] || return 0   # sent nothing = nothing to answer; not yet N
    [ -e "$RUN_DIR/rxstall.said" ] && return 0
    echo "$((_rs_now - _rs_s))" > "$RUN_DIR/rxstall.said"
    log "rxstall: $_rx_if has link, sent $((_rx_t - _rs_t)) packets and took nothing in for $((_rs_now - _rs_s)) s (rx_packets stays $_rx_n) -- the card is stuck, or the network is silent"
    _rxs_reset "$_rx_if"
    echo "$_rx_n $_rx_t $_rs_now" > "$_rs_f"   # the next window judges the card after the reset
}

# One reset per boot, only after the evidence above. Its result is in the log either way.
_rxs_reset() {
    [ ! -e "$RUN_DIR/rxstall.reset" ] || { log "rxstall: the card was reset once already this boot -- the state stays shown"; return 0; }
    : > "$RUN_DIR/rxstall.reset"
    _np_have "$ETHTOOL" || { log "rxstall: no ethtool -- the card is not reset"; return 0; }
    if "$ETHTOOL" -r "$1" >/dev/null 2>&1; then log "rxstall: $1 link renegotiated (ethtool -r) -- if rx_packets moves the card is back"
    else log "rxstall: ethtool -r $1 failed -- the card stays as it is"; fi
}

# die_local's reason: the plain one, or the card's when it was declared and rx has not moved since.
rx_stall_reason() {
    if [ -e "$RUN_DIR/rxstall.said" ]; then printf 'server unreachable -- NIC not receiving'; else printf 'server unreachable'; fi
}
