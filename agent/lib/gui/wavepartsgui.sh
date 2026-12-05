# wavepartsgui.sh -- #4645: the cloner screen's partitions strip. POSIX sh (busybox ash). Runs in the kiosk
# (cloner_gui_state); display only -- no verdict and no report to the server is made of it.
#
# Nadav 02/12: the local clone has a strip of cards, one per partition ("✓ הועתקה", the percent of the one now);
# the cloner's "שיכפול במקביל" had none, since #1604 said "the stream does not report a partition". It does: the chunk
# engine keeps, per drawer and per partition, the durable bytes of the data stream (`targets/<dev>/stream.<part>`,
# chunkprog.sh), the manifest says each partition's stream (`readback_bytes`), and `targets/<dev>/stream_total` says the
# drawer measures at all. The strip is the image's partitions, and a partition is held by the WHOLE wave only when every
# drawer that is still writing holds it -- so the strip is the slowest writing drawer's, and "✓ הועברה" is never said
# of a partition one drawer has yet to finish.
#
#   wave_part=<idx>|<label>|<fs>|<used>|<size>|<wait|copy|done>|<in>|<total>   one per partition of the manifest, in order
#       used: -1 = not measured (#1440), 0 = swap; in/total: the stream bytes of the slowest writing drawer, and the
#       partition's whole stream (readback_bytes; empty = not streamed, a swap); state `copy` = the first partition
#       that is not whole yet while a drawer writes; `wait` = not yet (and all of them while nobody writes).
#
#   drawer_part=<dev>|<idx>   one per writing drawer that has a partition not whole: where THAT drawer is, for the line of its row
#       ("כותב מחיצה 3 · Windows · 68 MB/s"); after the strip's records; none for a drawer that holds every partition.
#
# Principle 5: a drawer that writes but does not measure the stream (no `stream_total`: another engine, a manifest
# that does not say) makes the whole strip unsaid -- never an all-"waiting" strip over a wave that is running.
# Drawers that wait, failed, were skipped, cancelled or pulled do not hold the strip back; verifying and done drawers
# hold every partition. No manifest: nothing is printed.

