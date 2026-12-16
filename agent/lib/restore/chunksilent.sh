# chunksilent.sh -- the most the receiver waits for a server that stopped answering (#5523). POSIX sh (busybox ash).
#
# Split out of chunkrecv.sh with no change in behaviour: it was at 280 lines, the warning line (tests/sizelimit.py), and this
# piece of #5523 is its own question -- how long a silent server is waited for -- not the pass loop's.
#
# The watchdog reboots a cloner after 600 s with no beat, and the question loop beats on an ANSWERED question only. So a silent
# server has a ceiling of its own, and it is the user's net wait (WAIT_STREAM_STALL_S, drawer_net_wait_seconds, 30..900) or
# CHUNK_SILENT_MAX_S, the lower of the two: 480 + one question in flight (47) + one poll stays under the lease.
# chunk_silent_cap sets _cp_cap, which chunk_partition_drawers (chunkrecv.sh) compares its silent count with.

CHUNK_SILENT_MAX_S="${CHUNK_SILENT_MAX_S:-480}"

chunk_silent_cap() {
    _cp_cap=$WAIT_STREAM_STALL_S
    [ "$_cp_cap" -le "$CHUNK_SILENT_MAX_S" ] || { log "השרת השותק: המתנת הרשת ($_cp_cap ש') מעל מה שה-watchdog מרשה -- התקרה היא $CHUNK_SILENT_MAX_S ש'"; _cp_cap=$CHUNK_SILENT_MAX_S; }
}
