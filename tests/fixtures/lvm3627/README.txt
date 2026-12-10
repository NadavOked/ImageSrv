#3627 fixtures. rocky9-*.txt = the output of
  lvm pvs|vgs|lvs --segments --noheadings --nosuffix --units s --separator '|' -o <fields in lvmprobe.sh>
for the Rocky 9.9 VM of 20/11/2026 (VMware, one 20GiB disk, VG rlm_rocky3627 = root xfs + swap), transcribed by hand
from lab/lvm3627/raw/A-hostname (pvs/vgs/lvs in bytes, converted to 512-byte sectors; the dmsetup table of that VM
is "0 34414592 linear 8:3 4196352" for root and "0 4194304 linear 8:3 2048" for swap -- the test checks it).
Not produced by this code: the listings were never re-collected in this exact format on a VM.
