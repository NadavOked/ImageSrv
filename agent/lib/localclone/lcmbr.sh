# lcmbr.sh -- #2018 stage 1, the MECHANISM: an MBR disk copied whole and raw ("never worse than dd"). POSIX sh (busybox ash).
#
# NOT wired to the screen: the refusal in lcinv.sh stays, because lifting it needs the orange line "copied raw, like dd" -- an
# operator-visible text that waits for a mockup. This file is what the lifted refusal will call, written and proved first.
#
# lc_mbr_copy <source> <target>: every byte of the source (its size, no more) onto a target of the same size or larger; the
# rest of the target is not touched and not grown. The incomplete-write mark of #2017 (writemark.sh, the disk signature) is
# on the target from the very first write of sector 0 -- the same write that lays the table -- and comes off last, only
# after a full read-back is identical (principle 5: dd's exit code is not evidence). A cut anywhere leaves the mark.
#
# The reason of a refusal or a failure is a TOKEN in $LC_MBR_WHY, not a sentence: the wording is the screen's, later.
#   target_smaller | source_small | size_unread | source_incomplete | signature_unread | sector0_write | stream_failed
#   readback_differs | mark_not_cleared
# 0 = done and verified. Anything else: the target is left MARKED (incomplete) unless nothing was written (the first four).

LC_MBR_MARK="${WRITEMARK_MBR_SIG:-49535349}"

_lm_sum() {
    # $1 = disk node, $2 = bytes. sha256 of the bytes from sector 1 to $2: sector 0 is compared apart (the mark lives there).
    { dd if="$1" bs=512 skip=1 count=2047 2>> "$LOG_FILE"; dd if="$1" bs=1048576 skip=1 2>> "$LOG_FILE"; } \
        | head -c $(($2 - 512)) | sha256sum | cut -d' ' -f1
}

_lm_sec0() {
    # $1 = disk node. Sector 0 as hex with the signature (bytes 440-443) cut out; "" = not read.
    _lm_h=$(dd if="$1" bs=512 count=1 2>> "$LOG_FILE" | od -An -v -tx1 | tr -d ' \n')
    [ "${#_lm_h}" = 1024 ] || return 1
    printf '%s%s' "$(printf '%s' "$_lm_h" | cut -c1-880)" "$(printf '%s' "$_lm_h" | cut -c889-)"
}

lc_mbr_copy() {
    # $1 = source disk name, $2 = target disk name.
    LC_MBR_WHY=""; _lm_s="$DEVROOT/$1"; _lm_t="$DEVROOT/$2"
    assert_target "$2" || { LC_MBR_WHY=target_not_assigned; return 1; }
    _lm_n=$(blockdev --getsize64 "$_lm_s" 2>> "$LOG_FILE"); _lm_m=$(blockdev --getsize64 "$_lm_t" 2>> "$LOG_FILE")
    case "$_lm_n$_lm_m" in ''|*[!0-9]*) LC_MBR_WHY=size_unread; return 1 ;; esac
    [ "$_lm_n" -gt 1048576 ] || { LC_MBR_WHY=source_small; return 1; }
    [ "$_lm_m" -ge "$_lm_n" ] || { LC_MBR_WHY=target_smaller; return 1; }   # before the first byte: no growing, no cutting
    _lm_sig=$(_wm_sig "$1") || { LC_MBR_WHY=signature_unread; return 1; }
    [ "$_lm_sig" != "$LC_MBR_MARK" ] || { LC_MBR_WHY=source_incomplete; return 1; }   # a half-written disk is never copied as a source
    _lm_f="$RUN_DIR/lcmbr.sec0"
    # sector 0 with the MARK in the signature, written whole: no moment of a new table without the mark
    dd if="$_lm_s" bs=512 count=1 of="$_lm_f" 2>> "$LOG_FILE" || { LC_MBR_WHY=sector0_write; return 1; }
    _lm_o=""; for _lm_b in $(printf '%s' "$LC_MBR_MARK" | sed 's/../& /g'); do _lm_o="$_lm_o$(printf '\%03o' $((0x$_lm_b)))"; done
    # shellcheck disable=SC2059
    printf "$_lm_o" | dd of="$_lm_f" bs=1 seek=440 count=4 conv=notrunc 2>> "$LOG_FILE" || { LC_MBR_WHY=sector0_write; return 1; }
    dd if="$_lm_f" of="$_lm_t" bs=512 count=1 conv=notrunc,fsync 2>> "$LOG_FILE" || { LC_MBR_WHY=sector0_write; return 1; }
    [ "$(_wm_sig "$2")" = "$LC_MBR_MARK" ] || { LC_MBR_WHY=sector0_write; return 1; }   # read back: the mark is really there
    # the rest: sectors 1..2047 (the gap after the MBR: GRUB core.img, vendor tools), then from 1 MiB on
    { dd if="$_lm_s" bs=512 skip=1 count=2047 2>> "$LOG_FILE" | dd of="$_lm_t" bs=512 seek=1 conv=notrunc,fsync 2>> "$LOG_FILE" \
        && dd if="$_lm_s" bs=1048576 skip=1 2>> "$LOG_FILE" | dd of="$_lm_t" bs=1048576 seek=1 conv=notrunc,fsync 2>> "$LOG_FILE"; } \
        || { LC_MBR_WHY=stream_failed; return 1; }
    # the read-back: the bytes of both, from sector 1, and sector 0 without the signature
    _lm_a=$(_lm_sum "$_lm_s" "$_lm_n"); _lm_b=$(_lm_sum "$_lm_t" "$_lm_n")
    _lm_c=$(_lm_sec0 "$_lm_s"); _lm_d=$(_lm_sec0 "$_lm_t")
    if [ -z "$_lm_a" ] || [ "$_lm_a" != "$_lm_b" ] || [ -z "$_lm_c" ] || [ "$_lm_c" != "$_lm_d" ]; then
        log "$2: the MBR copy of $1 did not read back identical -- the target stays marked incomplete"; LC_MBR_WHY=readback_differs; return 1
    fi
    writemark_mbr_clear "$2" "$_lm_sig" || { LC_MBR_WHY=mark_not_cleared; return 1; }   # the real signature is put back, read back
    rm -f "$_lm_f"
}
