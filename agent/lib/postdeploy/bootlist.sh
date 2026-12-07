# bootlist.sh -- every UEFI Boot#### entry, and which of them are dead, in the hello (#2231).
# POSIX sh (busybox ash). Loaded after bootorphans.sh; build_hello (sysinfo.sh) calls it.
#
# bootorphans_scan only runs after a restore and writes a local file; the console's machine
# card needs the whole table of a machine that has been up for a month. This prints the hello's
# fragment, READ ONLY:
#   ,"boot_entries":{"state":"ok","order":["0001","0000"],
#                    "entries":[{"num":"0003","label":"ubuntu","active":true,"kind":"disk",
#                                "partuuid":"..." | null,"dead":true | false | null}]}
#   ,"boot_entries":{"state":"unchecked","reason":"..."}   efibootmgr could not be read
#   ,"boot_entries":{"state":"skipped","reason":"no_efivars"}
# "dead" is the verdict of bootorphans.sh (_bo_find), on positive evidence only: true = its
# PARTUUID is on no partition and every partition was read; false = it is on one; null = the
# partitions could not all be read, so nobody knows (never folded into false or true -- principle 5).
# Entries come out in the order efibootmgr prints them, at most BOOTLIST_MAX.
#
# The answer is kept in $RUN_DIR/bootlist.cache for BOOTLIST_TTL_MIN minutes: a hello is a poll,
# and efibootmgr plus a blkid per partition is not for every 15 seconds. A scan or a clean
# (bootorphans.sh) removes the cache, so the next hello tells the table as it is then.

BOOTLIST_MAX="${BOOTLIST_MAX:-40}"
BOOTLIST_TTL_MIN="${BOOTLIST_TTL_MIN:-10}"

_bl_state() {
    # $1 = state, $2 = reason (may be empty)
    printf ',"boot_entries":{"state":"%s","reason":"%s"}' "$1" "$(json_escape "$2")"
}

_bl_entries() {
    # stdin: efibootmgr -v. Prints "NUM|A|kind|partuuid|label", A = 1 for an active entry.
    awk -v max="$BOOTLIST_MAX" '
        /^Boot[0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f]/ {
            if (++seen > max) next
            num = toupper(substr($0, 5, 4)); rest = substr($0, 9)
            act = (substr(rest, 1, 1) == "*") ? 1 : 0; sub(/^\*? */, "", rest)
            t = index(rest, "\t"); label = (t ? substr(rest, 1, t - 1) : rest); path = (t ? substr(rest, t + 1) : "")
            gsub(/\|/, " ", label); uuid = ""; kind = "other"
            if (match(path, /HD\([0-9]+,GPT,[0-9A-Fa-f-]+,/)) { split(substr(path, RSTART, RLENGTH), a, ","); uuid = tolower(a[3]); kind = "disk" }
            else if (index(path, "HD(") > 0) kind = "disk_mbr"
            else if (index(path, "MAC(") > 0 || index(path, "IPv4(") > 0 || index(path, "IPv6(") > 0) kind = "network"
            else if (index(path, "USB(") > 0) kind = "usb"
            print num "|" act "|" kind "|" uuid "|" label
        }'
}

_bl_build() {
    # Runs in a subshell (the caller's $( )): _bo_find's globals do not leak, and it writes its
    # own files (_bo_pfx), never the ones of a scan or a clean.
    _bo_efivars || { _bl_state skipped no_efivars; return 0; }
    _bo_pfx=bootlist; _bo_why=""; _bo_tab=""; _bo_rc=1; _bl_dead=1   # the subshell inherits the last scan's leftovers: none counts
    _bo_find && _bl_dead=0
    # _bo_find leaves the table it read in $_bo_tab even when only the PARTUUIDs could not be read;
    # a table whose efibootmgr -v failed is not a table (rc, not just "some output").
    { [ "$_bo_rc" -eq 0 ] && [ -n "$_bo_tab" ]; } || { _bl_state unchecked "${_bo_why:-efibootmgr -v gave nothing}"; return 0; }
    _bl_order=$(printf '%s\n' "$_bo_tab" | sed -n 's/^BootOrder: *//p' | tr -d ' \r' | tr 'a-f' 'A-F' | head -n 1)
    _bl_ord=""; _bl_i=$IFS; IFS=,
    for _bl_o in $_bl_order; do _bl_ord="${_bl_ord:+$_bl_ord,}\"$_bl_o\""; done
    IFS=$_bl_i
    _bl_items=""
    while IFS='|' read -r _bn _ba _bk _bu _bl; do
        [ -n "$_bn" ] || continue
        _bd=null
        if [ "$_bl_dead" -eq 0 ]; then
            grep -q "^$_bn|" "$RUN_DIR/bootlist.list"; _bg=$?
            case "$_bg" in 0) _bd=true ;; 1) _bd=false ;; *) _bd=null ;; esac   # grep rc 2 = the list could not be read: not "alive"
        fi
        _bact=false; [ "$_ba" = 1 ] && _bact=true
        _bpu=null; [ -z "$_bu" ] || _bpu="\"$_bu\""
        _bl_items="${_bl_items:+$_bl_items,}{\"num\":\"$_bn\",\"label\":\"$(json_escape "$_bl")\",\"active\":$_bact,\"kind\":\"$_bk\",\"partuuid\":$_bpu,\"dead\":$_bd}"
    done <<EOF
$(printf '%s\n' "$_bo_tab" | _bl_entries)
EOF
    _bl_why=""; [ "$_bl_dead" -eq 0 ] || _bl_why=",\"reason\":\"$(json_escape "$_bo_why")\""
    printf ',"boot_entries":{"state":"ok","order":[%s],"entries":[%s]%s}' "$_bl_ord" "$_bl_items" "$_bl_why"
}

bootlist_json() {
    _bl_c="$RUN_DIR/bootlist.cache"
    if [ -s "$_bl_c" ] && [ -n "$(find "$_bl_c" -mmin "-$BOOTLIST_TTL_MIN" 2>/dev/null)" ]; then
        cat "$_bl_c"; return 0
    fi
    _bl_out=$(_bl_build) || return 0          # a failed build adds nothing -- "no field" is "not reported"
    [ -n "$_bl_out" ] || return 0
    printf '%s' "$_bl_out" > "$_bl_c.new" && mv "$_bl_c.new" "$_bl_c" || rm -f "$_bl_c.new"
    printf '%s' "$_bl_out"
}
