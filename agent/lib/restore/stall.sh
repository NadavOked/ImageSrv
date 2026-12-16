# stall.sh -- a drawer whose bytes stopped is said within seconds (#2988).
# POSIX sh (busybox ash).
#
# Nadav 12/11: a pulled disk and a pulled network cable both left the drawer on
# "כותב" with its last speed for ~30 s, and only then came the failure. The
# waits themselves are right (the kernel's retries; a short outage must not end
# a round), so they stay as they are: this file decides NOTHING. It only says,
# within STALL_SHOW_S of the last byte, that the drawer stands and why it seems
# to, and logs when it moves again. The verdict stays with the ceilings that
# were there -- the kernel's evidence (drawer_watch), fanout's evictions, and
# the stream's WAIT_STREAM_STALL_S.
#
#   targets/<dev>/stall     "<kind> <epoch of its last byte> <limit s>" while it stands
#   targets/<dev>/stall.mv  "<epoch> <bytes> <moved 0|1>" -- its counter, this partition
#   $RUN_DIR/stall.src      the same for the stream's own counter (bytes.raw, fanout -P)
#
# kind, on evidence only:
#   waiting_disk  the stream kept coming STALL_GAP_S after this drawer stopped
#                 taking bytes: its own write stands (fanout feeds the siblings
#                 until its ring is full).
#   waiting_net   no network interface has a carrier (a cable pulled), or the
#                 stream itself stopped, no later than the drawer, and no
#                 sibling is waiting_disk (a sibling's full ring holds the
#                 stream too -- that one is named, the others are not).
# Neither yet (the stream stopped a moment after the drawer) = as it was.
# limit = the latest the agent ends it by a rule it holds: the stream's ceiling
# for the network, fanout's no-progress eviction for a disk. The kernel's
# evidence or fanout's 45 s hold (#1796) usually come first.
#
# The chunk engine ticks it too (#3336, chunkstall.sh): its own stream counter, its own
# ceilings and its own "nothing left to take" through STALL_SRC_FN, STALL_*_LIMIT_S and
# STALL_WHOLE_FN. Left unset, every line here is what it was.

STALL_SHOW_S="${STALL_SHOW_S:-3}"
STALL_GAP_S="${STALL_GAP_S:-2}"

_stall_src() { _last_number "$RUN_DIR/bytes.raw"; }   # the stream's own counter, fanout -P; STALL_SRC_FN = another engine's (chunkstall.sh)

_stall_moved() {
    # $1 = the record, $2 = the counter now, $3 = now. Sets _sm = the epoch it last
    # grew in this partition; "" = it has not grown yet (the first byte's wait is not a stall).
    _sm=; _sm_b=; _sm_m=; [ ! -r "$1" ] || read -r _sm _sm_b _sm_m < "$1"
    case "$2" in ''|*[!0-9]*) _sm=; return 0 ;; esac
    case "$_sm:$_sm_b:$_sm_m" in *[!0-9:]*|:*|*::*|*:) echo "$3 $2 0" > "$1"; _sm=; return 0 ;; esac
    if [ "$2" -gt "$_sm_b" ]; then echo "$3 $2 1" > "$1"; _sm=$3
    elif [ "$2" -lt "$_sm_b" ]; then echo "$3 $2 0" > "$1"; _sm=   # a counter that went back = a new start
    elif [ "$_sm_m" != 1 ]; then _sm=; fi
}

_stall_link_down() {
    # 0 = every network interface that reads a carrier reads 0. 1 = one is up, or none was read.
    _sl_r=1
    for _sl in "${SYSFS_ROOT:-${SYSROOT:-}/sys}"/class/net/*; do
        [ "${_sl##*/}" != lo ] || continue
        _sl_c=; { read -r _sl_c < "$_sl/carrier"; } 2>/dev/null || :   # #4647: a builtin -- the kiosk asks it every second of a round
        case "$_sl_c" in 1) return 1 ;; 0) _sl_r=0 ;; esac
    done
    return "$_sl_r"
}

stream_round_on_net() {
    # #4647. 0 = this machine is writing a round over the network: its state is writing, no local copy runs, and the chunk engine's
    # directory is there (a stick's or a local copy's round has no cable to lose). Builtins only.
    _sr=; [ ! -r "$RUN_DIR/state" ] || read -r _sr < "$RUN_DIR/state"; [ "$_sr" = writing ] || return 1
    _sr=; [ ! -r "${LC:-$RUN_DIR/lc}/phase" ] || read -r _sr < "${LC:-$RUN_DIR/lc}/phase"
    case "$_sr" in copying|shrinking|verifying) return 1 ;; esac
    [ -d "${CHUNK_DIR:-$RUN_DIR/chunk}" ]
}

