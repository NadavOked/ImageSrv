"""#2527 (Nadav 02/12: "yes, I want it like Clonezilla, FOG"): an image captured from a dying
disk may enter the library with some ranges unread -- **marked** as partial, with the **map of
the unread ranges** kept in its manifest.

What was true before: nothing on the server knew the words. A manifest that carried
``unread_ranges`` passed every check (unknown fields are tolerated), entered the library, and the
console listed it like a whole image -- an image with holes, unmarked (principle 4). And the agent
refuses such a source before it uploads a byte (``capture.sh``: partclone fails, ``source_disk``).

What is pinned here, by running the server (the agent half is NOT here -- see the PR):

* a manifest whose partition carries ``unread_ranges`` enters the library; the server writes
  ``"partial": true`` into manifest.json (derived from the map, never believed), the map is kept
  byte for byte, the console list says ``partial`` per partition, the journal says it in Hebrew;
* a whole image says nothing -- no flag, no journal line, ``partial == []``;
* principle 6 is not relaxed: the sha256 still has to match what was written (it vouches for the
  stream, not for the disk), so a partial image with a wrong digest does not enter;
* a malformed map is refused by name, at the PUT, and nothing enters the library: an empty list,
  a range that is not three whole numbers, off a sector, past the end of the partition, out of
  order, touching its neighbour, on a partition with no stream file, a flag that contradicts the map.
"""

from __future__ import annotations

import copy
import json
import time

import pytest

pytest.importorskip("fastapi")

from conftest import MANIFEST_256, write_image  # noqa: E402
from test_capture import PART_A, PART_B, do_capture, make_task, manifest_for, setup_build_machine, sha  # noqa: E402

RANGES = [[1048576, 4096, 5], [9437184, 1048576, 5]]   # 4 KiB and 1 MiB unread, errno 5 (EIO)
UNREAD = 4096 + 1048576


def _partial_manifest(ranges=RANGES, **extra):
    manifest = manifest_for()
    manifest["partitions"][1]["unread_ranges"] = copy.deepcopy(ranges)
    manifest.update(extra)
    return manifest


def _capture(server, manifest, files=None):
    mac = setup_build_machine(server)
    created = make_task(server, mac).json()
    response = do_capture(server, created["id"], manifest=manifest, files=files)
    return created, response


def _state(server, task_id):
    return server["ctx"].conn.execute("SELECT state FROM tasks WHERE id = ?", (task_id,)).fetchone()["state"]


def test_a_partial_capture_enters_the_library_marked_with_its_map(server, images_root):
    created, response = _capture(server, _partial_manifest())
    assert response.status_code == 202, response.text
    assert _state(server, created["id"]) == "done"

    folder = images_root / created["image_id"]
    on_disk = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert on_disk["partial"] is True
    assert on_disk["partitions"][1]["unread_ranges"] == RANGES        # the map, as the agent wrote it
    assert "unread_ranges" not in on_disk["partitions"][0]            # the ESP was read whole: absent, not []
    assert (folder / "p3.windows.pcl.zst").read_bytes() == PART_B     # the stream is untouched


def test_the_console_list_says_which_partitions_have_holes_and_how_many_bytes(server):
    created, response = _capture(server, _partial_manifest())
    assert response.status_code == 202, response.text
    rows = {i["id"]: i for i in server["admin"].get("/api/console/images").json()}
    assert rows[created["image_id"]]["partial"] == [{"index": 3, "ranges": 2, "unread_bytes": UNREAD}]


def test_the_journal_says_it_in_hebrew_and_orange(server):
    from server.console import journal_he

    created, response = _capture(server, _partial_manifest())
    assert response.status_code == 202, response.text
    # #4968: the verify thread sets the task `done` and only then writes the journal (capture.py) -- `wait_verified`
    # returns between the two, so the line is waited for (a deadline, not a sleep): never there = the assertion below
    deadline = time.monotonic() + 15
    while True:
        lines = [r["detail"] for r in server["ctx"].conn.execute(
            "SELECT detail FROM journal WHERE event = 'capture_partial'")]
        if lines or time.monotonic() > deadline:
            break
        time.sleep(0.02)
    assert len(lines) == 1 and created["image_id"] in lines[0], lines
    assert f"מחיצה 3: 2 טווחים, {UNREAD} בייט" in lines[0] and "חלקי" in lines[0], lines
    assert journal_he.severity("capture_partial") == "warn"
    assert "חלקי" in journal_he.EVENTS_HE["capture_partial"]


def test_a_whole_capture_says_nothing_about_holes(server, images_root):
    created, response = _capture(server, manifest_for())
    assert response.status_code == 202, response.text
    on_disk = json.loads((images_root / created["image_id"] / "manifest.json").read_text(encoding="utf-8"))
    assert "partial" not in on_disk and all("unread_ranges" not in p for p in on_disk["partitions"])
    rows = {i["id"]: i for i in server["admin"].get("/api/console/images").json()}
    assert rows[created["image_id"]]["partial"] == []
    assert server["ctx"].conn.execute("SELECT COUNT(*) FROM journal WHERE event = 'capture_partial'").fetchone()[0] == 0


