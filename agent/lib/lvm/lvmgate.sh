# lvmgate.sh -- #3627 (part 3, first slice): the structures LVM capture refuses, by name. POSIX sh.
#
# A pure function over two listings, so it runs the same on a shim and on a Rocky VM:
#   lvs --noheadings --separator '|' -o vg_name,lv_name,lv_attr,segtype
#   pvs --noheadings --separator '|' -o vg_name,pv_name,pv_mda_count
# It decides nothing about the machine and touches no device. NOT wired into capture yet: the refusal
# of LVM2_member in capturegate.sh stays until the restore part opens it (#3627, "what is forbidden").
#
#   lvm_gate LVS_LISTING PVS_LISTING     (the listings are the text, not a path)
#   rc 0  every volume is a plain linear one, each VG sits on one PV with one metadata area
#   rc 1  refused: one line per reason on stdout, "refuse|<code>|<what>"
#   rc 2  could not decide (an empty listing): "unknown|<why>". NOT "ok" (principle 5)
#
# Codes: lvm-thin lvm-raid lvm-mirror lvm-snapshot lvm-cache lvm-special lvm-vg-multi-pv lvm-mda-count
# Not here (their own parts): LUKS on an LV, a VG name that is already active.

lvm_gate() {
    _lvs=$1; _pvs=$2
    [ -n "$_lvs" ] || { echo "unknown|lvs listing empty"; return 2; }
    [ -n "$_pvs" ] || { echo "unknown|pvs listing empty"; return 2; }
    _refused=0
    _lv_rows=$(printf '%s\n' "$_lvs" | tr -d ' ')
    for _row in $_lv_rows; do
        _vg=${_row%%|*}; _rest=${_row#*|}
        _lv=${_rest%%|*}; _rest=${_rest#*|}
        _attr=${_rest%%|*}; _seg=${_rest#*|}
        _code=
        case "$_seg" in
            thin|thin-pool) _code=lvm-thin ;;
            raid*) _code=lvm-raid ;;
            mirror) _code=lvm-mirror ;;
            snapshot) _code=lvm-snapshot ;;
            cache|cache-pool|writecache) _code=lvm-cache ;;
            linear) ;;
            *) _code=lvm-special ;;
        esac
        if [ -z "$_code" ]; then
            case "$_attr" in      # the attr's first letter says it too: origin/snapshot, thin, raid, mirror, cache
                [sSo]*) _code=lvm-snapshot ;;
                [tV]*) _code=lvm-thin ;;
                [rR]*) _code=lvm-raid ;;
                [mM]*) _code=lvm-mirror ;;
                C*) _code=lvm-cache ;;
            esac
        fi
        if [ -n "$_code" ]; then echo "refuse|$_code|$_vg/$_lv"; _refused=1; fi
    done
    _pv_rows=$(printf '%s\n' "$_pvs" | tr -d ' ')
    _seen=
    for _row in $_pv_rows; do
        _vg=${_row%%|*}; _rest=${_row#*|}
        _pv=${_rest%%|*}; _mda=${_rest#*|}
        [ "$_mda" = 1 ] || { echo "refuse|lvm-mda-count|$_pv"; _refused=1; }
        case " $_seen " in
            *" $_vg "*) ;;
            *) _n=0
               for _r2 in $_pv_rows; do [ "${_r2%%|*}" = "$_vg" ] && _n=$((_n + 1)); done
               [ "$_n" -le 1 ] || { echo "refuse|lvm-vg-multi-pv|$_vg"; _refused=1; }
               _seen="$_seen $_vg" ;;
        esac
    done
    return "$_refused"
}