stream_cable_out() { stream_round_on_net && _stall_link_down; }   # 0 = a network round whose every card reads carrier 0 (roundbeep.sh, stream_beep_tick)

stream_cable_tick() {
    # #4649 (Nadav 02/12): the tick of stream_beep_tick when there is no stream to judge -- between partitions, after the source ended, before
    # the first durable chunk. The cable is the only thing there is to say: carrier 0 = netlost at once, and "back" when a carrier reads 1 AND the
    # server has answered since (#3106) -- the same evidence as in a stream. 0 = said here; 1 = not a network round: the caller clears, as before.
    stream_round_on_net || return 1
    _sc_n=; [ ! -r "$RUN_DIR/beep.net" ] || read -r _sc_n < "$RUN_DIR/beep.net"
    if _stall_link_down; then
        [ "$_sc_n" = lost ] || { _rb_age=; _rb_netmark lost; event_beep netlost; echo lost > "$RUN_DIR/beep.net" || log 'beep: stream state not saved'; }
        return 0
    fi
    [ "$_sc_n" = lost ] && _stall_link_up || return 0
    _sc_h=; _sc_l=; [ ! -r "$RUN_DIR/net.heard" ] || read -r _sc_h < "$RUN_DIR/net.heard"; [ ! -r "$RUN_DIR/beep.lostat" ] || read -r _sc_l < "$RUN_DIR/beep.lostat"
    case "$_sc_h:$_sc_l" in *[!0-9:]*|:*|*:) return 0 ;; esac   # no answer, or no moment of the outage to compare it with: not "back"
    [ "$_sc_h" -ge "$_sc_l" ] || return 0
    _rb_age=; _rb_netmark back; event_beep netback; echo up > "$RUN_DIR/beep.net" || log 'beep: stream state not saved'
}

_stall_set() {
    # $1 = dev, $2 = kind, $3 = the epoch of its last byte, $4 = its limit (#5206: "-" = none -- the stream is alive, nothing ends it but the pass).
    _ss_f="$RUN_DIR/targets/$1/stall"; _ss_k=; [ ! -r "$_ss_f" ] || read -r _ss_k _ss_x < "$_ss_f"
    [ "$_ss_k" != "$2" ] || return 0
    # STALL_NET_LIMIT_S / STALL_DISK_LIMIT_S: the ceilings of a stream that is not a fanout one (chunkstall.sh, #3336)
    if [ -n "${4:-}" ]; then _ss_l=$4
    elif [ "$2" = waiting_net ]; then _ss_l=${STALL_NET_LIMIT_S:-$WAIT_STREAM_STALL_S}; else _ss_l=${STALL_DISK_LIMIT_S:-$((${FANOUT_STALL_EVICT_MS:-120000} / 1000))}; fi
    case "$_ss_l" in ''|*[!0-9]*) _ss_l=- ;; esac
    echo "$2 $3 $_ss_l" > "$_ss_f" || return 0
    log "$1: no bytes for $((_st_now - $3))s -- $2 (shown now; the verdict waits for its ceiling, ${_ss_l}s)"
}

_stall_end() {
    # $1 = dev, $2 = what ended it: `moving`, or words for the log.
    _se_f="$RUN_DIR/targets/$1/stall"; [ -e "$_se_f" ] || return 0
    _se_k=; _se_t=; read -r _se_k _se_t _se_x < "$_se_f"; rm -f "$_se_f"
    case "$_se_t" in ''|*[!0-9]*) _se_n="?" ;; *) _se_n=$((_st_now - _se_t)) ;; esac
    if [ "$2" = moving ]; then log "$1: the bytes moved again after ${_se_n}s ($_se_k) -- a disruption that recovered"
    else log "$1: stood still ${_se_n}s ($_se_k), then $2"; fi
}

_stall_disk_ok() {
    # $1 = dev. #4238: may this drawer be NAMED waiting_disk now? A cable that reads out (_st_down) and a stream that did not
    # move in this very tick are the network's evidence, and it wins over "the stream kept coming 2 s after the drawer stopped"
    # (a durable counter that lags the datagrams by a flush looks exactly so when the cable is pulled). Not when the disk was
    # named first: a record that already says waiting_disk stays, and not when the stream still moves.
    [ "$_st_down" = 1 ] || return 0
    [ "$_st_src" -lt "$_st_now" ] || return 0
    _sd_k=; _sd_f="$RUN_DIR/targets/$1/stall"; [ ! -r "$_sd_f" ] || read -r _sd_k _sd_x < "$_sd_f"
    [ "$_sd_k" = waiting_disk ]
}

