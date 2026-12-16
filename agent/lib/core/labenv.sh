# labenv.sh -- the values a lab overlay hands to the agent's waits (#5496).
# POSIX sh (busybox ash). No bashisms.
#
# #4641 added a clock to the wait for a completion in the background (DRAWER_FILL_STALL_S, drawerhold.sh): 420 s in the
# product. Shortened to 60 s it could be proven on a real agent in minutes -- and a real agent had no way to take it: the
# kernel line carries two words (principle 2), init starts the agent with an empty environment, and a start hook
# (sitehooks.sh) runs in a subshell, so what it sets is gone when it exits. The proof of 12/12 ran at 420.
#
# Now a lab overlay (IMAGESRV_EXTRA_OVERLAY, build_initramfs.sh) may add $LAB_ENV_FILE: NAME=VALUE lines, '#' comments.
#   * read ONLY when the image says it carries an overlay ($LAB_OVERLAY_MARK, written by build_initramfs.sh and refused
#     by the ISO/USB gates without --lab): a product image has no overlay, so the same file in one is not read;
#   * only the names in the case below, and only a whole number in their range. A name that is not on the list, or a
#     value that is not a number in range, is NAMED in the log and not applied -- never half-applied (principle 5);
#   * what is applied is said in the log, once per name: "lab-env: DRAWER_FILL_STALL_S=60".
# A variable the environment already holds is not read here: the tests set theirs, and an environment is a stronger word.

LAB_ENV_FILE="${LAB_ENV_FILE:-/etc/imagesrv/lab-env}"
LAB_OVERLAY_MARK="${LAB_OVERLAY_MARK:-/etc/imagesrv/overlay.txt}"

lab_env_load() {
    [ -f "$LAB_OVERLAY_MARK" ] && [ -f "$LAB_ENV_FILE" ] || return 0
    while IFS='=' read -r _le_k _le_v || [ -n "$_le_k" ]; do
        case "$_le_k" in ''|'#'*) continue ;; esac
        case "$_le_k" in
            DRAWER_FILL_STALL_S) _le_lo=5; _le_hi=3600; _le_cur=${DRAWER_FILL_STALL_S:-} ;;   # drawerhold.sh: no progress for this long stops a completion
            *) log "lab-env: '$_le_k' is not a name a lab overlay may set -- not applied"; continue ;;
        esac
        [ -z "$_le_cur" ] || { log "lab-env: $_le_k is set in the environment -- the file's value is not applied"; continue; }
        case "$_le_v" in ''|0*|*[!0-9]*|?????*) _le_v="" ;; esac   # the rule of timing.sh: digits only, no leading 0 (ash reads 020 as octal), at most 4 here
        if [ -n "$_le_v" ] && [ "$_le_v" -ge "$_le_lo" ] && [ "$_le_v" -le "$_le_hi" ]; then
            eval "$_le_k=\$_le_v"   # the name is one of the cases above, never the file's own word
            log "lab-env: $_le_k=$_le_v"
        else
            log "lab-env: $_le_k has a value that is not a whole number from $_le_lo to $_le_hi -- not applied"
        fi
    done < "$LAB_ENV_FILE"
    unset _le_k _le_v _le_lo _le_hi _le_cur
}
