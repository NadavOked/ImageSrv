# hwissues.sh -- #1921: the hardware table -- the cable, the drawer, the controller.
# POSIX sh (busybox ash). Nadav 20/10: these are not problems of the disk. They are a
# NOTE on the drawer (or the machine), in their own section of the diag, and never the
# disk's colour -- the colour is the SMART table's alone (smartjudge.sh).
#
# The words and their sentences are lib/data/hw-issues.tsv (the server reads the same
# file). What each word means is measured here, from what the machine says about itself:
#   icrc_logged -- an ICRC in the disk's own ATA error log (smartjudge.sh; Nadav 21/10)
#   (no link_slow: #3591, Nadav 17/11 -- the SATA link SPEED, 1.5, 3.0 or 6.0, is information about the
#   board -- the Q77 has two 6.0 ports and two 3.0 -- and neither a colour nor a reason to check the cable. It
#   is in the hello as link_gbps / link_max_gbps; the brain names it a cause of slowness only when it is the
#   bottleneck against the measured network. Evidence of a bad cable is link_reset, drawer_gone and a CRC
#   that rises during a write.)
#   link_reset  -- libata reset the link (dmesg: hard resetting link, COMRESET failed)
#   drawer_gone -- the link went down after it was up, or the device was disabled, or the
#                  disk left /sys/block -- only AFTER the drawer was identified (#1937): the
#                  first hw_refresh keeps the time of the last dmesg line, and only a later
#                  line counts. The probe at boot is not a drawer that dropped (ata_piix in
#                  IDE mode: "ataN.01: SATA link down" is the empty slave link of the port;
#                  smartctl's Phy Event counters count since power-on -- neither is read).
#   usb2       -- the disk sits behind a USB port at 480 Mb/s
# The machine's IDE mode is usbdiag.sh's (lc_ide), said on the source screen.
# Each one is said only on positive evidence; one that cannot be read says nothing.
# #2848 (Nadav 11/11): a SATA problem -- link_reset, drawer_gone -- makes the disk RED
# (never a target, still a source), on the cloner and in the console alike; icrc_logged and usb2
# stay a note. Nothing here ever turns a disk green.

DMESG="${DMESG:-dmesg}"

_hw_ata() {   # $1 = disk. Its libata port number (the N of ataN), or nothing.
    _ha_p=$(readlink -f "$SYSROOT/sys/block/$1/device" 2>/dev/null)
    case "$_ha_p" in */ata[0-9]*/*) _ha_n=${_ha_p##*/ata}; _ha_n=${_ha_n%%/*}
        case "$_ha_n" in ''|*[!0-9]*) ;; *) printf '%s' "$_ha_n" ;; esac ;; esac
}

hw_link_words() {
    # $1 = the ataN number, $2 = the dmesg time the drawer was identified at (empty = not
    # read: no drawer_gone, never a guess), stdin = dmesg. link_reset / drawer_gone, a line
    # each. A link is ataN, or ataN.NN (a slave link): "down" counts on the link that was up.
    awk -v re="ata$1(\\\\.[0-9]+)?: " -v t0="$2" '
        $0 !~ re { next }
        { ts = ""; if (match($0, /^\[ *[0-9]+\.[0-9]+\]/)) ts = substr($0, RSTART + 1, RLENGTH - 2) + 0
          l = $0; sub(/^\[[^]]*\] */, "", l); sub(/: .*/, "", l)
          after = t0 != "" && ts != "" && ts > t0 + 0 }
        /hard resetting link|COMRESET failed|softreset failed|SRST failed/ { reset = 1 }
        /SATA link up/ { up[l] = 1 }
        /SATA link down/ && up[l] && after { gone = 1 }
        /\.[0-9]+: disable/ && after { gone = 1 }
        END { if (reset) print "link_reset"; if (gone) print "drawer_gone" }'
}

_hw_dmesg_t() { "$DMESG" 2>/dev/null | sed -n '$s/^\[ *\([0-9][0-9]*\.[0-9]*\)\].*/\1/p'; }   # the last line's time, or nothing

hw_refresh() {
    # $1 = disk. Its words into $RUN_DIR/smart/<d>.hw (renamed into place), from the
    # judge's findings (crc), the link, dmesg and the USB port. Called by smart_probe
    # (identified) and again after the write (crcdelta.sh).
    _hr_f="$RUN_DIR/smart/$1.hw"
    [ -s "$RUN_DIR/smart/$1.hw0" ] || _hw_dmesg_t > "$RUN_DIR/smart/$1.hw0"   # #1937: identified at
    _hr_t0=$(cat "$RUN_DIR/smart/$1.hw0" 2>/dev/null)
    {
        awk -F'|' '$1 == "hw" && !seen[$2]++ { print $2 }' "$RUN_DIR/smart/$1.find" 2>/dev/null   # icrc_logged (#2846: no absolute CRC)
        _hr_a=$(_hw_ata "$1")
        [ -z "$_hr_a" ] || "$DMESG" 2>/dev/null | hw_link_words "$_hr_a" "$_hr_t0"
        [ -n "$_hr_t0" ] && [ ! -e "$SYSROOT/sys/block/$1" ] && echo drawer_gone   # it was here, and is not
        _hr_u=$(readlink -f "$SYSROOT/sys/block/$1" 2>/dev/null | tr '/' '\n' | grep -E '^[0-9]+-[0-9.]+$' | tail -n 1)
        [ -n "$_hr_u" ] && [ "$(cat "$SYSROOT/sys/bus/usb/devices/$_hr_u/speed" 2>/dev/null)" = 480 ] && echo usb2
        :
    } > "$_hr_f.next" && mv "$_hr_f.next" "$_hr_f"
}