def test_the_digest_still_has_to_match_what_was_written(server, images_root):
    """Principle 6: "partial" is not "unchecked". The sha256 vouches for the stream that arrived."""
    manifest = _partial_manifest()
    manifest["partitions"][1]["sha256"] = sha(b"not what the agent sent")
    created, response = _capture(server, manifest)
    assert response.status_code == 400, response.text
    assert "sha256 mismatch" in response.json()["detail"]
    assert not (images_root / created["image_id"]).exists()
    assert _state(server, created["id"]) == "failed"


def test_an_agent_that_declares_the_flag_itself_is_accepted_when_it_agrees_with_its_map(server, images_root):
    created, response = _capture(server, _partial_manifest(partial=True))
    assert response.status_code == 202, response.text
    assert json.loads((images_root / created["image_id"] / "manifest.json").read_text(encoding="utf-8"))["partial"] is True


def _swap_part(ranges):
    return {"index": 2, "type_guid": manifest_for()["partitions"][1]["type_guid"], "role": "swap", "fs": "swap",
            "start_sector": 1000000, "size_bytes": 1048576, "used_bytes": 0, "file": None, "sha256": None,
            "unread_ranges": ranges}


REFUSED = {
    "an empty list": ({"unread_ranges": []}, "non-empty list"),
    "not a list": ({"unread_ranges": "5"}, "non-empty list"),
    "two numbers": ({"unread_ranges": [[4096, 4096]]}, "not [start, length, errno]"),
    "a decimal": ({"unread_ranges": [[4096.0, 4096, 5]]}, "not [start, length, errno]"),
    "a boolean": ({"unread_ranges": [[True, 4096, 5]]}, "not [start, length, errno]"),
    "an object": ({"unread_ranges": [{"start": 0, "length": 512, "errno": 5}]}, "not [start, length, errno]"),
    "a start off a sector": ({"unread_ranges": [[100, 512, 5]]}, "malformed"),
    "a length off a sector": ({"unread_ranges": [[512, 100, 5]]}, "malformed"),
    "a zero length": ({"unread_ranges": [[512, 0, 5]]}, "malformed"),
    "a negative start": ({"unread_ranges": [[-512, 512, 5]]}, "malformed"),
    "errno 0": ({"unread_ranges": [[512, 512, 0]]}, "malformed"),
    "past the end of the partition": ({"unread_ranges": [[254803968000 - 512, 1024, 5]]}, "past the end"),
    "out of order": ({"unread_ranges": [[8192, 512, 5], [512, 512, 5]]}, "not sorted and separate"),
    "overlapping": ({"unread_ranges": [[512, 1024, 5], [1024, 512, 5]]}, "not sorted and separate"),
    "touching (should have been merged)": ({"unread_ranges": [[512, 512, 5], [1024, 512, 5]]}, "not sorted and separate"),
    "more than the cap": ({"unread_ranges": [[i * 1024, 512, 5] for i in range(20001)]}, "over the 20000"),
}


@pytest.mark.parametrize("what", sorted(REFUSED))
def test_a_malformed_map_is_refused_by_name_and_nothing_enters(server, images_root, what):
    changes, words = REFUSED[what]
    manifest = manifest_for()
    manifest["partitions"][1].update(copy.deepcopy(changes))
    created, response = _capture(server, manifest)
    assert response.status_code == 400, (what, response.text)
    assert words in response.json()["detail"], (what, response.json())
    assert not (images_root / created["image_id"]).exists()
    assert _state(server, created["id"]) == "failed"


def test_a_partition_with_no_stream_file_cannot_have_a_map(server, images_root):
    manifest = manifest_for()
    manifest["partitions"].insert(1, _swap_part([[512, 512, 5]]))
    created, response = _capture(server, manifest)
    assert response.status_code == 400, response.text
    assert "carries no stream file" in response.json()["detail"]
    assert not (images_root / created["image_id"]).exists()


@pytest.mark.parametrize("claimed, ranges, words", [
    (True, None, "disagrees"),            # says partial, has no map
    (False, RANGES, "disagrees"),         # has a map, says whole
    ("yes", RANGES, "true or false"),
])
def test_a_flag_that_contradicts_the_map_is_refused(server, images_root, claimed, ranges, words):
    manifest = _partial_manifest(ranges) if ranges else manifest_for()
    manifest["partial"] = claimed
    created, response = _capture(server, manifest)
    assert response.status_code == 400, response.text
    assert words in response.json()["detail"]
    assert not (images_root / created["image_id"]).exists()


def test_an_image_already_in_the_library_with_a_bad_map_is_not_listed(server):
    """The library scan applies the same rule: a manifest on disk (an archive, a NAS, a peer) with a
    map that is not a map is an invalid image, not a whole one."""
    m = copy.deepcopy(MANIFEST_256)
    m.update(id="img_252701", name="Holes")
    m["partitions"][1]["unread_ranges"] = [[100, 512, 5]]
    write_image(server["ctx"].library.root, m)
    good = copy.deepcopy(MANIFEST_256)
    good.update(id="img_252702", name="Holes, written down")
    good["partitions"][1]["unread_ranges"] = [[512, 1024, 5]]
    write_image(server["ctx"].library.root, good)
    rows = {i["id"]: i for i in server["admin"].get("/api/console/images").json()}
    assert "img_252701" not in rows
    assert rows["img_252702"]["partial"] == [{"index": good["partitions"][1]["index"], "ranges": 1, "unread_bytes": 1024}]
    assert rows[MANIFEST_256["id"]]["partial"] == []