_stall_disk_seen() {
    # $1 = dev, $2 = the epoch of its last byte. #5206 (of #5199): "the stream kept coming" is datagrams, and they come whether or
    # not a whole chunk does; on the cloner 66 s of drawers with an IDLE disk (disk_util 18%) were named waiting_disk. An engine
    # that can say what the kernel sees of the drive sets STALL_DISK_FN (0 = seen working, 1 = seen idle, 2 = not read). Only 1
    # takes the name away: no evidence is not "idle" (principle 5), and no STALL_DISK_FN is the rule as it was.
    [ -n "${STALL_DISK_FN:-}" ] || return 0
    _s52_r=0; "$STALL_DISK_FN" "$1" "$2" || _s52_r=$?
    [ "$_s52_r" != 1 ]
}

_stall_net_back() {
    # $1 = dev, $2 = its counter record (stall.mv), $3 = its counter, "$_sm" = the epoch it last grew. #4657 (metal 02/12, cable
    # pulled and put back): the stream's datagrams come 2-3 s before the drawer's durable counter moves, and "the stream kept
    # coming after the drawer stopped" named the WHOLE standstill, 32 s and 113 s of a cable, waiting_disk. A drawer named
    # waiting_net whose stream moves in this very tick has its wait ended (the network is back) and its clock restarted here:
    # one that then stays behind is the disk's, after its own STALL_SHOW_S. 0 = it did.
    [ -n "$_st_src" ] && [ "$_st_src" = "$_st_now" ] || return 1
    _nb_k=; _nb_f="$RUN_DIR/targets/$1/stall"; [ ! -r "$_nb_f" ] || read -r _nb_k _nb_x < "$_nb_f"
    [ "$_nb_k" = waiting_net ] || return 1
    echo "$_st_now $3 1" > "$2" || return 1
    _stall_end "$1" "the network came back"; _sm=$_st_now
}

drawer_stall_tick() {
    # $1 = the disks. drawer_watch, once a tick. Not on a local copy (its own waits, lccopy.sh).
    _st_now=$(date +%s); case "$_st_now" in ''|*[!0-9]*) return 0 ;; esac
    case "$(cat "${LC:-$RUN_DIR/lc}/phase" 2>/dev/null)" in copying|shrinking|verifying) return 0 ;; esac
    _sm=; [ -e "$RUN_DIR/source.rc" ] || _stall_moved "$RUN_DIR/stall.src" "$("${STALL_SRC_FN:-_stall_src}")" "$_st_now"
    _st_src=$_sm; _st_disk=0; _st_list=; _st_down=0; _stall_link_down && _st_down=1
    # #4649: a cable READ out, and a stream that did not move in this very tick (datagrams still arriving are a bad read, #4238), is known, not a
    # guess -- the drawer that did not move this tick is shown at once. A disk (no carrier to read) and the stream stopping alone keep STALL_SHOW_S
    _st_show=$STALL_SHOW_S
    if [ "$_st_down" = 1 ] && { [ -z "$_st_src" ] || [ "$_st_src" -lt "$_st_now" ]; }; then _st_show=1; fi
    for _st_d in $1; do
        _st_t="$RUN_DIR/targets/$_st_d"; _st_s=$(cat "$_st_t/state" 2>/dev/null)
        if [ "$_st_s" != writing ]; then _stall_end "$_st_d" "${_st_s:-?}"; rm -f "$_st_t/stall.mv"; continue; fi
        # STALL_WHOLE_FN: a drawer with nothing left to take is not standing, whatever the stream does (chunkstall.sh)
        if [ -n "${STALL_WHOLE_FN:-}" ] && "$STALL_WHOLE_FN" "$_st_d"; then _stall_end "$_st_d" "it holds the whole partition"; rm -f "$_st_t/stall.mv"; continue; fi
        _st_b=$(target_bytes "$_st_d"); _stall_moved "$_st_t/stall.mv" "$_st_b" "$_st_now"
        [ -z "$_sm" ] || [ "$_sm" = "$_st_now" ] || _stall_net_back "$_st_d" "$_st_t/stall.mv" "$_st_b" || :
        if [ -z "$_sm" ] || [ $((_st_now - _sm)) -lt "$_st_show" ]; then _stall_end "$_st_d" moving; continue; fi
        if [ -n "$_st_src" ] && [ $((_st_src - _sm)) -ge "$STALL_GAP_S" ] && _stall_disk_ok "$_st_d"; then
            if _stall_disk_seen "$_st_d" "$_sm"; then _stall_set "$_st_d" waiting_disk "$_sm"; _st_disk=1; continue; fi
            # #5206: datagrams came, the drive was seen idle and whole chunks were given up: it waits for chunks, not for itself
            if [ -n "${STALL_LOST_FN:-}" ] && "$STALL_LOST_FN" "$_sm"; then _stall_set "$_st_d" waiting_net "$_sm" -; continue; fi
        fi
        _st_list="$_st_list $_st_d:$_sm"
    done
    [ -n "$_st_list" ] || return 0
    for _st_x in $_st_list; do
        if [ "$_st_down" = 1 ] || { [ "$_st_disk" = 0 ] && [ -n "$_st_src" ] && [ $((_st_now - _st_src)) -ge "$STALL_SHOW_S" ]; }; then
            _stall_set "${_st_x%%:*}" waiting_net "${_st_x#*:}"
        elif [ "$_st_disk" = 1 ]; then _stall_end "${_st_x%%:*}" "a sibling's disk held the stream"; fi
    done
}

