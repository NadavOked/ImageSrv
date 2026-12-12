"""#5231 -- a logical volume skipped on a resume is counted by the screen like a partition is.

``lc_resume_split`` (lcresume.sh, #5212) takes a partition off the stream when the target already holds it, and writes
the bytes the screen's counter would have got from the stream into ``bytes.<idx>``. It read them from ``.partitions``
only, but an LVM source's volumes (index 129 and up) are in the manifest's ``.lvm.volumes`` -- so a volume that was
skipped for being identical never reached the counter, and the screen showed less "copied" than the drive holds.

The real ``lc_resume_split`` runs here on the harness of test_lc_resume_2528 (disks are files, ``fanout --readback`` hashes
in 4KiB chunks). The only stand-ins are the two lookups of an LV's device node (``partition_node``, ``lc_src_node``): the
nodes of LVs come from device-mapper, which a test has no use for; the lookup under test is the manifest's.
"""

from __future__ import annotations

from test_lc_resume_2528 import GUID, MARK, SIZES, Box, data, table
from test_lc_resume_2528 import pytestmark  # noqa: F401  (the same requirements: bash, jq, md5sum, seq)

LV = 129
LV_BYTES = 8192


class LvmBox(Box):
    """The 2528 box with one logical volume in ``.lvm.volumes``, as lvm_agent_view leaves the manifest (its row's fields on it)."""

    def manifest(self) -> str:
        plain = super().manifest()
        volume = (f'{{"index":{LV},"lv":"root","vg":"vg0","pv_index":3,"fs":"{self.fs}","size_bytes":{LV_BYTES},'
                  f'"used_bytes":{LV_BYTES},"file":"local:lv{LV}","sha256":null,"segments":[[0,16,0]]}}')
        return plain[:-1] + f',"lvm":{{"volumes":[{volume}]}}}}'

    def volume(self, name: str, whole: bool) -> None:
        lv = data(1)[:LV_BYTES]
        (self.dev / f"sdc-lv{LV}").write_bytes(lv)
        (self.dev / f"{name}-lv{LV}").write_bytes(lv if whole else b"\0" * LV_BYTES)


def counted(tmp_path, *, whole: bool) -> str:
    """lc_resume_split on the volume, for a target that carries the mark and this clone's table. What the screen would count."""
    b = LvmBox(tmp_path)
    b.target("sda", done=(1, 2, 3))
    b.volume("sda", whole)
    steps = ('lc_resume_arm sda; cp "$STUB_BOX/new.sda" "$STUB_BOX/table.sda"; lc_resume_decide sda; '
             'partition_node() { echo "$DEVROOT/$1-lv$2"; }; lc_src_node() { partition_node "$1" "$2"; }; '
             f'lc_resume_split {LV} dd sdc {LV_BYTES} sda; '
             f'echo "need=[$LC_RESUME_NEED]"; echo "lv=$(cat "$LC/run/bytes.{LV}" 2>/dev/null)"; '
             'lc_resume_split 1 dd sdc 12288 sda; echo "p1=$(cat "$LC/run/bytes.1" 2>/dev/null)"; ')
    out, _calls = b.go(["sda"], steps=steps)
    return out


def test_a_volume_that_is_the_same_on_the_target_is_counted(tmp_path):
    out = counted(tmp_path, whole=True)
    assert "need=[]" in out, out                      # the volume was taken off the stream
    assert f"lv={LV_BYTES}\n" in out, out             # ...and the counter has its bytes
    assert f"p1={SIZES[1]}\n" in out, out             # control: a plain partition was counted the same way, in the same run


def test_a_volume_that_differs_is_not_counted_and_stays_on_the_stream(tmp_path):
    out = counted(tmp_path, whole=False)
    assert "need=[ sda]" in out, out
    assert "lv=\n" in out, out                        # streamed volumes are counted by the stream, not here
    assert f"p1={SIZES[1]}\n" in out, out
