"""#5151: what the tests of `server/usbstick/knowledge.py` did not pin.

A mutation run (see the PR) left these mutants alive. `knowledge.py`: a zero rate counted as a
measurement (server side and stick side), `median_low` swapped for `median_high`, the 500-entry cap,
the schema check of `parse_manifest`, its `sha256` type check, and its damaged-JSON branch.
`records.py`: the 64 KiB size limit, the control-character check, `stopped` outranking `failed`,
newest-first order, one non-AHCI drawer making the controller "other", and symlinks in `reports/`.
Each test below fails on one of them. Pure functions and a tmp dir: no bash, no jq, no server.
"""

from __future__ import annotations

import json

import pytest

from server.usbstick import knowledge, records


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def __iter__(self):
        return iter(self._rows)

    def fetchall(self):
        return list(self._rows)


class _Conn:
    """Just the two tables `knowledge` reads, as the rows the server's own queries return."""

    def __init__(self, speeds=(), usb=()):
        self.speeds, self.usb = list(speeds), list(usb)

    def execute(self, sql, *args):
        if "model_speeds" in sql:
            return _Rows(self.speeds)
        if "usb_records" in sql:
            return _Rows(self.usb)
        raise AssertionError(sql)


@pytest.fixture()
def models(monkeypatch):
    monkeypatch.setattr(knowledge.model_slots, "models_by_mac",
                        lambda conn: {"aa": "Dell OptiPlex 7010", "bb": "HP ProDesk 400"})


def test_a_zero_rate_is_not_a_measurement_on_the_server_side(models):
    conn = _Conn(speeds=[{"mac": "aa", "mbps": 0}, {"mac": "bb", "mbps": 0}])
    assert knowledge.server_rates(conn) == []
    conn = _Conn(speeds=[{"mac": "aa", "mbps": 0}, {"mac": "aa", "mbps": 90}])
    [entry] = knowledge.server_rates(conn)
    assert (entry["mbps"], entry["samples"]) == (90, 1)


def test_a_zero_rate_is_not_a_measurement_on_the_stick_side():
    assert knowledge.usb_rates([("Dell OptiPlex 7010", "ahci", 0, "ok")]) == []
    [entry] = knowledge.usb_rates([("Dell OptiPlex 7010", "ahci", 0, "ok"),
                                   ("Dell OptiPlex 7010", "ahci", 110, "ok")])
    assert (entry["mbps"], entry["samples"]) == (110, 1)


def test_the_rate_of_a_model_is_the_lower_middle_sample_so_it_stays_a_measured_number():
    """Two samples: the median is one of the two that were measured, the lower -- never a number nobody saw."""
    [entry] = knowledge.usb_rates([("M", None, 100, "ok"), ("M", None, 200, "ok")])
    assert (entry["mbps"], entry["samples"]) == (100, 2)


def test_the_bundle_keeps_at_most_max_entries_and_the_first_in_order(models):
    rows = [(f"model-{i:04d}", None, 100, "ok") for i in range(knowledge.MAX_ENTRIES + 3)]
    bundle = knowledge.build(_Conn(), extra_usb_rows=rows)
    entries = json.loads(bundle.files[knowledge.RATES])["entries"]
    assert len(entries) == knowledge.MAX_ENTRIES
    assert entries[0]["model"] == "model-0000" and entries[-1]["model"] == f"model-{knowledge.MAX_ENTRIES - 1:04d}"
    assert bundle.models == knowledge.MAX_ENTRIES


def _manifest(**over) -> bytes:
    doc = {"schema": knowledge.SCHEMA, "kind": "imagesrv-server-sync",
           "files": {"rates.json": {"sha256": "ab" * 32, "size": 3}}}
    doc.update(over)
    return json.dumps(doc).encode()


def test_a_manifest_of_this_version_is_read_and_one_of_another_schema_is_not():
    assert knowledge.parse_manifest(_manifest()) is not None
    assert knowledge.parse_manifest(_manifest(schema=knowledge.SCHEMA + 1)) is None
    assert knowledge.parse_manifest(_manifest(schema=None)) is None


