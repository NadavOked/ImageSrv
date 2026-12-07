# netcapprobe.sh -- the 10 s network capacity probe of an idle cloner that has no proof for its path yet (#4427, Nadav 01/12).
# POSIX sh (busybox ash). Needs common.sh (http_post_json) and netcache.sh (_np_mono).
#
# The server decides (server/brain/netprobe.py): the hello answer carries net_probe={seconds,token} only to a cloner whose path has no
# proof, with no round and no wave open, one probe at a time. This only measures and reports: GET /api/v1/agent/netprobe streams
# zeros from the server's memory for a fixed time, curl counts what arrived and for how long, and the POST sends it back as-is --
# bytes, elapsed_ms and curl's own rc. WHETHER that is a measurement is the server's call (judge): a cut stream, rc != 0, or no bytes
# is "unmeasured", never a number made up here. Nothing is written to a disk on either side.
# Idle branch only (wait_poll), like cable_live_check: never with a round open or a task. One probe per token, and at most one
# attempt per NETCAP_PROBE_GAP s of uptime even if the report did not arrive (the clock the hello answer moves is not used).

NETCAP_PROBE_GAP="${NETCAP_PROBE_GAP:-300}"; NETCAP_PROBE_MAX_S="${NETCAP_PROBE_MAX_S:-15}"   # the agent's own ceiling, whatever the answer says

netcap_probe_check() {
    [ "${D_ROLE:-}" = cloner ] && [ "${D_SESSION_STATE:-}" != open ] && [ "${D_TASK:-null}" = null ] || return 0
    _nc_tok=$(jq -r '.net_probe.token // empty' "$RESP" 2>/dev/null) || return 0
    _nc_s=$(jq -r '.net_probe.seconds // empty' "$RESP" 2>/dev/null) || return 0
    case "$_nc_tok" in ''|*[!0-9a-f]*) return 0 ;; esac
    case "$_nc_s" in ''|*[!0-9]*) return 0 ;; esac
    [ "$_nc_s" -ge 1 ] && [ "$_nc_s" -le "$NETCAP_PROBE_MAX_S" ] || return 0
    [ "$(cat "$RUN_DIR/netcap-probe.token" 2>/dev/null)" = "$_nc_tok" ] && return 0
    _nc_now=$(_np_mono) || return 0
    _nc_at=$(cat "$RUN_DIR/netcap-probe.at" 2>/dev/null)
    case "$_nc_at" in ''|*[!0-9]*) ;; *) [ "$((_nc_now - _nc_at))" -ge "$NETCAP_PROBE_GAP" ] || return 0 ;; esac
    echo "$_nc_tok" > "$RUN_DIR/netcap-probe.token"; echo "$_nc_now" > "$RUN_DIR/netcap-probe.at"
    log "network capacity probe: $_nc_s s from the server (the brain offered it: this path has no proof yet)"
    _nc_out=$(curl -s -o /dev/null --max-time "$((_nc_s + 2))" -w '%{size_download} %{time_total}' \
        "$SERVER/api/v1/agent/netprobe?mac=$MAC&token=$_nc_tok" 2>/dev/null); _nc_rc=$?
    # curl's -w prints "0 0.000" when it connected to nothing: that is still a number, the server's judge says "no bytes"
    _nc_ms=$(printf '%s' "$_nc_out" | awk '{ printf "%d", $2 * 1000 }' 2>/dev/null)
    case "${_nc_ms:-}" in ''|*[!0-9]*) _nc_ms=0 ;; esac
    _nc_b=${_nc_out%% *}; case "$_nc_b" in ''|*[!0-9]*) _nc_b=0 ;; esac
    printf '{"mac":"%s","token":"%s","bytes":%s,"elapsed_ms":%s,"rc":%s}' "$MAC" "$_nc_tok" "$_nc_b" "$_nc_ms" "$_nc_rc" \
        > "$RUN_DIR/netcap-probe.json" 2>/dev/null || return 0
    if http_post_json "$SERVER/api/v1/agent/netprobe" "$RUN_DIR/netcap-probe.json" > "$RUN_DIR/netcap-probe.resp" 2>/dev/null; then
        log "network capacity probe: $(cat "$RUN_DIR/netcap-probe.json") -> $(cat "$RUN_DIR/netcap-probe.resp" 2>/dev/null)"
    else
        log "network capacity probe: the result did not reach the server (rc=$_nc_rc, $_nc_b bytes)"
    fi
    return 0
}
