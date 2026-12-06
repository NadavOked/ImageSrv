# bootorphans.sh -- dead UEFI Boot#### entries after a restore or a clone (#2231).
# POSIX sh (busybox ash). Loaded right after bootentry.sh.
#
# A restored or cloned disk brings its own GPT PARTUUIDs; the NVRAM of the board
# still holds entries for the disk that used to be there. The firmware tries
# them (a delay, "no boot device", a menu) -- #2231.
#
# An entry is DEAD only on positive evidence: its device path is HD(n,GPT,<uuid>,..)
# and <uuid> is the PARTUUID of NO partition the kernel lists, while every
# partition was read (a partition blkid could not read, no efivars, no partitions
# at all, a failed `efibootmgr -v` = "not checked", never "all dead" -- principle 5).
# PXE, USB, network, MBR and file-less entries are never candidates.
#
# bootorphans_scan   READ ONLY. Writes $RUN_DIR/bootorphans.json:
#                    {"state":"found","entries":[{"num","partuuid","label"}]} | "none"
#                    | {"state":"unchecked","reason"} | {"state":"skipped","reason":"no_efivars"}
#                    Always returns 0; called from stage_drivers (postdeploy.sh).
# bootorphans_clean  NUM...  deletes ONLY the numbers it is given -- the approval is the
#                    argument; no argument deletes nothing (rc 3). Each number is checked
#                    against a FRESH scan (never trusted), all-or-nothing. After the delete
#                    the table is read back: the numbers must be gone, BootOrder must be
#                    what it was minus them (PXE stays first -- never reordered), and no
#                    other Boot#### may have changed. Writes $RUN_DIR/bootorphans-clean.json.
#                    rc 0 = cleaned and read back, 3 = refused (nothing deleted), 1 = failed.
# bootorphans_json   the hello's `boot_orphans` member (#3673, A40): ',"boot_orphans":"<secs>|<NUM>:<uuid8>:<label>,..."' while the scan
#                    found dead entries and nobody has answered, else nothing. The question is NOT blocking: the round closes as usual, nothing
#                    waits, and the server's question stays open in the console for 30 minutes (default: leave). A machine that went off asks again
#                    at the next scan -- an approval is never kept.
# bootorphans_apply  after a hello (read_answer): when the console answered "delete" for THIS offer (a question newer than the floor taken when
#                    the offer was made), runs bootorphans_clean on exactly the offered numbers -- which re-scans and refuses anything that is not dead
#                    now. Any other answer, an old one, an unreadable floor or no answer: nothing is deleted.
# The listing the hello carries (every entry, dead or not) is bootlist.sh; the approval's
# transport (console -> hello answer -> here) is bootclean.sh.

_bo_say() {
    # $1 = file, $2 = state, $3 = extra JSON members (leading comma) or empty
    printf '{"state":"%s"%s}\n' "$2" "$3" > "$RUN_DIR/$1"
    log "boot orphans ($1): $(cat "$RUN_DIR/$1")"
}

_bo_efivars() {
    _bo_ev="${SYSROOT:-}/sys/firmware/efi/efivars"
    [ -d "$_bo_ev" ] && [ -n "$(ls -A "$_bo_ev" 2>/dev/null)" ]
}

_bo_partuuids() {
    # The PARTUUID (lower case) of every partition listed. blkid rc 2 = the partition has none;
    # any other rc = not read -> the whole answer is "not checked".
    for _bp in "${SYSROOT:-}"/sys/class/block/*/partition; do
        [ -e "$_bp" ] || continue
        _bn=${_bp%/partition}; _bn=${_bn##*/}
        _bv=$(blkid -s PARTUUID -o value "$DEVROOT/$_bn" 2>> "$LOG_FILE"); _brc=$?
        case "$_brc" in 0) printf '%s\n' "$_bv" | tr 'A-F' 'a-f' ;; 2) ;; *) return 1 ;; esac
    done
}

