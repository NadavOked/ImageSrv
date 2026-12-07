"""#4789 -- a partition file called `manifest.json` is refused when the pull order is parsed, before the disk is touched.

`peer_pull._enter` writes the manifest into the staging folder as `manifest.json` *after* every partition file passed its
sha256. A manifest that named a partition file `manifest.json` therefore had that file downloaded, verified, and then
overwritten by the manifest itself: an image with a verified-but-missing partition entered the library (principle 6 had
already said yes). `ImageLibrary._validate` and `safe_partition_filename` do not refuse the name (a reserved name is not an
unsafe path), so the check is in `_parse`, the one place that reads the order.

`_parse` is a pure function of the order: no server, no TLS, no disk. Not covered here: the whole pull over mTLS
(tests/test_peer_pull_1233.py, which needs pyOpenSSL).
"""

from __future__ import annotations

import copy

import pytest

from conftest import MANIFEST_256

from server.interserver import peer_grants, peer_pull

IMAGE = MANIFEST_256["id"]


def _order(**over) -> dict:
    body = {"image_id": IMAGE, "transfer_id": "a" * 32, "location_id": "loc_local",
            "token": peer_grants.PREFIX + "c" * 64,
            "source": {"url": "https://127.0.0.1:7700", "spki": "d" * 64},
            "manifest": copy.deepcopy(MANIFEST_256), "total_bytes": 1000, "deadline_seconds": 60}
    body.update(over)
    return body


def _refused(body: dict) -> peer_pull.PeerPullError:
    with pytest.raises(peer_pull.PeerPullError) as err:
        peer_pull._parse(IMAGE, body)
    return err.value


def test_a_clean_order_is_accepted():
    """Control: the order the tests below spoil parses, so a refusal below is about the file name and nothing else."""
    req = peer_pull._parse(IMAGE, _order())
    assert [p["file"] for p in req["parts"]] == ["p1.esp.pcl.zst", "p3.win.pcl.zst"]


@pytest.mark.parametrize("name", ["manifest.json", "Manifest.JSON"])
def test_a_partition_file_named_manifest_json_is_refused_with_400(name):
    body = _order()
    body["manifest"]["partitions"][1]["file"] = name
    err = _refused(body)
    assert (err.status, err.code) == (400, "peer_bad_request")
    assert "manifest.json" in err.detail.lower()


def test_a_name_that_only_contains_manifest_json_is_still_a_partition_file():
    """Control: the reserved name is the whole name, not a substring."""
    body = _order()
    body["manifest"]["partitions"][1]["file"] = "p3.manifest.json.pcl.zst"
    assert peer_pull._parse(IMAGE, body)["parts"][1]["file"] == "p3.manifest.json.pcl.zst"
