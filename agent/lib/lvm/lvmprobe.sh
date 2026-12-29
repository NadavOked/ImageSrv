# lvmprobe.sh -- #3627: what an LVM physical volume holds, read without activating anything. POSIX sh.
#
#   lvm_listings PV_NODE    runs pvs/vgs/lvs on that one device (read-only, a filter that sees only it, no
#                           devices file) and sets LVM_PVS LVM_VGS LVM_SEGS. rc 0 only when all three answered.
#   lvm_layout PVS VGS SEGS pure over the three texts: where the PV head ends and where every LV lies in the PV.
#
# Listing formats (lvm ... --noheadings --nosuffix --units s --separator '|'):
#   pvs  vg_name,pv_name,pv_mda_count,pv_uuid,pe_start
#   vgs  vg_name,vg_uuid,vg_extent_size,pv_count,vg_missing_pv_count
#   lvs --segments  vg_name,lv_name,lv_attr,segtype,seg_start_pe,seg_size_pe,seg_pe_ranges,lv_uuid,lv_size
#
# lvm_layout prints, for one PV that is the whole VG:
#   vg|<vg>|<vg uuid>|<pv uuid>|<pe_start sectors>|<extent sectors>
#   seg|<lv>|<lv uuid>|<offset in the LV>|<length>|<offset in the PV>      (sectors, one per linear segment)
#   lv|<lv>|<lv uuid>|<size sectors>                                      (listing order = by name)
# rc 2 + "unknown|<why>" when the text cannot be trusted: not one PV, a VG on more PVs, a range that is not on
# this PV, a segment whose length disagrees with its range, a hole, or a sum that is not the LV size. Never a guess.

lvm_cfg() {
    # $1 = the PV node. No devices file (a restored disk has another id), and only this device is visible.
    # #5192: both names of the node pass the filter -- see _lvm_real.
    printf 'devices{use_devicesfile=0 filter=["a|^%s$|","a|^%s$|","r|.*|"]}' "$1" "$(_lvm_real "$1")"
}

_lvm_real() {
    # $1 = a node. LVM knows a device by its real path: "Cannot use <link>: device not found" for a node given through a link
    # (a test's DEVROOT, a by-id name). The real path, or the node itself when it cannot be resolved.
    _lr_p=$(readlink -f "$1" 2> /dev/null) && [ -n "$_lr_p" ] && echo "$_lr_p" || echo "$1"
}

lvm_listings() {
    _lp_cfg=$(lvm_cfg "$1")
    set -- "$1" --config "$_lp_cfg" --readonly --noheadings --nosuffix --units s --separator '|'
    _lp_dev=$(_lvm_real "$1"); shift
    LVM_PVS=$(lvm pvs "$@" -o vg_name,pv_name,pv_mda_count,pv_uuid,pe_start "$_lp_dev" 2>> "$LOG_FILE") || return 1
    LVM_VGS=$(lvm vgs "$@" -o vg_name,vg_uuid,vg_extent_size,pv_count,vg_missing_pv_count 2>> "$LOG_FILE") || return 1
    LVM_SEGS=$(lvm lvs --segments "$@" -o vg_name,lv_name,lv_attr,segtype,seg_start_pe,seg_size_pe,seg_pe_ranges,lv_uuid,lv_size 2>> "$LOG_FILE") || return 1
    [ -n "$LVM_PVS" ] && [ -n "$LVM_VGS" ] && [ -n "$LVM_SEGS" ]
}

_lvm_rows() {   # $1 = tag, $2 = text: trimmed fields, no blank lines, the tag in front
    printf '%s\n' "$2" | sed -e 's/[[:space:]]*|[[:space:]]*/|/g' -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e '/^$/d' -e "s/^/$1|/"
}

lvm_layout() {
    { _lvm_rows P "$1"; _lvm_rows V "$2"; _lvm_rows S "$3"; } | awk -F'|' '
        function bad(r) { print "unknown|" r; exit 2 }
        function fmt(x) { return sprintf("%.0f", x) }
        $1 == "P" { npv++; vg = $2; pv = $3; puid = $5; pes = $6 }
        $1 == "V" { vuid[$2] = $3; ext[$2] = $4; vpv[$2] = $5; miss[$2] = $6 }
        $1 == "S" { n++; sv[n] = $2; sl[n] = $3; sst[n] = $6; ssz[n] = $7; srg[n] = $8; sid[n] = $9; slz[n] = $10 }
        END {
            if (npv != 1) bad("expected one PV, the listing has " npv)
            if (!(vg in ext)) bad("no extent size for the VG " vg)
            if (vpv[vg] != 1 || miss[vg] != 0) bad("the VG " vg " has " vpv[vg] " PVs, " miss[vg] " missing")
            e = ext[vg]
            if (e !~ /^[0-9]+$/ || e < 1 || pes !~ /^[0-9]+$/ || puid == "") bad("extent size, pe_start or PV uuid unreadable")
            if (n < 1) bad("no logical volume segments")
            out = "vg|" vg "|" vuid[vg] "|" puid "|" pes "|" e "\n"
            for (i = 1; i <= n; i++) {
                if (sv[i] != vg) bad("a segment of another VG: " sv[i])
                if (srg[i] ~ /[ ,]/ || split(srg[i], a, ":") != 2 || a[1] != pv) bad("segment of " sl[i] " is not one range on " pv ": " srg[i])
                if (split(a[2], b, "-") != 2 || b[1] !~ /^[0-9]+$/ || b[2] !~ /^[0-9]+$/ || b[2] < b[1]) bad("range of " sl[i] " unreadable: " srg[i])
                if (sst[i] !~ /^[0-9]+$/ || ssz[i] !~ /^[0-9]+$/ || b[2] - b[1] + 1 != ssz[i]) bad("segment length of " sl[i] " disagrees with its range")
                if (!(sl[i] in seen)) { seen[sl[i]] = 1; names[++nl] = sl[i]; uid[sl[i]] = sid[i]; size[sl[i]] = slz[i]; tot[sl[i]] = 0 }
                if (sst[i] * e != tot[sl[i]]) bad("a hole or an overlap in " sl[i])
                out = out "seg|" sl[i] "|" sid[i] "|" fmt(tot[sl[i]]) "|" fmt(ssz[i] * e) "|" fmt(pes + b[1] * e) "\n"
                tot[sl[i]] += ssz[i] * e
            }
            for (i = 1; i <= nl; i++) {
                if (tot[names[i]] != size[names[i]]) bad("the segments of " names[i] " add up to " tot[names[i]] ", not " size[names[i]])
                out = out "lv|" names[i] "|" uid[names[i]] "|" fmt(size[names[i]]) "\n"
            }
            printf "%s", out
        }'
}