gui_wave_parts() {
    [ -s "$RUN_DIR/manifest.json" ] || return 0
    _wp_w=; _wp_h=0   # the writing drawers; how many drawers hold everything (verifying, done)
    for _wp_d in "$RUN_DIR"/targets/*/; do
        [ -d "$_wp_d" ] || continue
        _wp_s=; [ ! -r "$_wp_d/state" ] || read -r _wp_s < "$_wp_d/state" || :
        case "$_wp_s" in
            writing) [ -s "$_wp_d/stream_total" ] || return 0; _wp_w="$_wp_w ${_wp_d%/}" ;;
            verifying|done) _wp_h=$((_wp_h + 1)) ;;
        esac
    done
    _wp_rows=$(jq -r '.partitions[] | [.index, (.role // ""), (.fs // ""),
                      (if .fs == "swap" then 0 elif .used_bytes != null then .used_bytes else -1 end), (.size_bytes // 0),
                      (if (.file // "") != "" and (.readback_bytes | type) == "number" then .readback_bytes else "" end)] | join("|")' \
                      "$RUN_DIR/manifest.json" 2> /dev/null) || return 0
    [ -n "$_wp_rows" ] || return 0
    _wp_in=; _wp_dp=; _wp_dsn=
    while IFS='|' read -r _wp_i _wp_role _wp_fs _wp_used _wp_size _wp_tot; do
        case "$_wp_i" in ''|*[!0-9]*) return 0 ;; esac
        _wp_min=; _wp_full=1
        # shellcheck disable=SC2086 # a list of directories without blanks
        for _wp_d in $_wp_w; do
            _wp_v=0; [ ! -r "$_wp_d/stream.$_wp_i" ] || read -r _wp_v < "$_wp_d/stream.$_wp_i" || :
            case "$_wp_v" in ''|*[!0-9]*) _wp_v=0 ;; esac
            [ -n "$_wp_min" ] && [ "$_wp_min" -le "$_wp_v" ] || _wp_min=$_wp_v
            [ -z "$_wp_tot" ] || [ "$_wp_v" -ge "$_wp_tot" ] || _wp_full=0
            if [ -n "$_wp_tot" ] && [ "$_wp_v" -lt "$_wp_tot" ]; then   # #4645: this drawer's first partition that is not whole
                case "$_wp_dsn" in *" ${_wp_d##*/} "*) ;; *) _wp_dsn="$_wp_dsn ${_wp_d##*/} "; _wp_dp="$_wp_dp${_wp_d##*/}|$_wp_i
" ;; esac
            fi
        done
        _wp_lab=$(_lc_part_label "$_wp_role" 2> /dev/null) || _wp_lab=נתונים   # lcgui.sh's words; a record needs a label
        _wp_in="$_wp_in$_wp_i|$_wp_lab|$_wp_fs|$_wp_used|$_wp_size|$_wp_tot|${_wp_min:-0}|$_wp_full
"
    done << EOF
$_wp_rows
EOF
    _wp_out=$(printf '%s' "$_wp_in" | awk -F'|' -v live="$([ -n "$_wp_w" ] && echo 1 || echo 0)" -v held="$_wp_h" '
        { n++; idx[n] = $1; lab[n] = $2; fs[n] = $3; used[n] = $4; size[n] = $5; tot[n] = $6; mn[n] = $7; full[n] = $8 }
        END {
            for (i = 1; i <= n; i++) if (tot[i] != "") { streamed++; }
            for (i = 1; i <= n; i++) {
                if (tot[i] != "") st[i] = (live ? (full[i] == 1) : (held > 0)) ? "done" : "wait"
            }
            first = 0
            for (i = 1; i <= n; i++) if (tot[i] != "" && st[i] != "done") { first = i; break }
            for (i = 1; i <= n; i++) if (i == first && live) st[i] = "copy"
            for (i = 1; i <= n; i++) if (tot[i] == "") {   # not streamed (a swap): done when the stream is past it, or the wave holds it all
                past = (streamed > 0 && !first)
                for (j = i + 1; j <= n; j++) if (tot[j] != "" && (st[j] == "done" || mn[j] > 0)) past = 1
                st[i] = past ? "done" : "wait"
            }
            for (i = 1; i <= n; i++) {
                inb = 0
                if (st[i] == "copy") inb = (tot[i] != "" && mn[i] > tot[i]) ? tot[i] : mn[i]
                else if (st[i] == "done" && tot[i] != "") inb = tot[i]
                printf "wave_part=%s|%s|%s|%s|%s|%s|%s|%s\n", idx[i], lab[i], fs[i], used[i], size[i], st[i], inb, tot[i]
            }
        }') || return 1
    [ -z "$_wp_out" ] || printf '%s\n' "$_wp_out"
    [ -z "$_wp_dp" ] || printf '%s' "$_wp_dp" | while IFS='|' read -r _wp_pd _wp_pi; do printf 'drawer_part=%s|%s\n' "$_wp_pd" "$_wp_pi"; done
}

# #4645: the build machine's capture draws the same strip. The server already holds the partitions' table of the running capture
# (capture_detail.py) and gives it in `task.estimate.partitions` of /api/v1/agent/state ($GUI_DIR/station.json): index, role, fs,
# size_bytes, used_bytes, state (waiting|shrinking|reading|done), done_bytes (of the used bytes, not the compressed). The same record:
# `reading` = copy with `in` = done_bytes out of `total` = used_bytes; the swap is written, not read, so it is done once every
# other partition is. A table that is not in shape (the estimate is a server's, any shape can come) leaves the strip unsaid.
gui_capture_parts() {
    [ -s "$GUI_DIR/station.json" ] || return 0
    jq -r 'def lab: {esp: "EFI", msr: "MSR", windows: "Windows", recovery: "Recovery", linux: "Linux", swap: "swap"}[.] // "נתונים";
           def cnt: type == "number" and . >= 0 and . == floor;
           (.task.estimate.partitions // empty) as $ps
           | if ($ps | type) == "array" and ($ps | length) > 0 and ($ps | all(type == "object" and (.index | type == "number") and (.index | cnt)
                 and (.state | IN("waiting", "shrinking", "reading", "done")) and (.size_bytes | cnt) and ((.used_bytes == null) or (.used_bytes | cnt))
                 and ((.done_bytes == null) or (.done_bytes | cnt)) and ((.role | type) == "string") and ((.fs | type) == "string")))
             then ($ps | map(select(.role != "swap")) | all(.state == "done")) as $alld
             | $ps[] | . as $p | ($p.role == "swap" or $p.fs == "swap") as $sw
             | "wave_part=" + ([$p.index, ($p.role | lab), $p.fs, (if $sw then 0 elif $p.used_bytes != null then $p.used_bytes else -1 end), $p.size_bytes,
                 (if $p.state == "done" or ($sw and $alld) then "done" elif $p.state == "reading" then "copy" else "wait" end),
                 (if $p.state == "done" and $p.used_bytes != null then $p.used_bytes else ($p.done_bytes // 0) end),
                 (if $sw or $p.used_bytes == null then "" else $p.used_bytes end)] | map(tostring) | join("|"))
             else empty end' "$GUI_DIR/station.json" 2> /dev/null
}