hw_rebase() {
    # #4648 (metal 02/12): an operator swapped a disk on the waiting screen and the drawer went red, "SATA problem --
    # do not write", until the next boot: the swap's own "SATA link down" is a line after the baseline (.hw0) and
    # dmesg keeps it. $1 = disk, just identified AGAIN in its drawer (hw_drawers_seen: it left and came back, or another
    # disk is in its place). Its baseline moves to the last line of dmesg now, and the words are read again, so the
    # swap is not a drawer that dropped -- and a link that goes down AFTER it is. Not when the baseline was moved less
    # than HW_REBASE_MIN_S ago: a drawer that leaves and comes back again and again is a cable, not an operator
    # (principle 4). dmesg not read = the old baseline stands, never a guess (principle 5).
    [ -s "$RUN_DIR/smart/$1.hw0" ] || return 0   # never identified: hw_refresh's first call is the baseline
    _hb_n=$(_hw_dmesg_t); [ -n "$_hb_n" ] || return 0
    _hb_p=$(cat "$RUN_DIR/smart/$1.hw1" 2>/dev/null)
    if [ -n "$_hb_p" ] && awk -v n="$_hb_n" -v p="$_hb_p" -v m="${HW_REBASE_MIN_S:-10}" 'BEGIN { exit !(n - p < m) }'; then return 0; fi
    printf '%s
' "$_hb_n" > "$RUN_DIR/smart/$1.hw0" && printf '%s
' "$_hb_n" > "$RUN_DIR/smart/$1.hw1" && hw_refresh "$1"
}

hw_drawers_seen() {
    # #4648: $@ = the drawers that are here now (idle_wc_scan, once a pass -- never during a round or a task: a drawer
    # that dropped under a write stays a sata issue). A drawer that was here and is not = `.gone`; one that is here
    # again after it, or with another serial than the last pass saw, was swapped: hw_rebase. No serial = not
    # identified, nothing is said. `.seen` is the serial of the last pass.
    mkdir -p "$RUN_DIR/smart" || return 0
    for _hs_f in "$RUN_DIR"/smart/*.seen; do
        [ -e "$_hs_f" ] || continue; _hs_n=${_hs_f##*/}; _hs_n=${_hs_n%.seen}
        case " $* " in *" $_hs_n "*) ;; *) : > "$RUN_DIR/smart/$_hs_n.gone" ;; esac
    done
    for _hs_d in "$@"; do
        _hs_s=$(disk_serial "$_hs_d"); [ -n "$_hs_s" ] || continue
        _hs_p=$(cat "$RUN_DIR/smart/$_hs_d.seen" 2>/dev/null)
        [ "$_hs_p" = "$_hs_s" ] && [ ! -e "$RUN_DIR/smart/$_hs_d.gone" ] && continue
        printf '%s
' "$_hs_s" > "$RUN_DIR/smart/$_hs_d.seen"
        if [ -e "$RUN_DIR/smart/$_hs_d.gone" ] || [ -n "$_hs_p" ]; then rm -f "$RUN_DIR/smart/$_hs_d.gone"; hw_rebase "$_hs_d"; fi
    done
}

hw_words() { cat "$RUN_DIR/smart/$1.hw" 2>/dev/null; }   # $1 = disk; the cached words, a line each

hw_sata_json() {
    # $1 = disk. #2848: the hello's ,"sata_issues":[...] -- link_reset / drawer_gone, the SATA problems
    # the server cannot see. [] = read, none; null = not read
    # (no hw_refresh yet, or the file did not read) -- never [] for "could not look" (principle 5).
    _hs_w=$(awk '$0 == "link_reset" || $0 == "drawer_gone" { printf "%s\"%s\"", n++ ? "," : "", $0 }' \
        "$RUN_DIR/smart/$1.hw" 2>/dev/null) || { printf ',"sata_issues":null'; return 0; }
    printf ',"sata_issues":[%s]' "$_hs_w"
}

hw_note_he() {
    # $1 = disk, $2 = words not to say (the cloner's screen already draws the link from
    # its own fields). The sentences of hw-issues.tsv, joined by " · ";
    # the field separator of a GUI record ('|') never appears in them.
    for _hn_w in $(hw_words "$1"); do
        case " $2 " in *" $_hn_w "*) continue ;; esac
        _hn_s=$(smart_kb_he "$_hn_w"); [ -n "$_hn_s" ] && printf '%s\n' "$_hn_s"
    done | awk 'NR > 1 { printf " · " } { printf "%s", $0 }' | tr -d '|'
}

hw_diag() {
    # The diag's own section (usbdiag.sh): every drawer's hardware notes, by port --
    # model and size only, never a serial (Nadav 20/10).
    echo "== hardware issues (cable / drawer / controller -- not the disk; #1921)"
    _hd_any=0
    for _hd_d in $(list_drawers); do
        grep -qx "$_hd_d" "$RUN_DIR/usb-media.disks" 2>/dev/null && continue
        _hd_n=$(hw_note_he "$_hd_d" ""); [ -n "$_hd_n" ] || continue; _hd_any=1
        echo "$_hd_d (port $(disk_port "$_hd_d"), $(trim "$(cat "$SYSROOT/sys/block/$_hd_d/device/model" 2>/dev/null)")): $(hw_words "$_hd_d" | tr '\n' ' ')-- $_hd_n"
    done
    [ "$(cut -d'|' -f1 "$RUN_DIR/usb.ctrl" 2>/dev/null)" != ide ] || { _hd_any=1; echo "machine: ide -- $(smart_kb_he ide)"; }
    [ "$_hd_any" = 1 ] || echo "(none found -- of what could be read)"
}