_bo_find() {
    # Fills $RUN_DIR/bootorphans.list with "NUM|partuuid|label" of every dead entry.
    # rc 0 = checked (the list may be empty); rc 1 = not checked, the reason in $_bo_why.
    _bo_pf="$RUN_DIR/${_bo_pfx:-bootorphans}"   # #2231: the hello's listing (bootlist.sh) uses its own files -- it never clobbers a scan or a clean in progress
    : > "$_bo_pf.list" || { _bo_why="cannot write $RUN_DIR"; return 1; }
    _bo_tab=$(efibootmgr -v 2>> "$LOG_FILE"); _bo_rc=$?
    if [ "$_bo_rc" -ne 0 ] || [ -z "$_bo_tab" ]; then _bo_why="efibootmgr -v rc=$_bo_rc"; return 1; fi
    _bo_have=$(_bo_partuuids) || { _bo_why="a partition PARTUUID could not be read"; return 1; }
    [ -n "$_bo_have" ] || { _bo_why="no partition with a PARTUUID"; return 1; }
    printf '%s\n' "$_bo_tab" | awk '
        /^Boot[0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f]/ {
            num = toupper(substr($0, 5, 4)); rest = substr($0, 9); sub(/^\*? */, "", rest)
            t = index(rest, "\t"); label = (t ? substr(rest, 1, t - 1) : rest); path = (t ? substr(rest, t + 1) : "")
            gsub(/\|/, " ", label)
            if (match(path, /HD\([0-9]+,GPT,[0-9A-Fa-f-]+,/)) {
                n = split(substr(path, RSTART, RLENGTH), a, ","); print num "|" tolower(a[3]) "|" label
            }
        }' > "$_bo_pf.cand" || { _bo_why="awk rc=$?"; return 1; }
    while IFS='|' read -r _bn _bu _bl; do
        [ -n "$_bn" ] || continue
        printf '%s\n' "$_bo_have" | grep -qxF "$_bu"; _bg=$?
        case "$_bg" in 0) continue ;; 1) ;; *) _bo_why="grep rc=$_bg"; return 1 ;; esac
        printf '%s|%s|%s\n' "$_bn" "$_bu" "$_bl" >> "$_bo_pf.list"
    done < "$_bo_pf.cand"
    return 0
}

_bo_offer() {
    # #3673 (A40): the dead entries as the hello says them, "<secs>|<NUM>:<uuid8>:<label>,..." (label: plain characters, 24 at most, so the server
    # parses what is sent). More than 8 entries, or no way to write the floor: no offer (the entries stay listed in bootorphans.json).
    awk -F'|' -v s="${WAIT_BOOTORPHANS_S:-1800}" '
        NF >= 3 { l = $3; gsub(/[^A-Za-z0-9 ._()+-]/, "_", l); l = substr(l, 1, 24); sub(/ +$/, "", l); if (l == "") l = "_"
                  r = r (r ? "," : "") $1 ":" substr($2, 1, 8) ":" l; n++ }
        END { if (n >= 1 && n <= 8) print s "|" r }' "$RUN_DIR/bootorphans.list" > "$RUN_DIR/bootorphans.ask" || { rm -f "$RUN_DIR/bootorphans.ask"; return 0; }
    [ -s "$RUN_DIR/bootorphans.ask" ] || { rm -f "$RUN_DIR/bootorphans.ask"; return 0; }
    # The floor is taken BEFORE the hello that carries the offer: a question the server opens at once is above it.
    _bo_fl=0; if command -v ask_find >/dev/null 2>&1; then _bo_fl=$(ask_find "$(gui_ask_point bootorph)" 0); fi
    printf '%s\n' "${_bo_fl:-0}" > "$RUN_DIR/bootorphans.floor" || rm -f "$RUN_DIR/bootorphans.ask"
}

bootorphans_json() {
    [ -s "$RUN_DIR/bootorphans.ask" ] || return 0
    read -r _bj < "$RUN_DIR/bootorphans.ask" || return 0
    printf ',"boot_orphans":"%s"' "$(json_escape "$_bj")"
}

bootorphans_apply() {
    [ -s "$RUN_DIR/bootorphans.ask" ] || return 0
    command -v ask_decided >/dev/null 2>&1 || return 0
    read -r _ba_fl 2>/dev/null < "$RUN_DIR/bootorphans.floor" || return 0     # a floor that could not be read is "not checked", not 0
    case "$_ba_fl" in ''|*[!0-9]*) return 0 ;; esac
    _ba_a=$(ask_decided "$(gui_ask_point bootorph)" "delete leave" "$_ba_fl") || return 0
    read -r _ba_f < "$RUN_DIR/bootorphans.ask" || return 0
    rm -f "$RUN_DIR/bootorphans.ask" "$RUN_DIR/bootorphans.floor"             # one answer, once
    [ "$_ba_a" = delete ] || { log "boot orphans: the question was answered '$_ba_a' -- nothing is deleted"; return 0; }
    _ba_n=$(printf '%s\n' "${_ba_f#*|}" | tr ',' '\n' | cut -d: -f1 | tr '\n' ' ')
    log "boot orphans: the console approved deleting: $_ba_n"
    # shellcheck disable=SC2086 # the numbers are a word list on purpose
    bootorphans_clean $_ba_n || log "WARNING: boot orphans: not cleaned (see bootorphans-clean.json)"
    return 0
}

bootorphans_scan() {
    rm -f "$RUN_DIR/bootorphans.json" "$RUN_DIR/bootorphans.ask" "$RUN_DIR/bootorphans.floor" "$RUN_DIR/bootlist.cache"   # the hello's listing (bootlist.sh) is read again after a scan
    _bo_efivars || { _bo_say bootorphans.json skipped ',"reason":"no_efivars"'; return 0; }
    _bo_why=""
    _bo_find || { _bo_say bootorphans.json unchecked ",\"reason\":\"$(json_escape "$_bo_why")\""; return 0; }
    if [ ! -s "$RUN_DIR/bootorphans.list" ]; then _bo_say bootorphans.json none ""; return 0; fi
    _bo_items=""
    while IFS='|' read -r _bn _bu _bl; do
        _bo_items="${_bo_items:+$_bo_items,}{\"num\":\"$_bn\",\"partuuid\":\"$_bu\",\"label\":\"$(json_escape "$_bl")\"}"
    done < "$RUN_DIR/bootorphans.list"
    _bo_say bootorphans.json found ",\"entries\":[$_bo_items]"
    _bo_offer
    return 0
}

