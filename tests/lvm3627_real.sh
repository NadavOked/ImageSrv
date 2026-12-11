#!/bin/bash
# #3627 -- capture-prepare and restore-prepare of agent/lib/lvm on REAL LVM (loop devices), as root.
# $1 = a scratch directory, $2 = the repo's agent/lib. Prints "OK <name>" per proof and "FAIL <name>" per failure.
# The source VG is never activated by the code under test: it is activated here only to build the source, then
# deactivated, and the proof that the root filesystem arrived is made by activating the RESTORED copy afterwards.
W=$1; A=$2; VG=lvm3627t
export RUN_DIR=$W/run LOG_FILE=$W/log DEVROOT=/dev
fail=0
ok()   { echo "OK $1"; }
bad()  { echo "FAIL $1"; fail=1; }
chk()  { if eval "$2"; then ok "$1"; else bad "$1"; fi; }
rcok() { r=$?; if [ "$r" -eq 0 ]; then ok "$1"; else bad "$1"; fi; }
cleanup() {
    for n in $(dmsetup ls 2>/dev/null | awk '$1 ~ /^isv-[st]-sd[xyz]-/ { print $1 }'); do dmsetup remove --retry "$n" 2>/dev/null; done
    vgchange -an $VG >/dev/null 2>&1; vgremove -ff $VG >/dev/null 2>&1
    for l in $(losetup -j "$W/src.img" -O NAME -n 2>/dev/null) $(losetup -j "$W/dst.img" -O NAME -n 2>/dev/null); do losetup -d "$l" 2>/dev/null; done
    return 0
}
trap cleanup EXIT
mkdir -p "$W/run/targets" "$W/mnt"
log() { echo "log: $*" >> "$W/log"; }
node_is_block() { [ -b "$1" ]; }
. "$A/lvm/lvmgate.sh"; . "$A/lvm/lvmprobe.sh"; . "$A/lvm/lvmnode.sh"; . "$A/lvm/lvmcapture.sh"; . "$A/lvm/lvmrestore.sh"; . "$A/lvm/lvmgrow.sh"
. "$A/restore/restore.sh"
cleanup

# ---- the source disk: ESP + /boot-like + a PV with root (ext4, data) and a swap of two segments
truncate -s 300M "$W/src.img"; S=$(losetup -f --show -P "$W/src.img")
sgdisk -n1:2048:+20M -t1:EF00 -n2:0:+20M -n3:0:0 -t3:8E00 "$S" >/dev/null; partx -u "$S"; sleep 1
pvcreate -ff -y "${S}p3" >/dev/null 2>&1; vgcreate $VG "${S}p3" >/dev/null 2>&1
lvcreate -n swap -l 4 $VG >/dev/null 2>&1; lvcreate -n root -l 20 $VG >/dev/null 2>&1; lvextend -l +3 $VG/swap >/dev/null 2>&1
head -c 83886080 /dev/urandom > "$W/root.bin"; dd if="$W/root.bin" of=/dev/$VG/root bs=1M 2>/dev/null   # the whole LV (80 MiB) is random: a node over the wrong sectors differs
mkswap -U 11111111-2222-3333-4444-555555555555 /dev/$VG/swap >/dev/null
SRC_SHA=$(dd if=/dev/$VG/root bs=1M 2>/dev/null | sha256sum | cut -c1-64); export SRC_SHA   # read by the eval in chk, which shellcheck cannot see
vgchange -an $VG >/dev/null 2>&1; sync

# ---- capture side. MAP: this harness's disk is a loop device, so partition N is ${S}pN
partition_node() { [ -f "$RUN_DIR/targets/$1/lvm.nodes" ] && _pn=$(lvm_node "$1" "$2") && { echo "$_pn"; return 0; }; [ "$2" -le 128 ] || return 1; echo "$MAP$2"; }
MAP=${S}p
rsn=$(lvm_capture_reason 3 "${S}p3"); export rsn
chk reason-is-empty '[ -z "$rsn" ]'
chk layout-kept '[ -s "$RUN_DIR/lvm.layout.3" ]'
lvm_capture_prepare sdx; rcok prepare-rc0
chk two-volume-rows '[ "$(wc -l < "$RUN_DIR/lvm.rows")" -eq 2 ]'
chk swap-has-two-segments 'grep -q "\"lv\":\"swap\".*\"segments\":\[\[0,[0-9]*,[0-9]*\],\[[0-9]*,[0-9]*,[0-9]*\]\]" "$RUN_DIR/lvm.vols"'
R129=$(partition_node sdx 129); R130=$(partition_node sdx 130); R3=$(partition_node sdx 3); export R129 R130 R3
chk root-node-reads-the-lv '[ "$(dd if="$R129" bs=1M 2>/dev/null | sha256sum | cut -c1-64)" = "$SRC_SHA" ]'
chk swap-node-is-swap '[ "$(blkid -o value -s TYPE "$R130")" = swap ]'
chk head-node-is-pe-start '[ "$(blockdev --getsz "$R3")" -eq 2048 ]'
chk source-nodes-read-only '[ "$(blockdev --getro "$R129")" = 1 ]'
dd if="$R3" of="$W/stream.3" bs=1M 2>/dev/null; dd if="$R129" of="$W/stream.129" bs=1M 2>/dev/null
PJ='{"index":3,"role":"data","fs":"LVM2_member","file":"p3","sha256":"aa"},{"index":129,"role":"linux","fs":"ext4","file":"p129","sha256":"bb"},{"index":130,"role":"linux","fs":"swap","file":null,"sha256":null}'
lvm_capture_json "$PJ"; rcok json-rc0
echo "{\"partitions\":[$PJ]$LVM_SECTION_JSON}" > "$W/manifest.json"
chk section-has-both-volumes '[ "$(jq ".lvm.volumes | length" "$W/manifest.json")" = 2 ]'
lvm_capture_release sdx; rcok release-rc0
chk no-node-left-after-capture '! dmsetup ls | grep -q isv-s-sdx'
losetup -d "$S"

