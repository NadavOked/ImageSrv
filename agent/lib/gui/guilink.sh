# guilink.sh -- carrier=0|1 for the GUI's state file (#4649). POSIX sh.
# The "server connected" pill used to learn of a pulled cable from the next
# hello (up to ~15 s + curl --max-time 10) and then from a 200 growing older
# than 120 s. The agent already knows at once: it reads the same sysfs carrier
# stall.sh (_stall_link_down) reads. Owner rule: what the system already knows
# is shown at once. Called from gui_hello_state (guistate.sh), on every screen.

gui_carrier_records() {
    # carrier=0 -- every interface that reads a carrier reads 0 (the cable is out).
    # carrier=1 -- one of them reads 1. None read (an interface that is down answers
    # EINVAL, a missing sysfs) = no record: "not read" is not "unplugged" (principle 5).
    _gc_r=
    for _gc in "${SYSFS_ROOT:-${SYSROOT:-}/sys}"/class/net/*; do
        [ "${_gc##*/}" != lo ] || continue
        case "$(cat "$_gc/carrier" 2>/dev/null)" in
            1) printf 'carrier=1\n'; return 0 ;;
            0) _gc_r=0 ;;
        esac
    done
    [ -z "$_gc_r" ] || printf 'carrier=%s\n' "$_gc_r"
    return 0
}
