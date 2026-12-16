# lcmbrsmart.sh -- #2018 stage 2: the "smart" copy of an MBR disk. POSIX sh (busybox ash). Sourced after lcmbr.sh and mbrparts.sh.
#
# lc_mbr_smart_copy <source> <target>: what the table holds, at the SAME sectors, and nothing else: sector 0 (boot code, table,
# the incomplete mark of #2017 in the signature until the end), the gap after it (GRUB core.img, vendor tools), every primary
# partition, and the extended partition WHOLE (its EBR chain and every logical, in place -- the EBR links are relative, so a byte copy
# at the same LBAs is a valid chain; this slice moves nothing). Unpartitioned space is not copied, so a source whose partitions end
# early fits a smaller target than lc_mbr_copy (the raw whole-disk copy) allows. The target is not grown and no filesystem is resized.
#
# Read back (principle 5: dd's exit code is not evidence): every region by sha256, sector 0 without its signature, and the table of
# the target (mbr_parts_read) equal to the source's. Only then does the mark come off. A cut anywhere leaves the target MARKED.
#
# $LC_MBR_WHY is a token (the raw copy's, plus): parts_unread | no_partitions | overlap | stopped | table_differs
# lc_mbr_need <disk>: the bytes up to the end of the last region -- the smallest target the smart copy takes; rc 1 = not readable.
# The caller's optional variables are those of lc_mbr_copy (LC_MBR_BYTES, LC_MBR_VBYTES, LC_MBR_PHASE, LC_MBR_STOP).

# shellcheck disable=SC2034,SC2046,SC2086   # LC_MBRS_* are the caller's; `set -- $(...)` splits on purpose

_lms_plan() {
    # $1 = disk name, $2 = plan file: one "lba count" a line, ascending (the gap, the primaries, the extended partition).
    # LC_MBRS_END = the sector after the last region; LC_MBRS_TOTAL = the sectors in all regions.
    _ms_p=$2; _ms_d=$1; : > "$_ms_p.raw"
    mbr_parts_read "$_ms_d" "$_ms_p.tab" || { LC_MBR_WHY=parts_unread; return 1; }
    _ms_s=$(_mp_sector "$DEVROOT/$_ms_d" 0) || { LC_MBR_WHY=parts_unread; return 1; }
    _ms_i=0
    while [ "$_ms_i" -lt 4 ]; do
        set -- $(_mp_entry "$_ms_s" "$_ms_i"); _ms_i=$((_ms_i + 1))
        [ "$2" != 00 ] && [ "$4" -gt 0 ] || continue
        echo "$3 $4" >> "$_ms_p.raw"   # a primary and the extended container alike: both are copied whole, at the same place
    done
    [ -s "$_ms_p.raw" ] || { LC_MBR_WHY=no_partitions; return 1; }
    sort -n "$_ms_p.raw" > "$_ms_p.srt"
    read -r _ms_first _ms_x < "$_ms_p.srt"
    : > "$_ms_p"; [ "$_ms_first" -le 1 ] || echo "1 $((_ms_first - 1))" >> "$_ms_p"
    LC_MBRS_END=1; LC_MBRS_TOTAL=$((_ms_first - 1))
    while read -r _ms_a _ms_n; do
        [ "$_ms_a" -ge "$LC_MBRS_END" ] || { LC_MBR_WHY=overlap; return 1; }   # two entries on the same sectors: no guessing which wins
        echo "$_ms_a $_ms_n" >> "$_ms_p"; LC_MBRS_END=$((_ms_a + _ms_n)); LC_MBRS_TOTAL=$((LC_MBRS_TOTAL + _ms_n))
    done < "$_ms_p.srt"
    [ "$LC_MBRS_TOTAL" -gt 0 ] || { LC_MBR_WHY=no_partitions; return 1; }
}

lc_mbr_need() {
    LC_MBR_WHY=""; _lms_plan "$1" "$RUN_DIR/lcmbrs.need.$1" || return 1
    echo $((LC_MBRS_END * 512))
}

_lms_bs() {
    # $1 = LBA, $2 = sectors -> the biggest dd block size both are a whole number of
    for _mb in 1048576 65536 4096 512; do
        [ $(((($1) * 512) % _mb)) -eq 0 ] && [ $(((($2) * 512) % _mb)) -eq 0 ] && { echo "$_mb"; return; }
    done
}

_lms_each() {
    # $1 = plan file, $2 = the function to call for each chunk with (lba sectors); stops at the first one that fails.
    _me_c=$((LC_MBR_CHUNK_MIB * 2048))
    while read -r _me_a _me_n; do
        _me_o=0
        while [ "$_me_o" -lt "$_me_n" ]; do
            _lm_stopped && { LC_MBR_WHY=stopped; return 1; }
            _me_k=$((_me_n - _me_o)); [ "$_me_k" -le "$_me_c" ] || _me_k=$_me_c
            "$2" $((_me_a + _me_o)) "$_me_k" || return 1
            _me_o=$((_me_o + _me_k))
        done
    done < "$1"
}

