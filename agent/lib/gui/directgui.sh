# directgui.sh -- #2849: the build machine's direct send draws the cloner's own screen. POSIX sh.
# Nadav, 11/11: on a direct send the build machine and the cloner show the same
# cards with the same data -- only the title differs. The cloners' drawers come
# from the server's room (GET room, the one the room screen reads: drawer_list
# of the round's targets, from each cloner's reports) and are written as the
# cloner's own records (clonergui.sh): one cloner_group=name|mac per cloner, then
# its drawer=port|dev|state|bytes|total|error|rate|eta|drawer|conn|cancel|
# records -- a failed one's error is error_short (#2987) -- and drawer_stall=
# while one stands (#2988); the word of a drawer the server says is `pulled` (#3209, the round still waits for it: its
# state stays failed in the room) is `pulled`, grey on the screen like the cloner's own (#3270). A room that could not be read is
# direct_targets=unread -- said on the screen, never an empty list (principle
# 5); it never fails the rest of the state.

direct_gui_records() {
    # $GUI_DIR/station.json: this tick's /agent/state. Not a direct send = nothing.
    # jq -e: 1 = not a direct send (an answer); anything else = the check itself broke
    if jq -e '(.task.type? == "direct_send") and (.task.state? == "running" or .task.state? == "pending")' \
        "$GUI_DIR/station.json" > /dev/null 2>&1; then _dg_rc=0; else _dg_rc=$?; fi
    case "$_dg_rc" in 0) ;; 1) return 0 ;; *) printf 'direct_targets=unread\n'; return 0 ;; esac
    # the room screen (mode room|direct) already read room.json this tick (guistate.sh)
    case "$(cat "$GUI_DIR/mode" 2>/dev/null)" in
        room|direct) ;;
        *) gui_get room "$GUI_DIR/room.json" 2> /dev/null || { printf 'direct_targets=unread\n'; return 0; } ;;
    esac
    jq -r '
      def clean: ((. // "") | tostring | gsub("[\\r\\n|]"; " "));
      def conn: if test("^sata:[0-9]+$") then "SATA \((ltrimstr("sata:") | tonumber) - 1)"
        elif startswith("nvme:") then "NVMe \(ltrimstr("nvme:") | ltrimstr("0000:"))" else "" end;
      def num: if type == "number" then floor else -1 end;
      if (.machines | type) != "array" then error("bad room") else
      (if (.round.target_slots? | type) == "array" then [.round.target_slots[].mac] as $t
         | .machines |= map(select(.mac as $m | any($t[]; . == $m))) else . end) |
      "cloner=" + ((.round.image_name? // "") | clean),
      # #2980: the time since the wave started -- the number the room screen shows (round.elapsed_s); none = not said
      (if (.round.elapsed_s? | type) == "number" and .round.elapsed_s >= 0 then "wave_elapsed=\(.round.elapsed_s | floor)" else empty end),
      # #5042: the range of the server around the time left of the wave (round.eta_range_s) -- the same record as the cloner own (gui_eta_range_record)
      (.round.eta_range_s? | if type == "object" and (.low_s | type) == "number" and (.high_s | type) == "number" and .low_s >= 0 and .high_s >= .low_s
                             then "wave_eta_range=\(.low_s | floor)|\(.high_s | floor)" else empty end),
      # the size of each drawer (cused=dev|size|-1, the card shows "500 GB") -- only with one cloner: a dev
      # names a disk on one machine, and sdb of two cloners would give one of them the size of the other
      ([.machines[] | select([(.drawer_list // [])[] | select(.state != null or .selected == true)] | length > 0)] as $with
        | if ($with | length) == 1 then $with[0].drawer_list[] | select(.state != null or .selected == true)
            | select((.size_bytes // 0) > 0) | "cused=" + ([.dev, .size_bytes, -1] | map(clean) | join("|")) else empty end),
      (.machines[] | . as $m | [($m.drawer_list // [])[] | select(.state != null or .selected == true)] as $d
        | select($d | length > 0) |
        "cloner_group=" + ([$m.name, $m.mac] | map(clean) | join("|")),
        ($d[] | ("drawer=" + ([(.port // 0), .dev, (if .state == "failed" and .pulled == true then "pulled" else (.state // "waiting") end), ((.bytes_written // 0) | num | if . < 0 then 0 else . end),
            ((.bytes_total // 0) | num | if . < 0 then 0 else . end),
            (if .state == "failed" and (.error_short | type) == "string" then .error_short else .error end),   # #2987: the operator sentence, as on the cloner
            (if (.stall | type) == "string" then 0, -1 else (.rate_bps | num), (.eta_s | num) end), (.drawer // ""),   # #2988: it stands -- rate 0, no ETA
            (if (.port | type) == "number" then "sata:\(.port)" elif (.pci | type) == "string" then "nvme:\(.pci)" else "" end | conn),
            (.cancel.text_he? // ""), ""] | map(clean) | join("|"))),
          (select(.stall == "waiting_disk" or .stall == "waiting_net") | "drawer_stall=" + ([.dev, .stall, (.stall_s | num),
            (if (.stall_limit_s | type) == "number" then (.stall_limit_s | floor) else "" end)] | map(clean) | join("|")))))
      end' "$GUI_DIR/room.json" 2> /dev/null > "$GUI_DIR/direct.next" || { printf 'direct_targets=unread\n'; return 0; }
    cat "$GUI_DIR/direct.next"
}

# #2980 (Nadav 12/11): "זמן שעבר" on the cloner, as the build machine's room screen -- from the same start: the
# wave's started_at on the server (session.started_at, an epoch; this machine's clock is the server's, #1447).
# wave_elapsed=<seconds>. No start, or one ahead of this clock: nothing printed -- the screen says "—", never 00:00.
gui_elapsed_record() {
    _cg_st=$(json_get "$RUN_DIR/response.json" '.session.started_at | if type == "number" then floor else empty end')
    case "$_cg_st" in ''|*[!0-9]*) return 0 ;; esac
    _cg_el=$(( $(date +%s) - _cg_st )); [ "$_cg_el" -lt 0 ] || printf 'wave_elapsed=%s\n' "$_cg_el"
    return 0
}

# #5042 (Nadav 01/12, "the time is shown as a range"): the server's range around the wave's time left, from the last progress reply
# (`eta_range_s`, server/agent/wave_eta.py; the reply is rewritten at every report, so a report that carries none leaves none) --
# wave_eta_range=<low_s>|<high_s>. Anything that is not two counts with low <= high, or no reply: nothing printed, and the screen says
# the figure as it was. The screen does no arithmetic of its own with it.
gui_eta_range_record() {
    _cg_er=$(json_get "$RUN_DIR/progress.reply" '.eta_range_s | if type == "object" and (.low_s | type) == "number" and (.high_s | type) == "number" and .low_s >= 0 and .high_s >= .low_s then "\(.low_s | floor)|\(.high_s | floor)" else empty end')
    case "$_cg_er" in [0-9]*\|[0-9]*) printf 'wave_eta_range=%s\n' "$_cg_er" ;; esac
    return 0
}

# #4645 (Nadav 02/12): the build machine's round draws the strip of the local clone, from the room it reads (room.json): the round's
# `partitions` (the image's manifest, server/rounds/room.py) and what each writing drawer says of itself, `part` = {idx, in, total}
# (the drawer's first partition that is not whole, bytes of the data stream -- agent/lib/restore/chunkprog.sh `part_json`).
# The strip is the SLOWEST writing drawer's, as the cloner's own (wavepartsgui.sh): a partition is "done" when every writing drawer is past
# it, "copy" at the earliest one any of them is in (the least `in` of those), "wait" after. Drawers that are verifying or done hold everything.
# The same `wave_part=idx|label|fs|used|size|state|in|total` records. A round without its partitions, or ONE writing drawer that does not
# say where it is (an old agent, a drawer before its first byte, another engine), says nothing: never an all-"waiting" strip over a running wave.
gui_room_parts() {
    case "$(cat "$GUI_DIR/mode" 2>/dev/null)" in room|direct) ;; *) return 0 ;; esac
    [ -s "$GUI_DIR/room.json" ] || return 0
    jq -r 'def lab: {esp: "EFI", msr: "MSR", windows: "Windows", recovery: "Recovery", linux: "Linux", swap: "swap"}[.] // "נתונים";
           def cnt: type == "number" and . >= 0 and . == floor;
           (.round.partitions? // null) as $ps
           | if ($ps | type) != "array" or ($ps | length) == 0
                or (($ps | all(type == "object" and (.index | cnt) and (.size_bytes | cnt) and ((.used_bytes == null) or (.used_bytes | cnt))
                               and (.streamed | type) == "boolean" and (.role | type) == "string" and (.fs | type) == "string")) | not) then empty
             else ([.machines[]? | (.drawer_list // [])[] | select(.state == "writing")]) as $w
               | ([.machines[]? | (.drawer_list // [])[] | select(.state == "done" or .state == "verifying")] | length) as $held
               | ($ps | map(.index)) as $ix
               | [$w[] | (.part? // null) as $p
                  | if ($p | type) == "object" and ($p.idx | cnt) and ($p.in | cnt) and ($p.total | cnt) and ($ix | index($p.idx)) != null
                    then {pos: ($ix | index($p.idx)), in: $p.in} else null end] as $dp
               | if any($dp[]; . == null) then empty
                 else ($dp | map(.pos) | min) as $mp
                   | ($dp | map(select(.pos == $mp) | .in) | min) as $in
                   | $ps | to_entries[] | .key as $k | .value as $p
                   | (($p.streamed | not) or $p.fs == "swap") as $sw
                   | (if ($w | length) > 0 then (if $k < $mp then "done" elif $k == $mp then "copy" else "wait" end)
                      elif $held > 0 then "done" else "wait" end) as $st
                   | "wave_part=" + ([$p.index, ($p.role | lab), $p.fs, (if $sw then 0 elif $p.used_bytes != null then $p.used_bytes else -1 end), $p.size_bytes, $st,
                       (if $st == "copy" then $in elif $st == "done" and ($sw | not) then ($p.stream_bytes // 0) else 0 end),
                       (if $sw then "" else ($p.stream_bytes // "") end)] | map(tostring) | join("|"))
                 end
             end' "$GUI_DIR/room.json" 2> /dev/null
}