drawer_stall_clear() {
    # $1 = the disks. The partition's stream ended: nothing stands any more.
    _st_now=$(date +%s); case "$_st_now" in ''|*[!0-9]*) _st_now=0 ;; esac
    for _st_d in $1; do
        _stall_end "$_st_d" "the partition's stream ended"; rm -f "$RUN_DIR/targets/$_st_d/stall.mv"
    done
    rm -f "$RUN_DIR/stall.src"
}

stall_fields() {
    # $1 = dev. Sets _sf_k (kind), _sf_s (seconds it stands) and _sf_l (limit s, "" = none);
    # 1 = it does not stand (no record, not writing, or a record that is not ours).
    _sf_k=; _sf_s=; _sf_l=
    [ "$(cat "$RUN_DIR/targets/$1/state" 2>/dev/null)" = writing ] && [ -r "$RUN_DIR/targets/$1/stall" ] || return 1
    read -r _sf_k _sf_t _sf_l < "$RUN_DIR/targets/$1/stall"
    case "$_sf_k" in waiting_disk|waiting_net) ;; *) return 1 ;; esac
    case "$_sf_t" in ''|*[!0-9]*) return 1 ;; esac
    _sf_now=$(date +%s); case "$_sf_now" in ''|*[!0-9]*) return 1 ;; esac
    _sf_s=$((_sf_now - _sf_t)); [ "$_sf_s" -ge 0 ] || _sf_s=0
    case "$_sf_l" in ''|*[!0-9]*) _sf_l= ;; esac
}

stall_disk_holds() {
    # #3594 (J1 17/11, cloner 2): 75 s of no bytes -- a drawer's disk (Samsung on a 3.0 link) was behind, its ring full,
    # and fanout holds the stream for every drawer then -- were sounded "network lost" and "back". 0 = a writing
    # drawer is standing for its OWN disk (waiting_disk, above) and no interface has lost its carrier: the stream's
    # standstill is the disk's, not the network's, and roundbeep.sh stays silent. 1 = no such drawer, or the cable is out
    # (the network's own evidence wins over the disk's).
    for _sh_t in "$RUN_DIR"/targets/*; do
        stall_fields "${_sh_t##*/}" || continue
        [ "$_sf_k" = waiting_disk ] || continue
        if _stall_link_down; then return 1; fi
        return 0
    done
    return 1
}

