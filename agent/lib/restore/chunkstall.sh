# chunkstall.sh -- a drawer that stands still inside a chunk pass is said within seconds (#3336, of #2988).
# POSIX sh (busybox ash).
#
# #2988 (Nadav 12/11): a pulled disk or a pulled cable left the drawer on "writing" with its last speed. The
# record that says otherwise (targets/<dev>/stall, stall.sh) is written by one function, drawer_stall_tick,
# and the only one who called it was drawer_watch -- which does not run in a chunk pass. So in a chunk round
# the line "waiting for the disk" / "the network was cut" never appeared, on the cloner's screen or in the console.
#
# chunkwatch.sh ticks it now, once a tick, with what a chunk pass can say of itself. stall.sh decides nothing
# here either: the verdict stays with chunkcast's own ceilings, and this file only says what is already so.
#
#   the drawer's counter   the compressed bytes that are DURABLE on it (chunkrecv.sh `_chunk_counters`:
#                          feed.bytes). `bytes.raw` is here a mark of "a chunk arrived", not a counter.
#   the stream's counter   a receive pass: the UDP datagrams this machine was handed (/proc/net/snmp
#                          InDatagrams), counted only in ticks that brought CHUNK_STALL_PKTS or more -- a
#                          stray broadcast is not the stream. A fetch: the chunks apply has TAKEN from the
#                          HTTP stream (`<state>.taken`, #3149) -- durable stands still on a slow flush.
#                          Not read = nothing to judge by: stall.sh then names only a pulled cable.
#   the ceilings           the network's is chunkcast's --stall-s (and curl's speed-time in a fetch): both
#                          WAIT_STREAM_STALL_S. The disk's is chunkcast's own CHUNKCAST_WRITE_STALL_MS, not
#                          fanout's: a limit that is not the one that applies is what #3035 was.
#   when it is shown       CHUNK_STALL_SHOW_S, 6: three of chunkcast's flushes (--sync-ms 2000), because the
#                          durable counter moves once a flush and 3 s would name a healthy drive that is
#                          between two of them.
#   the disk's word        #5206 (of #5199): datagrams arrive whether or not a WHOLE chunk does, so "the stream kept coming" does not
#                          prove the disk is the one that stands. In a receive pass a drawer is named waiting_disk only while the
#                          kernel says its drive works (/sys/block/<dev>/stat: I/O in flight, or io_ticks moving) CHUNK_DISK_GAP_S after
#                          its last byte and within the last CHUNK_STALL_SHOW_S. A drive not seen working while chunkcast's own
#                          `abandoned N` grew after that byte is waiting_net (no limit: the stream is alive, only the pass ends it);
#                          not seen working and nothing abandoned is named nothing. A stat that was not read is the old rule:
#                          no evidence is not "idle" (principle 5).
#   not judged             a drawer that holds every chunk of the partition (nothing is due to it, whatever
#                          the stream does for the others), a tick whose state could not be read (principle 5:
#                          it is not "nothing arrived"), and a completion in the background (drawerback.sh).
#
# One pass is one measurement: the records are cleared when the watch ends, so the first chunk of the next
# pass is not a stall and a repair pass does not inherit the last one's clock.

# #3533: three flushes of whatever --sync-ms the pass runs with (CHUNK_SYNC_MS, chunkrecv.sh passes it on); not a number = chunkcast refuses it
case "${CHUNK_SYNC_MS:-2000}" in ''|*[!0-9]*) _cs_sync=2000 ;; *) _cs_sync=${CHUNK_SYNC_MS:-2000} ;; esac
CHUNK_STALL_SHOW_S="${CHUNK_STALL_SHOW_S:-$((_cs_sync * 3 / 1000))}"
CHUNK_STALL_PKTS="${CHUNK_STALL_PKTS:-20}"