# ---- restore side: a bigger disk, same table, the streams written back through our nodes
truncate -s 400M "$W/dst.img"; T=$(losetup -f --show -P "$W/dst.img")
sgdisk -n1:2048:+20M -t1:EF00 -n2:0:+20M -n3:0:0 -t3:8E00 "$T" >/dev/null; partx -u "$T"; sleep 1
MAP=${T}p
dd if="$W/stream.3" of="${T}p3" bs=1M conv=notrunc 2>/dev/null
lvm_agent_view "$W/manifest.json"; rcok view-rc0
chk view-took-the-rows-out '[ "$(jq ".partitions | length" "$W/manifest.json")" = 1 ]'
lvm_restore_prepare sdy "$W/manifest.json"; rcok restore-prepare-rc0
chk restore-nodes-rw '[ "$(blockdev --getro "$(partition_node sdy 129)")" = 0 ]'
dd if="$W/stream.129" of="$(partition_node sdy 129)" bs=1M 2>/dev/null
mkswap -U 11111111-2222-3333-4444-555555555555 "$(partition_node sdy 130)" >/dev/null
lvm_release sdy; rcok restore-release-rc0
chk no-node-left-after-restore '! dmsetup ls | grep -q isv-t-sdy'
sync
# a node over a PV that is too small is refused, and nothing stays
truncate -s 8M "$W/tiny.img"; Z=$(losetup -f --show "$W/tiny.img")
MAP=${Z}; partition_node() { [ -f "$RUN_DIR/targets/$1/lvm.nodes" ] && _pn=$(lvm_node "$1" "$2") && { echo "$_pn"; return 0; }; echo "$Z"; }
lvm_restore_prepare sdz "$W/manifest.json"; r=$?; chk too-small-pv-refused '[ $r -ne 0 ] && [ -n "$LVM_ERROR" ]'
chk too-small-leaves-no-node '! dmsetup ls | grep -q isv-t-sdz'
losetup -d "$Z"
# the proof that counts: the restored copy is a VG the stock tools activate, and the root filesystem is the source's
vgscan >/dev/null 2>&1; vgchange -ay $VG >/dev/null 2>&1
DST_SHA=$(dd if=/dev/$VG/root bs=1M 2>/dev/null | sha256sum | cut -c1-64); export DST_SHA
chk root-bytes-equal-source '[ -n "$DST_SHA" ] && [ "$DST_SHA" = "$SRC_SHA" ]'
chk swap-uuid-kept '[ "$(blkid -o value -s UUID /dev/$VG/swap)" = 11111111-2222-3333-4444-555555555555 ]'

# ---- #5127: the grow after the stream, on the restored disk (its PV partition is wider than the PV head says)
vgchange -an $VG >/dev/null 2>&1
MAP=${T}p
partition_node() { [ -f "$RUN_DIR/targets/$1/lvm.nodes" ] && _pn=$(lvm_node "$1" "$2") && { echo "$_pn"; return 0; }; [ "$2" -le 128 ] || return 1; echo "$MAP$2"; }
lvm_restore_prepare sdy "$W/manifest.json"; rcok grow-prepare-rc0
OLD_SZ=$(blockdev --getsz "$(partition_node sdy 129)"); export OLD_SZ
grow_filesystem() { GROWFS_GOT="$1 $2"; export GROWFS_GOT; return 0; }   # the root LV of this harness is random bytes, not a filesystem: the filesystem step is stubbed, the LVM steps are real
lvm_grow sdy 3 "$W/manifest.json"; rcok grow-rc0
NEW_SZ=$(blockdev --getsz "$(partition_node sdy 129)"); export NEW_SZ
chk root-node-is-longer '[ "$NEW_SZ" -gt "$OLD_SZ" ]'
chk grow-asked-for-the-filesystem-of-the-root-node 'case "$GROWFS_GOT" in "ext4 /dev/mapper/isv-t-sdy-129") true ;; *) false ;; esac'
chk grow-kept-the-root-bytes '[ "$(dd if="$(partition_node sdy 129)" bs=1M count=80 2>/dev/null | sha256sum | cut -c1-64)" = "$SRC_SHA" ]'
chk grow-rebuilt-every-node '[ "$(wc -l < "$RUN_DIR/targets/sdy/lvm.nodes")" -eq 2 ]'
lvm_release sdy; rcok grow-release-rc0
chk no-node-left-after-grow '! dmsetup ls | grep -q isv-t-sdy'
vgscan >/dev/null 2>&1
chk stock-lvm-sees-the-bigger-root '[ "$(lvs --noheadings --nosuffix --units s -o lv_size $VG/root 2>/dev/null | tr -d " ")" = "$NEW_SZ" ]'
exit $fail
