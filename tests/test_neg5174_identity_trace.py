"""#5174 (a child of #2215, wave 2): behavioural tests for identity, boottrace and kiosk in `server/agent/`.
Every assertion reads a returned value, a row or a setting; the lease files are real files in a temp directory."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import APIRouter

from boot.trace import LOCAL_STEPS, STEPS
from server import db
from server.agent import boottrace, identity, kiosk

M1, M2, M3 = "aa:bb:cc:00:00:01", "aa:bb:cc:00:00:02", "aa:bb:cc:00:00:03"
NOW = datetime(2026, 3, 1, 12, 0, 0, tzinfo=UTC)


@pytest.fixture
def conn(tmp_path):
    database = db.connect(tmp_path / "t.db")
    yield database
    database.close()


def _leases(tmp_path, text):
    path = tmp_path / "dnsmasq.leases"
    path.write_text(text, encoding="utf-8")
    return identity.LeaseFile(path)


LEASES = (f"1900000000 {M1} 10.0.0.11 pc1 01:{M1}\n"
          f"1900000000 {M2} 10.0.0.12 * *\n"
          "duid 00:01:00:01:aa:bb:cc:dd\n"
          "1900000000 12345 fe80::1 pc3 *\n"
          f"1900000000 {M3} not-an-ip pc3 *\n"
          "short line\n")


# ============================================================ identity: parsing

def test_leases_map_the_canonical_mac_to_its_ipv4_and_skip_duid_ipv6_and_junk():
    assert identity.parse_leases(LEASES) == {M1: "10.0.0.11", M2: "10.0.0.12"}


def test_the_last_line_of_a_mac_wins_and_the_mac_is_normalised():
    text = "1 AA-BB-CC-00-00-01 10.0.0.1 a *\n2 aa:bb:cc:00:00:01 10.0.0.2 b *\n"
    assert identity.parse_leases(text) == {M1: "10.0.0.2"}
    assert identity.parse_leases("1 AA-BB-CC-00-00-01 10.0.0.1 a *\n") == {M1: "10.0.0.1"}


def test_an_empty_file_has_no_leases():
    assert identity.parse_leases("") == {} and identity.parse_leases("\n\n") == {}
    assert identity.parse_lease_rows("") == []


def test_rows_carry_mac_ip_hostname_and_expiry_and_star_is_no_hostname():
    rows = identity.parse_lease_rows(LEASES + "0 aa:bb:cc:00:00:04 10.0.0.14\nxx aa:bb:cc:00:00:05 10.0.0.15 h *\n")
    assert rows == [{"mac": M1, "ip": "10.0.0.11", "hostname": "pc1", "expires": 1900000000},
                    {"mac": M2, "ip": "10.0.0.12", "hostname": None, "expires": 1900000000},
                    {"mac": "aa:bb:cc:00:00:04", "ip": "10.0.0.14", "hostname": None, "expires": 0}]


def test_a_row_with_a_bad_ip_or_expiry_is_skipped_without_stopping_the_rest():
    text = "1 aa:bb:cc:00:00:01 nope h *\nbad aa:bb:cc:00:00:02 10.0.0.2 h *\n5 aa:bb:cc:00:00:03 10.0.0.3 h *\n"
    assert [r["mac"] for r in identity.parse_lease_rows(text)] == ["aa:bb:cc:00:00:03"]


# ============================================================ identity: the lease file

def test_a_lookup_distinguishes_unreadable_from_no_lease_from_a_lease(tmp_path):
    leases = _leases(tmp_path, LEASES)
    assert leases.lookup(M1) == identity.Lookup(read=True, ip="10.0.0.11")
    assert leases.lookup("aa:bb:cc:00:00:99") == identity.Lookup(read=True, ip=None)
    missing = identity.LeaseFile(tmp_path / "nothing")
    assert missing.lookup(M1) == identity.Lookup(read=False) and missing.lookup(M1).ip is None


def test_the_file_is_read_again_on_every_lookup(tmp_path):
    leases = _leases(tmp_path, LEASES)
    assert leases.lookup(M3).ip is None
    leases.path.write_text(f"1 {M3} 10.0.0.13 h *\n", encoding="utf-8")
    assert leases.lookup(M3).ip == "10.0.0.13"


def test_holders_of_an_address_are_every_mac_leased_to_it_in_the_same_notation(tmp_path):
    leases = _leases(tmp_path, f"1 {M1} 127.0.0.1 a *\n1 {M2} 127.0.0.1 b *\n1 {M3} 10.0.0.3 c *\n")
    assert leases.holders("127.0.0.1") == identity.Holders(read=True, macs=(M1, M2))
    assert leases.holders("10.0.0.3").macs == (M3,)
    assert leases.holders("10.9.9.9") == identity.Holders(read=True, macs=())
    assert identity.LeaseFile(tmp_path / "nothing").holders("10.0.0.3") == identity.Holders(read=False)


def test_rows_raise_when_the_file_is_missing_and_count_says_none(tmp_path):
    missing = identity.LeaseFile(tmp_path / "nothing")
    with pytest.raises(OSError):
        missing.rows()
    assert missing.count() is None
    leases = _leases(tmp_path, LEASES)
    assert leases.count() == 2 and len(leases.rows()) == 2
    assert _leases(tmp_path, "").count() == 0


def test_the_default_lease_file_is_dnsmasqs_and_the_setting_name_is_stable():
    assert identity.DEFAULT_LEASES == "/var/lib/misc/dnsmasq.leases" and identity.SETTING == "identity_check"
    assert (identity.REFUSED, identity.UNVERIFIABLE, identity.NO_OPEN_JOB) == (
        "identity_refused", "identity_unverifiable", "image_fetch_refused")


def test_the_check_is_on_unless_somebody_wrote_false(conn):
    assert identity.enabled(conn) is True
    for value, expected in (("false", False), ("true", True), ("False", True), ("0", True), ("", True)):
        db.set_setting(conn, identity.SETTING, value)
        assert identity.enabled(conn) is expected


# ============================================================ identity: verify

def test_a_matching_address_passes(conn, tmp_path):
    assert identity.verify(conn, _leases(tmp_path, LEASES), M1, "10.0.0.11") == identity.Verdict(ok=True)


def test_the_same_address_written_differently_still_matches(conn, tmp_path):
    leases = _leases(tmp_path, f"1 {M1} 10.0.0.11 a *\n")
    assert identity.verify(conn, leases, M1, "10.0.0.11").ok is True


def test_another_address_is_refused_with_the_three_facts(conn, tmp_path):
    got = identity.verify(conn, _leases(tmp_path, LEASES), M1, "10.0.0.99")
    assert got == identity.Verdict(ok=False, event="identity_refused", detail=f"{M1} from 10.0.0.99, lease says 10.0.0.11",
                                   message="source address does not match this mac's DHCP lease")


def test_no_lease_for_the_mac_is_unverifiable_and_not_a_pass(conn, tmp_path):
    got = identity.verify(conn, _leases(tmp_path, LEASES), M3, "10.0.0.13")
    assert got == identity.Verdict(ok=False, event="identity_unverifiable", detail=f"{M3} from 10.0.0.13: no DHCP lease for this mac",
                                   message="machine identity could not be verified: no DHCP lease for this mac")


def test_an_unreadable_lease_file_is_unverifiable_and_says_which_file(conn, tmp_path):
    leases = identity.LeaseFile(tmp_path / "gone")
    got = identity.verify(conn, leases, M1, "10.0.0.11")
    assert got.ok is False and got.event == "identity_unverifiable"
    assert got.detail == f"{M1} from 10.0.0.11: leases file {leases.path} not readable"
    assert got.message == "machine identity could not be verified: leases file not readable"


@pytest.mark.parametrize("ip", [None, ""])
def test_a_connection_without_a_source_address_is_unverifiable(conn, tmp_path, ip):
    got = identity.verify(conn, _leases(tmp_path, LEASES), M1, ip)
    assert got == identity.Verdict(ok=False, event="identity_unverifiable", detail=f"{M1}: no source address on the connection",
                                   message="machine identity could not be verified: no source address")


def test_a_switched_off_check_passes_everything(conn, tmp_path):
    db.set_setting(conn, identity.SETTING, "false")
    for ip in (None, "1.2.3.4"):
        assert identity.verify(conn, identity.LeaseFile(tmp_path / "gone"), M1, ip) == identity.Verdict(ok=True)
        assert identity.verify_source(conn, identity.LeaseFile(tmp_path / "gone"), ip, lambda m: False).ok is True
        assert identity.verify_extra(conn, identity.LeaseFile(tmp_path / "gone"), M1, M2, ip).ok is True


# ============================================================ identity: verify_extra

def _seen(conn, mac, ip, last_seen):
    conn.execute("INSERT INTO net_devices (mac, ip, last_seen) VALUES (?, ?, ?)", (mac, ip, last_seen))
    conn.commit()


def _stamp(seconds_ago):
    return (datetime.now(UTC) - timedelta(seconds=seconds_ago)).isoformat(timespec="seconds")


def test_an_extra_card_leased_to_another_address_is_a_stranger(conn, tmp_path):
    leases = _leases(tmp_path, f"1 {M2} 10.0.0.12 b *\n")
    got = identity.verify_extra(conn, leases, M1, M2, "10.0.0.11")
    assert got == identity.Verdict(ok=False, event="identity_refused",
                                   detail=f"{M1} from 10.0.0.11: all_macs {M2} is leased to 10.0.0.12", message="")


def test_an_extra_card_with_no_lease_or_the_same_address_is_not_refused_by_the_lease(conn, tmp_path):
    assert identity.verify_extra(conn, _leases(tmp_path, f"1 {M2} 10.0.0.11 b *\n"), M1, M2, "10.0.0.11").ok is True
    assert identity.verify_extra(conn, _leases(tmp_path, ""), M1, M2, "10.0.0.11").ok is True
    assert identity.verify_extra(conn, identity.LeaseFile(tmp_path / "gone"), M1, M2, "10.0.0.11").ok is True


def test_a_registered_card_seen_a_moment_ago_from_another_address_is_a_stranger(conn, tmp_path):
    _seen(conn, M2, "10.0.0.50", _stamp(30))
    got = identity.verify_extra(conn, _leases(tmp_path, ""), M1, M2, "10.0.0.11")
    assert got.ok is False and got.event == "identity_refused" and got.message == ""
    assert got.detail.startswith(f"{M1} from 10.0.0.11: all_macs {M2} was seen from 10.0.0.50 at ")


def test_a_sighting_from_the_same_address_or_with_no_address_is_no_evidence(conn, tmp_path):
    _seen(conn, M2, "10.0.0.11", _stamp(30))
    _seen(conn, M3, "", _stamp(30))
    assert identity.verify_extra(conn, _leases(tmp_path, ""), M1, M2, "10.0.0.11").ok is True
    assert identity.verify_extra(conn, _leases(tmp_path, ""), M1, M3, "10.0.0.11").ok is True
    assert identity.verify_extra(conn, _leases(tmp_path, ""), M1, "aa:bb:cc:00:00:77", "10.0.0.11").ok is True


def test_an_old_sighting_from_another_address_is_no_evidence_any_more(conn, tmp_path):
    _seen(conn, M2, "10.0.0.50", _stamp(identity.EXTRA_SEEN_SECONDS + 60))
    assert identity.verify_extra(conn, _leases(tmp_path, ""), M1, M2, "10.0.0.11").ok is True
    assert identity.EXTRA_SEEN_SECONDS == 600


def test_recent_is_ten_minutes_inclusive_and_never_the_future_or_unreadable():
    def stamp(seconds):
        return (NOW - timedelta(seconds=seconds)).isoformat()
    assert identity._recent(stamp(0), NOW) and identity._recent(stamp(600), NOW)
    assert not identity._recent(stamp(601), NOW) and not identity._recent(stamp(-1), NOW)
    for bad in (None, "", "not a time", "2026-03-01T11:59:00"):
        assert identity._recent(bad, NOW) is False


# ============================================================ identity: aliases

def test_the_alias_constants_are_the_documented_ones():
    assert (identity.ALIAS_PREFIX, identity.ALIAS_SECONDS, identity.ALIAS_REFRESH_SECONDS) == ("nic_alias:", 21600, 600)


def test_a_card_is_learned_once_as_an_alias_of_its_machine_with_the_address(conn):
    assert identity.learn_alias(conn, M2, M1, "10.0.0.11", NOW) is True
    assert json.loads(db.get_setting(conn, "nic_alias:" + M2)) == {"machine": M1, "ip": "10.0.0.11", "at": NOW.isoformat(timespec="seconds")}


def test_a_card_without_an_address_or_the_machine_itself_is_not_an_alias(conn):
    assert identity.learn_alias(conn, M2, M1, None, NOW) is False
    assert identity.learn_alias(conn, M2, M1, "", NOW) is False
    assert identity.learn_alias(conn, M1, M1, "10.0.0.11", NOW) is False
    assert db.get_setting(conn, "nic_alias:" + M2) is None and db.get_setting(conn, "nic_alias:" + M1) is None


def test_the_same_alias_is_not_rewritten_within_ten_minutes_and_is_after_them(conn):
    identity.learn_alias(conn, M2, M1, "10.0.0.11", NOW)
    assert identity.learn_alias(conn, M2, M1, "10.0.0.11", NOW + timedelta(seconds=600)) is False
    assert identity.learn_alias(conn, M2, M1, "10.0.0.11", NOW + timedelta(seconds=601)) is True


def test_a_different_machine_or_address_rewrites_the_alias_at_once(conn):
    identity.learn_alias(conn, M2, M1, "10.0.0.11", NOW)
    assert identity.learn_alias(conn, M2, M3, "10.0.0.11", NOW + timedelta(seconds=5)) is True
    assert identity.learn_alias(conn, M2, M3, "10.0.0.77", NOW + timedelta(seconds=10)) is True
    assert json.loads(db.get_setting(conn, "nic_alias:" + M2))["ip"] == "10.0.0.77"


def test_an_alias_whose_time_is_in_the_future_is_rewritten(conn):
    identity.learn_alias(conn, M2, M1, "10.0.0.11", NOW + timedelta(hours=1))
    assert identity.learn_alias(conn, M2, M1, "10.0.0.11", NOW) is True


def test_a_corrupt_stored_alias_is_overwritten_not_trusted(conn):
    db.set_setting(conn, "nic_alias:" + M2, "{broken")
    assert identity.learn_alias(conn, M2, M1, "10.0.0.11", NOW) is True


@pytest.mark.parametrize("raw", [None, "", "{broken", "[]", json.dumps({"machine": M1}), json.dumps({"machine": M1, "ip": "1.1.1.1"}),
                                 json.dumps({"machine": 5, "ip": "1.1.1.1", "at": NOW.isoformat()}),
                                 json.dumps({"machine": M1, "ip": 5, "at": NOW.isoformat()}),
                                 json.dumps({"machine": M1, "ip": "1.1.1.1", "at": "2026-03-01T12:00:00"}),
                                 json.dumps({"machine": M1, "ip": "1.1.1.1", "at": "yesterday"})])
def test_a_stored_alias_that_is_not_complete_is_nothing(raw):
    assert identity._parse_alias(raw) is None


def test_a_complete_stored_alias_is_read_back():
    raw = json.dumps({"machine": M1, "ip": "10.0.0.11", "at": NOW.isoformat()})
    assert identity._parse_alias(raw) == (M1, "10.0.0.11", NOW)


def _registered(*macs):
    return lambda mac: mac in macs


def test_a_registered_mac_is_its_own_holder(conn):
    assert identity.holder_registered(conn, M1, None, _registered(M1), NOW) is True


def test_an_alias_card_counts_for_its_machine_from_the_same_address_for_six_hours(conn):
    identity.learn_alias(conn, M2, M1, "10.0.0.11", NOW)
    ok = lambda secs, ip="10.0.0.11", reg=(M1,): identity.holder_registered(conn, M2, ip, _registered(*reg), NOW + timedelta(seconds=secs))
    assert ok(0) is True and ok(21600) is True
    assert ok(21601) is False
    assert ok(10, ip="10.0.0.99") is False and ok(10, ip=None) is False
    assert ok(10, reg=()) is False and ok(10, reg=(M3,)) is False
    assert ok(-1) is False                                         # a stamp from the future is no evidence


def test_a_card_with_no_alias_and_no_registration_is_not_a_holder(conn):
    assert identity.holder_registered(conn, M2, "10.0.0.11", _registered(M1), NOW) is False


# ============================================================ identity: verify_source

def _opens(*macs):
    return lambda mac: mac in macs


def test_a_lease_holder_that_is_registered_passes(conn, tmp_path):
    leases = _leases(tmp_path, LEASES)
    assert identity.verify_source(conn, leases, "10.0.0.11", _registered(M1)) == identity.Verdict(ok=True)


def test_no_source_address_no_file_and_no_holder_are_each_unverifiable(conn, tmp_path):
    leases = _leases(tmp_path, LEASES)
    none = identity.verify_source(conn, leases, None, _registered(M1))
    assert (none.event, none.detail, none.message) == ("identity_unverifiable", "no source address on the connection",
                                                       "machine identity could not be verified: no source address")
    gone = identity.LeaseFile(tmp_path / "gone")
    unread = identity.verify_source(conn, gone, "10.0.0.11", _registered(M1))
    assert unread.detail == f"10.0.0.11: leases file {gone.path} not readable"
    assert unread.message == "machine identity could not be verified: leases file not readable"
    empty = identity.verify_source(conn, leases, "10.9.9.9", _registered(M1))
    assert (empty.event, empty.detail) == ("identity_unverifiable", "10.9.9.9: no DHCP lease on this address")
    assert empty.message == "machine identity could not be verified: no DHCP lease on this address"


def test_a_holder_that_is_not_registered_is_refused_and_named(conn, tmp_path):
    leases = _leases(tmp_path, f"1 {M1} 10.0.0.11 a *\n1 {M2} 10.0.0.11 b *\n")
    got = identity.verify_source(conn, leases, "10.0.0.11", _registered(M3))
    assert got == identity.Verdict(ok=False, event="identity_refused",
                                   detail=f"10.0.0.11: lease holder {M1}, {M2} is not a registered machine",
                                   message="the machine leased on this address is not registered")


def test_when_a_job_is_asked_for_at_least_one_registered_holder_must_have_it(conn, tmp_path):
    leases = _leases(tmp_path, f"1 {M1} 10.0.0.11 a *\n1 {M2} 10.0.0.11 b *\n1 {M3} 10.0.0.11 c *\n")
    reg = _registered(M1, M2)
    got = identity.verify_source(conn, leases, "10.0.0.11", reg, _opens())
    assert got == identity.Verdict(ok=False, event="image_fetch_refused",
                                   detail=f"10.0.0.11: {M1}, {M2} has no open round or pull with this image",
                                   message="no open round or pull for this machine with this image")
    assert identity.verify_source(conn, leases, "10.0.0.11", reg, _opens(M2)).ok is True
    assert identity.verify_source(conn, leases, "10.0.0.11", reg, _opens(M3)).ok is False     # an unregistered holder's job does not count
    assert identity.verify_source(conn, leases, "10.0.0.11", reg, None).ok is True


# ============================================================ identity: health

def test_health_says_off_without_a_lease_source(conn):
    state, text = identity.health_status(conn, None)
    assert state == "off" and "אין מקור חכירות" in text


def test_health_warns_when_the_switch_is_off_even_if_the_file_is_fine(conn, tmp_path):
    db.set_setting(conn, identity.SETTING, "false")
    state, text = identity.health_status(conn, _leases(tmp_path, LEASES))
    assert state == "warn" and "identity_check כבוי" in text


def test_health_is_bad_when_the_switch_is_on_but_the_file_cannot_be_read(conn, tmp_path):
    gone = identity.LeaseFile(tmp_path / "gone")
    state, text = identity.health_status(conn, gone)
    assert state == "bad" and str(gone.path) in text and "identity_unverifiable" in text


def test_health_is_ok_with_the_number_of_leases_read_back(conn, tmp_path):
    leases = _leases(tmp_path, LEASES)
    assert identity.health_status(conn, leases) == ("ok", f"נבדקת מול {leases.path} — 2 חכירות")
    assert identity.health_status(conn, _leases(tmp_path, ""))[1].endswith("— 0 חכירות")


# ============================================================ boottrace

def _boot_row(conn, mac=M1):
    r = conn.execute("SELECT step, idx, at, first_at FROM boot_steps WHERE mac = ?", (mac,)).fetchone()
    return None if r is None else tuple(r)


def test_the_constants_of_the_trail():
    assert boottrace.STALL_SECONDS == 60 and boottrace.AFTER_LAST == "hello לשרת"
    assert set(boottrace.LOCAL_NEXT) == set(LOCAL_STEPS)


def test_a_step_that_is_not_on_the_list_is_refused_and_leaves_no_row(conn):
    for step in ("nope", "", "MENU", "menu "):
        assert boottrace.record(conn, M1, step) is False
    assert _boot_row(conn) is None


def test_the_first_crumb_is_recorded_with_its_index_and_the_same_time_twice(conn):
    assert boottrace.record(conn, M1, "entry") is True
    step, idx, at, first_at = _boot_row(conn)
    assert (step, idx) == ("entry", STEPS.index("entry")) and at == first_at


def test_a_later_step_keeps_the_first_time_and_moves_the_current_one(conn):
    boottrace.record(conn, M1, "menu")
    conn.execute("UPDATE boot_steps SET first_at = '2000-01-01T00:00:00+00:00' WHERE mac = ?", (M1,))
    conn.commit()
    boottrace.record(conn, M1, "http-ok")
    step, idx, at, first_at = _boot_row(conn)
    assert (step, idx, first_at) == ("http-ok", STEPS.index("http-ok"), "2000-01-01T00:00:00+00:00") and at > first_at


@pytest.mark.parametrize("again", ["pre-boot", "entry"])
def test_the_same_or_an_earlier_step_is_a_new_boot_and_resets_the_first_time(conn, again):
    boottrace.record(conn, M1, "pre-boot")
    conn.execute("UPDATE boot_steps SET first_at = '2000-01-01T00:00:00+00:00' WHERE mac = ?", (M1,))
    conn.commit()
    boottrace.record(conn, M1, again)
    step, _idx, at, first_at = _boot_row(conn)
    assert step == again and first_at == at and first_at > "2001"


def test_each_machine_has_its_own_row(conn):
    boottrace.record(conn, M1, "menu")
    boottrace.record(conn, M2, "agent-start")
    assert _boot_row(conn, M1)[0] == "menu" and _boot_row(conn, M2)[0] == "agent-start"


def test_a_failing_timing_measurement_does_not_lose_the_crumb(conn, monkeypatch, caplog):
    monkeypatch.setattr(boottrace.learn_boot, "measure", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with caplog.at_level("ERROR", logger="imagesrv.boottrace"):
        assert boottrace.record(conn, M1, "menu") is True
    assert _boot_row(conn)[0] == "menu"
    assert any("boot step timing for" in r.getMessage() for r in caplog.records)


def test_the_age_of_a_stamp_is_whole_seconds_and_unknown_when_it_cannot_be_read():
    stamp = (NOW - timedelta(seconds=90.9)).isoformat()
    assert boottrace._age_seconds(stamp, NOW) == 90
    assert boottrace._age_seconds(NOW.isoformat(), NOW) == 0
    for bad in (None, 5, "", "yesterday", "2026-03-01T11:00:00", (NOW + timedelta(seconds=1)).isoformat()):
        assert boottrace._age_seconds(bad, NOW) is None


def _at(seconds_ago):
    return (NOW - timedelta(seconds=seconds_ago)).isoformat()


@pytest.mark.parametrize("step", [None, 5, "", "nope", ["menu"]])
def test_a_machine_without_a_known_last_step_has_no_line(step):
    assert boottrace.describe(step, _at(1), now=NOW) is None


def test_a_middle_step_says_where_it_is_and_which_step_did_not_arrive():
    got = boottrace.describe("http-ok", _at(10), now=NOW)
    assert got == {"step": "http-ok", "label": boottrace.STEP_LABELS["http-ok"], "index": 3, "total": len(STEPS), "at": _at(10),
                   "seconds": 10, "next_step": "pre-linux", "next_label": boottrace.STEP_LABELS["pre-linux"], "stalled": False}


def test_the_first_step_is_number_one():
    got = boottrace.describe("menu", _at(1), now=NOW)
    assert (got["index"], got["next_step"]) == (1, "entry")


def test_the_last_step_has_no_next_and_is_never_stalled():
    got = boottrace.describe("agent-hello", _at(10_000), now=NOW)
    assert (got["index"], got["total"], got["next_step"], got["next_label"], got["stalled"]) == (
        len(STEPS), len(STEPS), None, "hello לשרת", False)


@pytest.mark.parametrize("seconds, stalled", [(0, False), (59, False), (60, True), (61, True)])
def test_a_step_is_stalled_after_a_minute_without_a_new_one(seconds, stalled):
    assert boottrace.describe("entry", _at(seconds), now=NOW)["stalled"] is stalled


@pytest.mark.parametrize("at", [None, "yesterday", "2026-03-01T11:59:50", _at(-5)])
def test_a_stamp_that_cannot_be_read_counts_as_stalled_not_as_fine(at):
    got = boottrace.describe("entry", at, now=NOW)
    assert got["stalled"] is True and got["seconds"] is None


def test_a_stamp_that_is_not_text_is_not_echoed_back():
    assert boottrace.describe("entry", 5, now=NOW)["at"] is None


def test_the_local_branch_waits_for_its_result_and_results_are_final():
    waiting = boottrace.describe("local-entry", _at(30), now=NOW)
    assert (waiting["index"], waiting["total"], waiting["next_step"], waiting["stalled"]) == (1, 2, None, False)
    assert waiting["next_label"] == boottrace.LOCAL_NEXT["local-entry"] and waiting["label"] == boottrace.STEP_LABELS["local-entry"]
    assert boottrace.describe("local-entry", _at(60), now=NOW)["stalled"] is True
    assert boottrace.describe("local-entry", None, now=NOW)["stalled"] is True
    for result in ("local-search-ok", "local-search-empty", "local-no-disk", "local-chain-refused"):
        got = boottrace.describe(result, _at(10_000), now=NOW)
        assert (got["index"], got["total"], got["stalled"], got["next_label"]) == (2, 2, False, boottrace.LOCAL_NEXT[result])


def test_the_trail_has_the_last_step_of_each_machine_and_skips_the_ones_it_does_not_know(conn):
    boottrace.record(conn, M1, "http-ok")
    boottrace.record(conn, M2, "local-no-disk")
    conn.execute("INSERT INTO boot_steps (mac, step, idx, at, first_at) VALUES (?, 'bogus', 1, 'x', 'x')", (M3,))
    conn.commit()
    got = boottrace.trail(conn, now=datetime.now(UTC))
    assert set(got) == {M1, M2} and got[M1]["step"] == "http-ok" and got[M2]["step"] == "local-no-disk"
    assert boottrace.trail(conn, now=NOW + timedelta(days=3650))[M1]["seconds"] > 0


# ============================================================ kiosk

def _router(*routes):
    router = APIRouter()
    for method, path in routes:
        router.add_api_route(path, lambda: None, methods=[method])
    return router


def test_only_routes_whose_every_method_is_allowed_are_picked():
    source = _router(("GET", "/a"), ("POST", "/a"), ("GET", "/b"), ("DELETE", "/c"))
    source.add_api_route("/multi", lambda: None, methods=["GET", "DELETE"])
    source.add_api_route("/multi-ok", lambda: None, methods=["GET", "POST"])
    allow = frozenset({("GET", "/a"), ("GET", "/b"), ("GET", "/multi"), ("GET", "/multi-ok"), ("POST", "/multi-ok")})
    picked = kiosk._allowlisted(source, allow)
    assert sorted((sorted(r.methods), r.path) for r in picked) == [(["GET"], "/a"), (["GET"], "/b"), (["GET", "POST"], "/multi-ok")]


def test_the_picked_routes_are_the_original_route_objects_in_order():
    source = _router(("GET", "/x"), ("GET", "/y"))
    assert kiosk._allowlisted(source, frozenset({("GET", "/x"), ("GET", "/y")})) == list(source.routes)


def test_a_path_that_is_not_in_the_list_or_a_route_without_methods_is_left_out():
    source = _router(("GET", "/x"))
    assert kiosk._allowlisted(source, frozenset()) == []
    assert kiosk._allowlisted(source, frozenset({("POST", "/x")})) == []
    assert kiosk._allowlisted(APIRouter(), frozenset({("GET", "/x")})) == []


def test_the_build_gui_mark_is_set_on_the_request_state():
    request = SimpleNamespace(state=SimpleNamespace())
    assert kiosk.mark_build_gui(request) is None
    assert request.state.task_origin == "build_gui"


def test_the_allowlist_is_exactly_the_routes_the_build_machine_uses():
    assert kiosk.KIOSK_CONSOLE_ROUTES == frozenset({
        ("POST", "/api/console/login"), ("PUT", "/api/console/me/theme"), ("GET", "/api/console/groups"),
        ("GET", "/api/console/images"), ("GET", "/api/console/folders"), ("POST", "/api/console/folders"),
        ("POST", "/api/console/sessions"), ("POST", "/api/console/sessions/{session_id}/start"),
        ("POST", "/api/console/sessions/{session_id}/close"), ("POST", "/api/console/tasks/capture"),
        ("POST", "/api/console/images/{image_id}/system-partition")})
    assert kiosk.KIOSK_CLASS_ONLY_ROUTES == frozenset({("GET", "/api/console/groups")})
    assert not any(method in ("DELETE", "PATCH") for method, _ in kiosk.KIOSK_CONSOLE_ROUTES)


@pytest.fixture
def kiosk_parts(monkeypatch):
    calls = {}
    full = _router(*kiosk.KIOSK_CONSOLE_ROUTES, ("DELETE", "/api/console/images/{image_id}"), ("POST", "/api/console/users"))

    def console(ctx, kiosk):
        calls["kiosk"] = kiosk
        return full

    monkeypatch.setattr(kiosk, "create_console_router", console)
    monkeypatch.setattr(kiosk, "create_library_router", lambda ctx: APIRouter())
    monkeypatch.setattr(kiosk, "create_console_capture_router", lambda ctx: APIRouter())
    monkeypatch.setattr(kiosk, "create_room_router", lambda ctx, **kw: calls.setdefault("room", kw) and _router(("GET", "/api/room/x")))
    monkeypatch.setattr(kiosk, "create_station_router", lambda ctx, **kw: calls.setdefault("station", kw) and _router(("GET", "/api/station/x")))
    return calls


def _paths(router):
    return {(m, r.path) for r in router.routes for m in r.methods}


def test_with_classrooms_on_the_router_has_the_whole_allowlist_and_nothing_administrative(kiosk_parts, monkeypatch):
    monkeypatch.setattr(kiosk.capabilities, "classrooms", lambda: True)
    router = kiosk.create_kiosk_router(object(), room_wake="wake", version="v1")
    paths = _paths(router)
    assert kiosk.KIOSK_CONSOLE_ROUTES <= paths
    assert ("DELETE", "/api/console/images/{image_id}") not in paths and ("POST", "/api/console/users") not in paths
    assert {("GET", "/api/room/x"), ("GET", "/api/station/x")} <= paths


def test_with_classrooms_off_the_class_list_is_not_served_on_the_agent_port(kiosk_parts, monkeypatch):
    monkeypatch.setattr(kiosk.capabilities, "classrooms", lambda: False)
    paths = _paths(kiosk.create_kiosk_router(object(), room_wake="wake"))
    assert ("GET", "/api/console/groups") not in paths
    assert kiosk.KIOSK_CONSOLE_ROUTES - kiosk.KIOSK_CLASS_ONLY_ROUTES <= paths


def test_the_console_router_is_built_for_the_kiosk_and_the_room_and_station_get_their_arguments(kiosk_parts, monkeypatch):
    monkeypatch.setattr(kiosk.capabilities, "classrooms", lambda: True)
    kiosk.create_kiosk_router(object(), room_wake="WAKE", version="V")
    assert kiosk_parts["kiosk"] is True
    assert kiosk_parts["room"]["wake"] == "WAKE" and kiosk_parts["room"]["origin"] == "build"
    assert kiosk_parts["room"]["suggest"] is kiosk.suggest and kiosk_parts["room"]["console"] is kiosk.room_console
    assert kiosk_parts["station"] == {"version": "V"}


# ============================================================ identity: what the wide probe found alive

def test_a_lease_line_of_exactly_three_fields_is_a_lease_and_four_fields_carry_the_hostname(tmp_path):
    assert identity.parse_leases(f"1 {M1} 10.0.0.11\n") == {M1: "10.0.0.11"}
    rows = identity.LeaseFile(_leases(tmp_path, f"1 {M1} 10.0.0.11\n1 {M2} 10.0.0.12 pc2\n").path).rows()
    assert [(r["mac"], r["hostname"]) for r in rows] == [(M1, None), (M2, "pc2")]


def test_a_line_with_two_fields_or_a_bad_mac_is_skipped_and_does_not_hide_the_good_lines(tmp_path):
    text = f"1 {M1}\n1 zz:zz 10.0.0.5 x *\n1 {M2} 10.0.0.12 pc2 *\n"
    assert identity.parse_leases(text) == {M2: "10.0.0.12"}
    assert [r["mac"] for r in identity.LeaseFile(_leases(tmp_path, text).path).rows()] == [M2]


def test_the_verdict_and_the_lease_answers_are_frozen():
    from dataclasses import FrozenInstanceError
    for value, field in ((identity.Verdict(ok=True), "ok"), (identity.Lookup(read=True, ip=None), "read"),
                         (identity.Holders(read=True, macs=()), "read")):
        with pytest.raises(FrozenInstanceError):
            setattr(value, field, False)


def test_a_hand_written_address_that_is_not_an_ip_matches_only_itself():
    assert identity._same_address("host-a", "host-a") is True
    assert identity._same_address("host-a", "host-b") is False


def test_an_enabled_check_without_a_source_address_asks_the_lease_file_nothing(conn, tmp_path):
    leases = _leases(tmp_path, f"1 {M2} 10.0.0.12 b *\n")
    assert identity.verify_extra(conn, leases, M1, M2, None) == identity.Verdict(ok=True)
    assert identity.verify_extra(conn, leases, M1, M2, "") == identity.Verdict(ok=True)


def test_a_check_switched_off_passes_an_extra_card_even_from_another_address(conn, tmp_path):
    db.set_setting(conn, identity.SETTING, "false")
    leases = _leases(tmp_path, f"1 {M2} 10.0.0.12 b *\n")
    assert identity.verify_extra(conn, leases, M1, M2, "10.0.0.11") == identity.Verdict(ok=True)


@pytest.mark.parametrize("raw", [None, ""])
def test_nothing_stored_is_no_alias(raw):
    assert identity._parse_alias(raw) is None


def test_an_alias_learned_without_a_clock_is_not_rewritten_straight_after(conn):
    assert identity.learn_alias(conn, M2, M1, "10.0.0.11") is True
    assert identity.learn_alias(conn, M2, M1, "10.0.0.11") is False


def test_an_alias_written_this_very_second_is_not_rewritten(conn):
    assert identity.learn_alias(conn, M2, M1, "10.0.0.11", NOW) is True
    assert identity.learn_alias(conn, M2, M1, "10.0.0.11", NOW) is False


def test_a_learned_alias_counts_without_a_clock_given(conn):
    identity.learn_alias(conn, M2, M1, "10.0.0.11")
    assert identity.holder_registered(conn, M2, "10.0.0.11", _registered(M1)) is True


def test_a_source_that_cannot_be_verified_is_never_ok(conn, tmp_path):
    none_ip = identity.verify_source(conn, _leases(tmp_path, LEASES), None, _registered(M1))
    unreadable = identity.verify_source(conn, identity.LeaseFile(tmp_path / "gone"), "10.0.0.11", _registered(M1))
    nobody = identity.verify_source(conn, _leases(tmp_path, LEASES), "10.0.0.99", _registered(M1))
    for got in (none_ip, unreadable, nobody):
        assert got.ok is False and got.event == identity.UNVERIFIABLE


def test_an_unreadable_sighting_stamp_is_reported_and_a_missing_one_is_not(monkeypatch):
    said = []
    monkeypatch.setattr(identity.unreadable, "said", lambda where, raw: said.append((where, raw)))
    assert identity._recent("not a time", NOW) is False
    assert identity._recent("2026-03-01T11:59:00", NOW) is False
    assert identity._recent(None, NOW) is False
    assert identity._recent((NOW - timedelta(seconds=5)).isoformat(), NOW) is True
    assert said == [("net_devices.last_seen", "not a time"), ("net_devices.last_seen (no time zone)", "2026-03-01T11:59:00")]


# ============================================================ boottrace: what the wide probe found alive

def test_the_step_before_the_last_names_the_last_one_as_the_step_that_did_not_come():
    got = boottrace.describe(STEPS[-2], "2026-03-01T11:59:50+00:00", now=NOW)
    assert got["next_step"] == STEPS[-1]


def test_a_local_step_with_an_unreadable_time_has_no_time_and_no_age():
    got = boottrace.describe(LOCAL_STEPS[0], 12345, now=NOW)
    assert got["at"] is None and got["seconds"] is None


def test_a_recorded_crumb_tells_the_wol_and_the_boot_learners_with_this_machine(conn, monkeypatch):
    calls = []
    monkeypatch.setattr(boottrace.learn_wol, "answered", lambda c, mac: calls.append(("wol", mac)))
    monkeypatch.setattr(boottrace.learn_boot, "after_record", lambda c, mac, step, seconds: calls.append(("boot", mac, step)))
    assert boottrace.record(conn, M1, "entry") is True
    assert calls == [("wol", M1), ("boot", M1, "entry")]
    assert boottrace.record(conn, M1, "not-a-step") is False and len(calls) == 2


def test_an_ipv6_alias_matches_the_same_address_however_it_is_written(conn):
    identity.learn_alias(conn, M2, M1, "fe80::1", NOW)
    assert identity.holder_registered(conn, M2, "fe80:0:0:0:0:0:0:1", _registered(M1), NOW) is True
    assert identity.learn_alias(conn, M2, M1, "FE80:0:0:0:0:0:0:1", NOW + timedelta(seconds=1)) is False
    assert identity.holder_registered(conn, M2, "fe80::2", _registered(M1), NOW) is False