chunk_stall_src() {   # the stream's counter on stdout; nothing = not read. Runs in a $( ): what it keeps, it keeps in files
    if [ -n "${CHUNK_TELL:-}" ]; then cat "$CHUNK_STALL_LIVE.taken" 2>/dev/null; return 0; fi
    _cs_n=$(awk '$1 == "Udp:" { if (!h) { for (i = 2; i <= NF; i++) c[$i] = i; h = 1; next }
        if (c["InDatagrams"] && $c["InDatagrams"] ~ /^[0-9]+$/) { print $c["InDatagrams"]; ok = 1 } exit } END { exit !ok }' \
        "${SYSROOT:-}/proc/net/snmp" 2>/dev/null) || return 0
    _cs_p=; _cs_a=; [ ! -r "$RUN_DIR/stall.dg" ] || read -r _cs_p _cs_a < "$RUN_DIR/stall.dg"   # <datagrams at the last tick> <the stream's count>
    case "$_cs_p:$_cs_a" in *[!0-9:]*|:*|*:) _cs_p=$_cs_n; _cs_a=0 ;; esac
    [ "$_cs_n" -ge "$_cs_p" ] || _cs_p=$_cs_n   # a counter that went back: counted from here
    [ $((_cs_n - _cs_p)) -lt "$CHUNK_STALL_PKTS" ] || _cs_a=$((_cs_a + _cs_n - _cs_p))
    echo "$_cs_n $_cs_a" > "$RUN_DIR/stall.dg"; echo "$_cs_a"
}

_chunk_stall_whole() {   # $1 = dev. 0 = it holds every chunk of this partition. An index that cannot be read proves nothing: not judged either
    _cz_t=$(awk 'NR == 1 { print $9 }' "$CHUNK_IDX" 2>/dev/null); [ -n "$_cz_t" ] || return 0
    _cz_h=$(_chunk_line "$(partition_node "$1" "$CHUNK_STALL_IDX")" | awk '$2 == "ok" { print $3 }')
    [ "$_cz_h" = "$_cz_t" ]
}

CHUNK_DISK_GAP_S="${CHUNK_DISK_GAP_S:-2}"

_chunk_stall_io() {   # $1 = dev, $2 = now. Once a tick, for every drawer: "<last epoch the kernel saw it work> <io_ticks> <first epoch watched>"
    _s52i_f="${SYSFS_ROOT:-${SYSROOT:-}/sys}/block/$1/stat"; _s52i_i=; _s52i_t=
    { read -r _s52i_a _s52i_a _s52i_a _s52i_a _s52i_a _s52i_a _s52i_a _s52i_a _s52i_i _s52i_t _s52i_a < "$_s52i_f"; } 2>/dev/null || return 0
    case "$_s52i_i:$_s52i_t" in *[!0-9:]*|:*|*:) return 0 ;; esac   # not read: no record, so never "idle"
    _s52i_r="$RUN_DIR/targets/$1/stall.io"; _s52i_s=$2; _s52i_p=; _s52i_w=$2
    [ ! -r "$_s52i_r" ] || read -r _s52i_s _s52i_p _s52i_w < "$_s52i_r"
    case "$_s52i_s:$_s52i_p:$_s52i_w" in *[!0-9:]*|:*|*::*|*:) _s52i_s=$2; _s52i_p=; _s52i_w=$2 ;; esac
    if [ "$_s52i_i" -gt 0 ] || { [ -n "$_s52i_p" ] && [ "$_s52i_t" != "$_s52i_p" ]; }; then _s52i_s=$2; fi
    echo "$_s52i_s $_s52i_t $_s52i_w" > "$_s52i_r" || :
}

_chunk_stall_disk() {   # $1 = dev, $2 = the epoch of its last byte (stall.sh's STALL_DISK_FN). 0 = the kernel saw the drive work
    # CHUNK_DISK_GAP_S or more after that byte and within the last CHUNK_STALL_SHOW_S; 1 = watched since then and not seen working; 2 = no record
    _s52d_s=; _s52d_w=; [ ! -r "$RUN_DIR/targets/$1/stall.io" ] || read -r _s52d_s _s52d_x _s52d_w < "$RUN_DIR/targets/$1/stall.io"
    case "$_s52d_s:$_s52d_w" in *[!0-9:]*|:*|*:) return 2 ;; esac
    [ "$_s52d_w" -le "$2" ] || return 2
    [ "$_s52d_s" -ge $(($2 + CHUNK_DISK_GAP_S)) ] && [ "$_s52d_s" -ge $((_st_now - CHUNK_STALL_SHOW_S)) ] && return 0   # after the byte, and still
    return 1
}

