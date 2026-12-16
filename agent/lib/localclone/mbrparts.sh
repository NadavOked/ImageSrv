# mbrparts.sh -- #2018 stage 2, slice 1: the partition table of an MBR disk, READ ONLY. POSIX sh (busybox ash).
#
# mbr_parts_read <disk> <outfile>: sector 0, and the EBR chain behind an extended entry, into one list. Nothing is written
# to the disk. 512-byte sectors only (the local clone refuses the rest before it gets here). <outfile> gets, one a line:
#   sig <8 hex>                                  the disk signature (bytes 440-443), as the disk holds it
#   part <n> <boot 0|1> <type 2 hex> <start LBA> <sectors>   n = 1-4 for a primary entry, 5.. for a logical, in chain order
# An extended entry (05, 0f, 85) is not listed itself: its chain is. A logical partition's start is ABSOLUTE: its own EBR's
# LBA plus the relative start in that EBR. The link to the next EBR is relative to the extended partition's FIRST sector.
# (Copying the chain in bytes to a disk whose partitions moved is the silent break #2018 forbids; this reads, it does not copy.)
#
# rc 0 = read in full. Otherwise $MBR_PARTS_WHY is a token and <outfile> is empty (a table read half is no table):
#   sector0_unread | bad_magic | ebr_unread | ebr_bad_magic | ebr_loop | ebr_too_long
# Not wired to a screen or a copy yet (the smart MBR is built on it); sourced by imagesrv-agent for the load gate.

# shellcheck disable=SC2034,SC2046,SC2015   # MBR_PARTS_WHY is the caller's; `set -- $(_mp_entry ...)` splits on purpose
MBR_PARTS_MAX_EBR="${MBR_PARTS_MAX_EBR:-128}"

_mp_sector() {
    # $1 = disk node, $2 = LBA -> 1024 hex digits on stdout; rc 1 = not a whole sector read.
    _mp_h=$(dd if="$1" bs=512 skip="$2" count=1 2>/dev/null | od -An -v -tx1 | tr -d ' \n')
    [ "${#_mp_h}" = 1024 ] || return 1
    printf '%s' "$_mp_h"
}

_mp_le() {
    # $1 = 8 hex digits, 4 bytes little-endian -> the number
    echo $((0x$(printf '%s' "$1" | cut -c7-8)$(printf '%s' "$1" | cut -c5-6)$(printf '%s' "$1" | cut -c3-4)$(printf '%s' "$1" | cut -c1-2)))
}

_mp_entry() {
    # $1 = the sector's hex, $2 = entry 0-3 -> "boot type start sectors"
    _mp_o=$((893 + $2 * 32))   # entry at byte 446 + 16n, one-based hex column
    _mp_e=$(printf '%s' "$1" | cut -c"$_mp_o"-$((_mp_o + 31)))
    _mp_b=0; [ "$(printf '%s' "$_mp_e" | cut -c1-2)" != 80 ] || _mp_b=1
    echo "$_mp_b $(printf '%s' "$_mp_e" | cut -c9-10) $(_mp_le "$(printf '%s' "$_mp_e" | cut -c17-24)") $(_mp_le "$(printf '%s' "$_mp_e" | cut -c25-32)")"
}

_mp_bad() { MBR_PARTS_WHY=$1; rm -f "$_mp_f"; }   # the token; the half-read list goes, the empty output stays

_mp_is_ext() { case "$1" in 05|0f|85) return 0 ;; esac; return 1; }

mbr_parts_read() {
    # $1 = disk name (under $DEVROOT), $2 = the output file.
    MBR_PARTS_WHY=""; _mp_d="$DEVROOT/$1"; _mp_out=$2; _mp_f="$2.part"; : > "$_mp_out"; : > "$_mp_f"   # `set --` below takes $1/$2
    _mp_s=$(_mp_sector "$_mp_d" 0) || { _mp_bad sector0_unread; return 1; }
    [ "$(printf '%s' "$_mp_s" | cut -c1021-1024)" = 55aa ] || { _mp_bad bad_magic; return 1; }
    echo "sig $(printf '%s' "$_mp_s" | cut -c881-888)" >> "$_mp_f"
    _mp_ext=""; _mp_i=0
    while [ "$_mp_i" -lt 4 ]; do
        _mp_i=$((_mp_i + 1)); set -- $(_mp_entry "$_mp_s" $((_mp_i - 1)))
        [ "$2" != 00 ] && [ "$4" -gt 0 ] || continue
        if _mp_is_ext "$2"; then [ -n "$_mp_ext" ] || _mp_ext=$3; continue; fi   # the first extended entry; its chain is read below
        echo "part $_mp_i $1 $2 $3 $4" >> "$_mp_f"
    done
    _mp_n=4; _mp_lba=$_mp_ext; _mp_k=0
    while [ -n "$_mp_lba" ]; do
        _mp_k=$((_mp_k + 1)); [ "$_mp_k" -le "$MBR_PARTS_MAX_EBR" ] || { _mp_bad ebr_too_long; return 1; }
        _mp_s=$(_mp_sector "$_mp_d" "$_mp_lba") || { _mp_bad ebr_unread; return 1; }
        [ "$(printf '%s' "$_mp_s" | cut -c1021-1024)" = 55aa ] || { _mp_bad ebr_bad_magic; return 1; }
        set -- $(_mp_entry "$_mp_s" 0)
        if [ "$2" != 00 ] && [ "$4" -gt 0 ]; then _mp_n=$((_mp_n + 1)); echo "part $_mp_n $1 $2 $((_mp_lba + $3)) $4" >> "$_mp_f"; fi
        set -- $(_mp_entry "$_mp_s" 1)
        if [ "$2" = 00 ] || [ "$4" -eq 0 ]; then _mp_lba=""; continue; fi   # no link: the chain ends
        _mp_next=$((_mp_ext + $3))
        [ "$_mp_next" -gt "$_mp_lba" ] || { _mp_bad ebr_loop; return 1; }   # a link that goes back (or stays) never ends
        _mp_lba=$_mp_next
    done
    mv "$_mp_f" "$_mp_out"
}