_lms_put() {
    # $1 = LBA, $2 = sectors: source -> target, same place.
    _lb=$(_lms_bs "$1" "$2")
    { dd if="$_lms_s" bs="$_lb" skip=$(($1 * 512 / _lb)) count=$(($2 * 512 / _lb)) 2>> "$LOG_FILE" \
        | dd of="$_lms_t" bs="$_lb" seek=$(($1 * 512 / _lb)) conv=notrunc,fsync 2>> "$LOG_FILE"; } || { LC_MBR_WHY=stream_failed; return 1; }
    _lms_w=$((_lms_w + $2 * 512)); [ -z "${LC_MBR_BYTES:-}" ] || echo "$_lms_w" >> "$LC_MBR_BYTES"
}

_lms_chk() {
    # $1 = LBA, $2 = sectors
    _lb=$(_lms_bs "$1" "$2")
    _lm_same "$_lms_s" "$_lms_t" "$_lb" $(($1 * 512 / _lb)) $(($2 * 512)) || { LC_MBR_WHY=readback_differs; return 1; }
    _lms_v=$((_lms_v + $2 * 512)); [ -z "${LC_MBR_VBYTES:-}" ] || echo "$_lms_v" >> "$LC_MBR_VBYTES"
}

lc_mbr_smart_copy() {
    # $1 = source disk name, $2 = target disk name.
    LC_MBR_WHY=""; _lms_s="$DEVROOT/$1"; _lms_t="$DEVROOT/$2"
    assert_target "$2" || { LC_MBR_WHY=target_not_assigned; return 1; }
    _lms_f="$RUN_DIR/lcmbrs.$2.plan"
    _lms_plan "$1" "$_lms_f" || return 1
    _lms_m=$(blockdev --getsize64 "$_lms_t" 2>> "$LOG_FILE")
    case "$_lms_m" in ''|*[!0-9]*) LC_MBR_WHY=size_unread; return 1 ;; esac
    [ "$_lms_m" -ge $((LC_MBRS_END * 512)) ] || { LC_MBR_WHY=target_smaller; return 1; }   # before the first byte
    _lm_sig=$(_wm_sig "$1") || { LC_MBR_WHY=signature_unread; return 1; }
    [ "$_lm_sig" != "$LC_MBR_MARK" ] || { LC_MBR_WHY=source_incomplete; return 1; }
    _lms_z="$RUN_DIR/lcmbrs.$2.sec0"
    dd if="$_lms_s" bs=512 count=1 of="$_lms_z" 2>> "$LOG_FILE" || { LC_MBR_WHY=sector0_write; return 1; }
    _lms_o=""; for _lms_h in $(printf '%s' "$LC_MBR_MARK" | sed 's/../& /g'); do _lms_o="$_lms_o$(printf '\%03o' $((0x$_lms_h)))"; done
    # shellcheck disable=SC2059
    printf "$_lms_o" | dd of="$_lms_z" bs=1 seek=440 count=4 conv=notrunc 2>> "$LOG_FILE" || { LC_MBR_WHY=sector0_write; return 1; }
    dd if="$_lms_z" of="$_lms_t" bs=512 count=1 conv=notrunc,fsync 2>> "$LOG_FILE" || { LC_MBR_WHY=sector0_write; return 1; }
    [ "$(_wm_sig "$2")" = "$LC_MBR_MARK" ] || { LC_MBR_WHY=sector0_write; return 1; }   # the mark is on the target before any data
    _lm_phase copy; _lms_w=0; _lms_each "$_lms_f" _lms_put || return 1
    _lm_phase verify; _lms_v=0; _lms_each "$_lms_f" _lms_chk || return 1
    _ls_a=$(_lm_sec0 "$_lms_s"); _ls_b=$(_lm_sec0 "$_lms_t")
    if [ -z "$_ls_a" ] || [ "$_ls_a" != "$_ls_b" ]; then LC_MBR_WHY=readback_differs; return 1; fi
    mbr_parts_read "$2" "$_lms_f.back" || { LC_MBR_WHY=table_differs; return 1; }   # the table the target now holds, read the way the source's was
    if [ "$(sed '/^sig /d' "$_lms_f.back")" != "$(sed '/^sig /d' "$_lms_f.tab")" ]; then
        log "$2: the MBR table of $2 is not the table of $1 -- the target stays marked incomplete"; LC_MBR_WHY=table_differs; return 1
    fi
    writemark_mbr_clear "$2" "$_lm_sig" || { LC_MBR_WHY=mark_not_cleared; return 1; }
    rm -f "$_lms_z"
}