_chunk_stall_ab() {   # $1 = now. "<abandoned so far> <epoch it last grew>" of this receive pass, from chunkcast's own `abandoned N` line
    _s52a_n=$(sed -n 's/^abandoned \([0-9][0-9]*\)$/\1/p' "${CHUNK_OUT:-/dev/null}" 2>/dev/null | tail -n 1)
    case "$_s52a_n" in ''|*[!0-9]*) return 0 ;; esac   # an older chunkcast says nothing: not "nothing abandoned"
    _s52a_c=; _s52a_t=; [ ! -r "$RUN_DIR/stall.ab" ] || read -r _s52a_c _s52a_t < "$RUN_DIR/stall.ab"
    case "$_s52a_c:$_s52a_t" in *[!0-9:]*|:*|*:) _s52a_c=$_s52a_n; _s52a_t=0 ;; esac
    if [ "$_s52a_n" -gt "$_s52a_c" ]; then _s52a_t=$1; fi
    echo "$_s52a_n $_s52a_t" > "$RUN_DIR/stall.ab" || :
}

_chunk_stall_lost() {   # $1 = the epoch of a drawer's last byte (STALL_LOST_FN). 0 = chunkcast gave up chunks half-received after it
    _s52l_g=; [ ! -r "$RUN_DIR/stall.ab" ] || read -r _s52l_x _s52l_g < "$RUN_DIR/stall.ab"
    case "$_s52l_g" in ''|*[!0-9]*) return 1 ;; esac
    [ "$_s52l_g" -gt "$1" ]
}

chunk_stall_tick() {   # $1 = partition index, $2 = chunkcast's own state file, $3.. = disks. chunkwatch.sh, once a tick
    [ -z "${CHUNK_BG:-}" ] || return 0
    command -v drawer_stall_tick > /dev/null || return 0
    CHUNK_STALL_IDX="$1"; CHUNK_STALL_LIVE="$2"; shift 2
    STALL_SHOW_S=$CHUNK_STALL_SHOW_S; STALL_SRC_FN=chunk_stall_src; STALL_WHOLE_FN=_chunk_stall_whole; STALL_NET_LIMIT_S=$WAIT_STREAM_STALL_S
    _ks=${CHUNKCAST_WRITE_STALL_MS:-120000}
    case "$_ks" in ''|*[!0-9]*) STALL_DISK_LIMIT_S=- ;; *) STALL_DISK_LIMIT_S=$((_ks / 1000)) ;; esac
    STALL_DISK_FN=; STALL_LOST_FN=
    if [ -z "${CHUNK_TELL:-}" ]; then   # a receive pass (#5206): a fetch has no datagrams to be fooled by
        _s52_t=$(date +%s)
        for _s52_d in $(_chunk_live "$@"); do _chunk_stall_io "$_s52_d" "$_s52_t"; done
        _chunk_stall_ab "$_s52_t"
        STALL_DISK_FN=_chunk_stall_disk; STALL_LOST_FN=_chunk_stall_lost
    fi
    drawer_stall_tick "$(_chunk_live "$@")"
}

chunk_stall_end() {   # $@ = disks. The pass's watch ended: nothing stands any more, and the next pass is measured from its own first chunk
    [ -z "${CHUNK_BG:-}" ] || return 0
    command -v drawer_stall_clear > /dev/null || return 0
    drawer_stall_clear "$*"; rm -f "$RUN_DIR/stall.dg" "$RUN_DIR/stall.ab"
    for _s52_d in "$@"; do rm -f "$RUN_DIR/targets/$_s52_d/stall.io"; done
}
