# sgdiskq.sh -- #4515: a disk whose GPT header is damaged on ONE side (a valid copy on the other) makes every
# `sgdisk -p` and `sgdisk -i N` print the same twelve-line warning block. The local clone reads a table with one
# -p and two -i per partition, so cloner 1 drawer 3 (sdc, 01/12) wrote 44 such blocks into one run's log and
# drowned the lines around it. POSIX sh (busybox ash).
#
# `sgdisk` here is a function that shadows the binary for the READS only (-p, -i); every other call (-n, -d,
# --zap-all, -o ...) is the binary, untouched. It does not hide the damage (principle 5):
#   * the first time per disk per scan: ONE log line with the reason, which side, and what sgdisk said;
#   * the mark is a file, $LC/inv/<dev>.gpt = "main" | "backup" (the side that is damaged), so whoever asks
#     "was this table read from a copy?" finds it -- the table is NOT reported as simply fine;
#   * stdout and the return code are sgdisk's own; any stderr line that is not part of that block goes to
#     the log exactly as before (a real error is never condensed).
# $LC/inv is emptied at the start of each scan (lc_inventory), which is what makes "once per scan" true.

sgdisk() {
    case "$1" in -p|-i) ;; *) command sgdisk "$@"; return ;; esac
    _sq_e="${RUN_DIR:-${TMPDIR:-/tmp}}/sgdisk.err.$$"
    command sgdisk "$@" 2> "$_sq_e"; _sq_rc=$?
    if grep -q 'invalid .* GPT header' "$_sq_e" 2>/dev/null; then
        for _sq_n in "$@"; do :; done   # the node is the last argument
        _sq_dev=${_sq_n##*/}; _sq_d="${LC:-${RUN_DIR:-${TMPDIR:-/tmp}}/lc}/inv"
        _sq_side=main; grep -q 'invalid backup GPT header' "$_sq_e" && _sq_side=backup
        if mkdir -p "$_sq_d" 2>/dev/null && [ ! -e "$_sq_d/$_sq_dev.gpt" ]; then
            echo "$_sq_side" > "$_sq_d/$_sq_dev.gpt"
            _sq_why=$(grep -E '^Caution: invalid|^Warning: Invalid CRC|^Invalid partition data' "$_sq_e"                 | sed -e 's/^Caution: //' -e 's/^Warning: //' -e 's/; regenerating.*//' -e 's/; loaded .*//' | tr '
' '|' | sed -e 's/|$//' -e 's/|/; /g')
            # log() also echoes to the console; this one belongs to the log only (stderr is the caller's log redirect)
            log "$_sq_dev: the $_sq_side GPT header is damaged and the other copy is valid -- sgdisk read the copy and did not repair it ($_sq_why); said once for this disk in this scan" > /dev/null
        fi
        # what is not part of that block (a real error) goes to the log as it was
        grep -v -E '^$|invalid (main|backup) GPT header|^from (backup|main header)!|^Warning[:!] (Invalid CRC|Main and backup|(Main|Backup) partition table CRC|One or more CRCs)|recovery & transformation|^instead of (main|backup)|^(Main|Backup) (header|partition table): |^Invalid partition data' "$_sq_e" >&2 || :
    else
        cat "$_sq_e" >&2
    fi
    rm -f "$_sq_e"
    return "$_sq_rc"
}