@pytest.mark.parametrize("sha", [5, None, ["ab"]])
def test_a_manifest_whose_file_has_no_text_sha256_is_not_read(sha):
    assert knowledge.parse_manifest(_manifest(files={"rates.json": {"sha256": sha, "size": 3}})) is None


@pytest.mark.parametrize("raw", [b"not json at all", b"\xff\xfe\x00", b"", b"[1, 2]", b'"text"'])
def test_a_manifest_that_is_damaged_or_not_an_object_is_none_not_an_exception(raw):
    assert knowledge.parse_manifest(raw) is None


# -- server/usbstick/records.py ------------------------------------------------------------------

NAME = "clone-20261211-081500.json"


def _report(**over) -> dict:
    doc = {"machine": {"vendor": "Dell Inc.", "product": "OptiPlex 7010"},
           "targets": [{"dev": "sda", "state": "done"}], "bytes": 6_000_000_000, "copy_s": 60}
    doc.update(over)
    return doc


def _raw(doc: dict) -> bytes:
    return json.dumps(doc).encode()


def test_a_valid_report_is_read_so_the_refusals_below_are_about_one_thing_each():
    rec = records.parse_report(NAME, _raw(_report()))
    assert (rec.result, rec.copy_mbps, rec.targets) == ("ok", 100, 1)


def test_a_report_over_the_size_limit_is_refused_by_size_even_when_it_is_valid_json():
    raw = _raw(_report()) + b" " * records.MAX_FILE_BYTES
    assert len(raw) > records.MAX_FILE_BYTES
    with pytest.raises(records._Bad, match="גדול מדי"):
        records.parse_report(NAME, raw)
    at_limit = _raw(_report()) + b" " * (records.MAX_FILE_BYTES - len(_raw(_report())))
    assert len(at_limit) == records.MAX_FILE_BYTES
    records.parse_report(NAME, at_limit)


@pytest.mark.parametrize("where", ["vendor", "product"])
def test_a_control_character_in_the_machine_text_refuses_the_whole_report(where):
    machine = {"vendor": "Dell Inc.", "product": "OptiPlex 7010"}
    machine[where] = "Dell\x07Inc."
    with pytest.raises(records._Bad, match=f"machine.{where}"):
        records.parse_report(NAME, _raw(_report(machine=machine)))


def test_a_stopped_clone_is_stopped_even_when_a_drawer_had_already_failed():
    doc = _report(stopped=True, targets=[{"dev": "sda", "state": "failed"}, {"dev": "sdb", "state": "done"}])
    rec = records.parse_report(NAME, _raw(doc))
    assert (rec.result, rec.targets, rec.targets_failed) == ("stopped", 2, 1)
    assert records.parse_report(NAME, _raw({**doc, "stopped": False})).result == "failed"


def test_the_log_is_read_newest_first(tmp_path):
    folder = tmp_path / records.REPORTS_DIR
    folder.mkdir()
    for stamp in ("20261209-090000", "20261211-081500", "20261210-120000"):
        (folder / f"clone-{stamp}.json").write_bytes(_raw(_report()))
    reading = records.read_reports(tmp_path)
    assert [r.recorded_at for r in reading.records] == [
        "2026-12-11T08:15:00Z", "2026-12-10T12:00:00Z", "2026-12-09T09:00:00Z"]


def test_one_drawer_that_is_not_ahci_makes_the_controller_other_not_ahci():
    assert records.parse_controller("|sda=ahci sdb=hpsa") == ("other", "ahci")
    assert records.parse_controller("|sda=ahci sdb=ahci") == ("ahci", "ahci")


def test_a_symlink_named_like_a_report_is_ignored_not_followed(tmp_path):
    folder = tmp_path / records.REPORTS_DIR
    folder.mkdir()
    outside = tmp_path / "elsewhere.json"
    outside.write_bytes(_raw(_report()))
    try:
        (folder / NAME).symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("this platform cannot create a symlink here")
    reading = records.read_reports(tmp_path)
    assert (reading.records, reading.rejected, reading.ignored) == ([], [], 1)