_bo_nums() {
    # Every Boot#### number, in the order efibootmgr prints them; rc 1 = unreadable.
    _bt=$(efibootmgr 2>> "$LOG_FILE") || return 1
    printf '%s\n' "$_bt" | sed -n 's/^Boot\([0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f]\).*/\1/p' | tr 'a-f' 'A-F' | tr '\n' ' '
}

_bo_order() {
    _bt=$(efibootmgr 2>> "$LOG_FILE") || return 1
    printf '%s\n' "$_bt" | sed -n 's/^BootOrder: *//p' | tr -d ' \r' | tr 'a-f' 'A-F'
}

_bo_minus() {
    # $1 = items separated by "$2" (space or comma), $3 = the numbers to drop (" A B "). Same separator out.
    _bm=""; _bi=$IFS; IFS=$2
    for _bmx in $1; do
        case " $3 " in *" $_bmx "*) continue ;; esac
        _bm="${_bm:+$_bm$2}$_bmx"
    done
    IFS=$_bi; printf '%s' "$_bm"
}

_bo_clean_check() {
    # After the delete: the numbers are gone, BootOrder = before minus them, nothing else moved.
    _bo_na=$(_bo_nums) || { _bo_err="efibootmgr could not be read back"; return 1; }
    _bo_oa=$(_bo_order) || { _bo_err="BootOrder could not be read back"; return 1; }
    for _bx in $_bo_want; do
        case " $_bo_na" in *" $_bx "*) _bo_err="Boot$_bx is still in the table after efibootmgr -B"; return 1 ;; esac
    done
    [ "$_bo_oa" = "$(_bo_minus "$_bo_ob" , "$_bo_want")" ] || { _bo_err="BootOrder is '$_bo_oa', expected '$(_bo_minus "$_bo_ob" , "$_bo_want")' (it must only lose the deleted entries)"; return 1; }
    [ "$(_bo_minus "$_bo_nb" ' ' "$_bo_want")" = "$(_bo_minus "$_bo_na" ' ' '')" ] || { _bo_err="another Boot#### changed: before ' $_bo_nb', after ' $_bo_na'"; return 1; }
    return 0
}

bootorphans_clean() {
    rm -f "$RUN_DIR/bootorphans-clean.json" "$RUN_DIR/bootlist.cache"
    [ $# -gt 0 ] || { _bo_say bootorphans-clean.json refused ',"reason":"no_approval"'; return 3; }
    _bo_want=""
    for _ba in "$@"; do
        case "$_ba" in [0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f]) ;; *) _bo_say bootorphans-clean.json refused ",\"reason\":\"bad_number: $(json_escape "$_ba")\""; return 3 ;; esac
        _bn=$(printf '%s' "$_ba" | tr 'a-f' 'A-F')
        case "$_bo_want " in *" $_bn "*) ;; *) _bo_want="$_bo_want $_bn" ;; esac   # a number twice would be a failed second delete
    done
    _bo_want="$_bo_want "
    _bo_efivars || { _bo_say bootorphans-clean.json refused ',"reason":"no_efivars"'; return 3; }
    _bo_why=""
    _bo_find || { _bo_say bootorphans-clean.json refused ",\"reason\":\"not checked: $(json_escape "$_bo_why")\""; return 3; }
    for _bx in $_bo_want; do
        grep -q "^$_bx|" "$RUN_DIR/bootorphans.list"; _bg=$?
        [ "$_bg" -eq 0 ] || { _bo_say bootorphans-clean.json refused ",\"reason\":\"Boot$_bx is not a dead entry (grep rc=$_bg)\""; return 3; }
    done
    _bo_nb=$(_bo_nums) && _bo_ob=$(_bo_order) || { _bo_say bootorphans-clean.json refused ',"reason":"the table could not be read before deleting"'; return 3; }
    _bo_err=""
    for _bx in $_bo_want; do
        efibootmgr -B -b "$_bx" >> "$LOG_FILE" 2>&1; _bc=$?
        [ "$_bc" -eq 0 ] || { _bo_err="efibootmgr -B -b $_bx rc=$_bc"; break; }
    done
    [ -n "$_bo_err" ] || _bo_clean_check
    _bo_json=""; for _bx in $_bo_want; do _bo_json="${_bo_json:+$_bo_json,}\"$_bx\""; done
    if [ -n "$_bo_err" ]; then
        _bo_say bootorphans-clean.json failed ",\"error\":\"$(json_escape "$_bo_err")\",\"asked\":[$_bo_json]"; return 1
    fi
    _bo_say bootorphans-clean.json cleaned ",\"deleted\":[$_bo_json]"
    return 0
}