stall_disk_beep_tick() {
    # #4997 (Nadav 02/12, "מציגים ומצפצפים מיד"): stall_disk_holds became true = one short tune, on that very tick; the mark keeps it to one per
    # standstill and goes when the disk no longer holds. A mark that cannot be saved is the 5 s repeat guard of event_beep, not a tune a second.
    _sb_any=0; for _sb_f in "$RUN_DIR"/targets/*/stall; do [ -e "$_sb_f" ] && _sb_any=1; break; done   # builtins: a healthy second forks nothing
    if [ "$_sb_any" = 1 ] && stall_disk_holds; then
        [ -e "$RUN_DIR/beep.diskhold" ] && return 0
        echo 1 > "$RUN_DIR/beep.diskhold" || log 'beep: disk-hold mark not saved'
        event_beep diskhold
    else
        [ ! -e "$RUN_DIR/beep.diskhold" ] || rm -f "$RUN_DIR/beep.diskhold"
    fi
    return 0
}

_stall_link_up() {
    # 0 = an interface READS carrier 1. Not "no interface reads 0" (_stall_link_down's other side): a carrier that could not be read is
    # not evidence the cable is in (principle 5).
    for _sl in "${SYSFS_ROOT:-${SYSROOT:-}/sys}"/class/net/*; do
        [ "${_sl##*/}" != lo ] || continue
        [ "$(cat "$_sl/carrier" 2>/dev/null)" != 1 ] || return 0
    done
    return 1
}

stream_still_tick() {
    # #3731 (Nadav 18/11: "ניתוק = זיהוי מיידי, 2 דקות. עיכוב אינו ניתוק"). One still second of wait_progress's stream counter
    # (waits.sh). The network's ceiling counts it -- unless a drawer of THIS machine holds the stream for its own disk
    # (a writing drawer standing as waiting_disk, above) and a carrier is READ as up: then it is the disk's wait, and fanout's
    # eviction (DISK_STALL_S) ends it for that drawer alone. No such evidence, a cable out, a carrier that cannot be read, a
    # record that cannot be read: the timer runs, as before. And not for ever: held for WAIT_DRAWER_S the timer counts again,
    # because a hold the eviction did not end is a wait without a ceiling.
    if [ "${_sh_held:-0}" -lt "${WAIT_DRAWER_S:-300}" ] && _stall_link_up; then
        for _sk_t in "$RUN_DIR"/targets/*; do
            stall_fields "${_sk_t##*/}" || continue
            [ "$_sf_k" = waiting_disk ] || continue
            _sh_held=$((${_sh_held:-0} + WAIT_POLL_S)); return 0
        done
    fi
    _p_still=$((_p_still + WAIT_POLL_S))
}

stall_json() {   # $1 = dev. ,"stall":"waiting_disk","stall_s":7,"stall_limit_s":120 -- nothing when it moves
    stall_fields "$1" || return 0
    printf ',"stall":"%s","stall_s":%s,"stall_limit_s":%s' "$_sf_k" "$_sf_s" "${_sf_l:-null}"
}

# #3270 (metal 14/11, cloner 2): a drawer PULLED mid-write drew red "failed" -- the disk was out for 20 seconds and
# the operator was told the write was lost. A pull is a state of the process, not a verdict (Nadav): the screen's
# drawer record says `pulled` (grey, "waiting for it to come back"), and `returned` once a disk with the serial and
# size the target was bound to (failmark.sh `bound`) is in a drawer again. Red stays for a failure that is real:
# anything but `pulled` (a write error, a refused disk), a foreign disk, a completion that failed (`back_failed`).
# Display only -- targets/<dev>/state stays `failed`, and the server, the beeps and drawer_back/drawer_hold read that.
# #3209: the same gate as the wire's `"pulled": true` (drawerplug.sh, #3288): only while the machine is WRITING. After
# the write (`drawer_back all`, drawers.sh, then `verifying`) nobody looks for the drawer any more, so "waiting for it
# to come back" would be a lie -- it is "failed", red, with its reason. A state that cannot be read is not `writing`.
drawer_gui_word() {   # $1 = dev, $2 = its state -> the word of its drawer= record, on stdout
    _gw_t="$RUN_DIR/targets/$1"
    if [ "$2" != failed ] || [ ! -f "$_gw_t/pulled" ] || [ -f "$_gw_t/foreign" ] || [ -f "$_gw_t/back_failed" ]; then
        printf '%s' "$2"; return 0
    fi
    if [ "$(cat "$RUN_DIR/state" 2>/dev/null)" != writing ]; then printf '%s' "$2"; return 0; fi   # #3209: past the write it is a failure
    _gw_k=$(cat "$_gw_t/bound" 2>/dev/null); _gw_k=${_gw_k%|*}   # serial|sectors
    case "$_gw_k" in ''|'|'*|*'|') printf pulled; return 0 ;; esac   # nothing to know it by: it cannot be seen as back
    for _gw_n in $(list_drawers); do
        [ "$(_target_key "$_gw_n")" != "$_gw_k" ] || { printf returned; return 0; }
    done
    printf pulled
}
