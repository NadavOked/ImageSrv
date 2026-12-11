"""#2057 (Nadav 01/12): the server learns from other servers -- the community file, its schema, the two ways in (console upload,
voluntary daily pull) and the brain's use of it (prior knowledge, shadow only, a local measurement always wins)."""
from __future__ import annotations

import json
import urllib.error

import pytest

from server import db
from server.brain import community, memory
from server.learn import models as learn_models
from server.system import community_models as cm
from server.system import community_pull

MODEL = "WDC WDS240G2G0A"
MAC = "aa:bb:cc:dd:ee:01"


def _file(*disks, **over):
    doc = {"schema": 1, "generated": "2026-12-01T03:00:00Z",
           "disks": list(disks) or [{"model": MODEL, "median_mbps": 410, "servers": 5, "samples": 31}]}
    doc.update(over)
    return json.dumps(doc, ensure_ascii=False).encode()


def _disk(**over):
    return {**{"model": MODEL, "median_mbps": 410, "servers": 5, "samples": 31}, **over}


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "x.db")


def _rows(conn):
    return [dict(r) for r in conn.execute("SELECT model, median_mbps, servers, samples FROM community_models ORDER BY model")]


def _events(conn, event):
    return [r["detail"] for r in conn.execute("SELECT detail FROM journal WHERE event = ? ORDER BY id", (event,))]


# --- the schema: a file is taken only when every line of it passed ---------------------------------


def test_a_valid_file_is_read_as_it_is():
    doc = cm.parse(_file(_disk(), _disk(model="ST500DM002", median_mbps=90, servers=3, samples=3)))
    assert doc["schema"] == 1 and doc["generated"] == "2026-12-01T03:00:00Z"
    assert [d["model"] for d in doc["disks"]] == [MODEL, "ST500DM002"]


@pytest.mark.parametrize("raw,why", [
    (b"not json", "JSON"),
    (b"\xff\xfe\x00", "UTF-8"),
    (b"[1,2]", "אובייקט"),
    (_file(schema=2), "גרסת הסכמה 2"),
    (_file(schema=True), "גרסת הסכמה"),
    (_file(schema="1"), "גרסת הסכמה"),
    (_file(extra=1), "שדות ברמה העליונה"),
    (_file(generated="yesterday"), "generated"),
    (_file(generated=5), "generated"),
    (_file(disks="x"), "disks"),
])
def test_a_broken_file_is_refused_with_the_reason_in_hebrew(raw, why):
    with pytest.raises(cm.CommunityFileError) as err:
        cm.parse(raw)
    assert why in str(err.value)


def test_a_file_over_the_ceiling_is_refused_before_it_is_read():
    with pytest.raises(cm.CommunityFileError, match="גדול מדי"):
        cm.parse(b"x" * (cm.MAX_BYTES + 1))


@pytest.mark.parametrize("entry,why", [
    (_disk(serial="WD-123"), "שדות לא מוכרים"),                  # a key nobody planned for is how a serial gets in
    ({"model": MODEL}, "חסרים שדות"),
    (_disk(median_mbps=0), "median_mbps"),
    (_disk(median_mbps=cm.MAX_MBPS + 1), "median_mbps"),
    (_disk(median_mbps=410.5), "median_mbps"),
    (_disk(median_mbps=True), "median_mbps"),
    (_disk(servers=0), "servers"),
    (_disk(servers=True), "servers"),
    (_disk(samples="9"), "servers"),
    (_disk(servers=5, samples=4), "samples קטן"),
    ("a string", "אינו אובייקט"),
])
def test_a_broken_line_refuses_the_whole_file(entry, why):
    with pytest.raises(cm.CommunityFileError) as err:
        cm.parse(_file(_disk(model="Fine Model 1"), entry))
    assert why in str(err.value)


@pytest.mark.parametrize("model", [
    "10.55.0.77", "WDC aa:bb:cc:dd:ee:01", "aabbccddeeff", "LAB\x07", "x" * 81, "", "  padded  ", "two  spaces", None, 7,
])
def test_a_model_that_looks_like_an_identity_refuses_the_whole_file(model):
    """The same filter as an outgoing report (`model_share.clean`), and a model must already be in its normal form."""
    with pytest.raises(cm.CommunityFileError) as err:
        cm.parse(_file(_disk(model="Fine Model 1"), _disk(model=model)))
    assert "נראה כמו זהות" in str(err.value)


def test_the_same_model_twice_is_refused():
    with pytest.raises(cm.CommunityFileError, match="יותר מפעם אחת"):
        cm.parse(_file(_disk(), _disk(median_mbps=100)))


# --- taking it in -----------------------------------------------------------------------------------


def test_a_valid_file_replaces_the_whole_table_in_one_step(conn):
    cm.load(conn, _file(_disk(), _disk(model="Old Model 9")), "upload")
    assert len(_rows(conn)) == 2
    assert cm.load(conn, _file(_disk(median_mbps=300)), "upload", "admin") == 1
    assert _rows(conn) == [{"model": MODEL, "median_mbps": 300, "servers": 5, "samples": 31}]
    assert _events(conn, "community_loaded")[-1].startswith("upload: 1 דגמים")


def test_a_refused_file_changes_nothing_and_is_journaled_with_its_reason(conn):
    cm.load(conn, _file(), "upload")
    before = _rows(conn)
    with pytest.raises(cm.CommunityFileError):
        cm.load(conn, _file(_disk(model="10.1.2.3")), "pull")
    assert _rows(conn) == before
    assert "נראה כמו זהות" in _events(conn, "community_rejected")[0]


def test_lookup_knows_only_what_was_loaded(conn):
    assert cm.lookup(conn, MODEL) is None
    cm.load(conn, _file(), "upload")
    assert cm.lookup(conn, MODEL)["median_mbps"] == 410
    assert cm.lookup(conn, "Other") is None and cm.lookup(conn, None) is None and cm.lookup(conn, "") is None


# --- the voluntary pull -----------------------------------------------------------------------------


def _never():
    raise AssertionError("the pull went out while the setting is off")


def test_off_by_default_nothing_is_tried_and_nothing_is_written(conn):
    assert cm.enabled(conn) is False
    assert community_pull.pull_if_enabled(conn, _never) is None
    assert _events(conn, "community_pull_ok") == [] and _events(conn, "community_pull_failed") == []
    for raw in ("True", "1", "yes", "", "false"):
        db.set_setting(conn, cm.SETTING, raw)
        assert community_pull.pull_if_enabled(conn, _never) is None, raw


def test_on_it_pulls_and_reads_the_file(conn):
    db.set_setting(conn, cm.SETTING, "true")
    assert community_pull.pull_if_enabled(conn, _file) is True
    assert _rows(conn)[0]["model"] == MODEL and _events(conn, "community_pull_ok") == ["1 דגמים"]
    status = cm.status(conn)
    assert status["last_pull"]["ok"] is True and status["loaded"]["models"] == 1 and status["loaded"]["via"] == "pull"


@pytest.mark.parametrize("exc,why", [
    (urllib.error.URLError("no route"), "URLError"),
    (TimeoutError("timed out"), "TimeoutError"),
    (urllib.error.HTTPError(cm.URL, 404, "Not Found", None, None), "404"),
])
def test_a_failed_pull_is_a_visible_journal_row_and_the_table_stays(conn, exc, why):
    """Principle 5: "could not read it" is not "nothing new" -- it is said. #4890: in our own sentence; the system's text
    (resolver, OpenSSL, sqlite) goes to the server log only (SECURITY.md, #2543)."""
    cm.load(conn, _file(), "upload")
    db.set_setting(conn, cm.SETTING, "true")

    def get():
        raise exc
    assert community_pull.pull_if_enabled(conn, get) is False
    detail = _events(conn, "community_pull_failed")[0]
    assert detail and len(_rows(conn)) == 1
    last = cm.status(conn)["last_pull"]
    assert last["ok"] is False and last["detail"] == detail
    if why == "404":
        assert why in detail                                  # a number, not system text
    else:
        assert "הפרטים ביומן השרת" in detail and why not in detail and "no route" not in detail and "timed out" not in detail


@pytest.mark.parametrize("raw", ["[SSL: CERTIFICATE_VERIFY_FAILED] (_ssl.c:1010)", "Name or service not known"])
def test_the_raw_text_of_an_unreachable_file_goes_to_the_server_log_only(conn, caplog, raw):
    caplog.set_level("WARNING", logger="imagesrv.community")
    db.set_setting(conn, cm.SETTING, "true")

    def get():
        raise urllib.error.URLError(raw)
    assert community_pull.pull_if_enabled(conn, get) is False
    detail = _events(conn, "community_pull_failed")[0]
    assert raw not in detail and "URLError" not in detail and "הפרטים ביומן השרת" in detail
    assert raw not in cm.status(conn)["last_pull"]["detail"]
    assert raw in " | ".join(r.getMessage() for r in caplog.records)      # the operator of the server still finds it


def test_the_raw_text_of_a_store_failure_goes_to_the_server_log_only(conn, caplog, monkeypatch):
    caplog.set_level("WARNING", logger="imagesrv.community")
    db.set_setting(conn, cm.SETTING, "true")
    raw = "unable to open database file /var/lib/imagesrv/imagesrv.db"

    def boom(*_a, **_k):
        raise RuntimeError(raw)
    monkeypatch.setattr(cm, "load", boom)
    assert community_pull.pull_if_enabled(conn, _file) is False
    detail = _events(conn, "community_pull_failed")[0]
    assert raw not in detail and "/var/lib" not in detail and "הפרטים ביומן השרת" in detail and "לא נשמר" in detail
    assert raw not in cm.status(conn)["last_pull"]["detail"]
    assert raw in caplog.text                                 # log.exception: the traceback carries it


def test_a_pulled_file_that_fails_the_schema_is_refused_whole_and_said(conn):
    cm.load(conn, _file(), "upload")
    db.set_setting(conn, cm.SETTING, "true")
    assert community_pull.pull_if_enabled(conn, lambda: _file(_disk(model="aabbccddeeff"))) is False
    assert "הקובץ נדחה" in _events(conn, "community_pull_failed")[0]
    assert _rows(conn) == [{"model": MODEL, "median_mbps": 410, "servers": 5, "samples": 31}]


def test_the_pull_address_is_one_public_file_over_https():
    assert cm.URL == "https://raw.githubusercontent.com/NadavOked/ImageSrv/main/community/hardware-models.json"


# --- the brain: prior knowledge, shadow, local always wins -------------------------------------------


def _speed(conn, serial, mbps, model=MODEL):
    conn.execute("INSERT INTO model_speeds (session_id, serial, model, mac, mbps, at) VALUES (?,?,?,?,?,?)",
                 (f"s-{serial}", serial, model, MAC, mbps, db.now_iso()))
    conn.commit()


def _decisions(conn, serial="X"):
    return memory.decisions(conn, kind="disk", key=serial, rule=community.RULE)


def test_with_no_local_base_the_community_number_is_recorded_in_shadow_and_the_answer_is_unchanged(conn):
    cm.load(conn, _file(), "upload")                                     # median 410, 5 servers, 31 samples
    got = learn_models.judge(conn, MODEL, "X", 200)                      # 200 < 0.7 * 410
    assert got["slow"] is None and got["median"] is None and got["text_he"] is None, "the displayed answer is the old code's"
    (row,) = _decisions(conn)
    assert (row["mode"], row["verdict"], row["action"]) == ("shadow", community.SLOW, community.ACTION)
    assert row["evidence"][0] == "source=community", "every decision that leaned on the community says so"
    facts = row["evidence"][1]
    assert (facts["mbps"], facts["community_median_mbps"], facts["servers"], facts["samples"]) == (200, 410, 5, 31)
    assert facts["file_generated"] == "2026-12-01T03:00:00Z" and "קהילה" in row["reason"]


def test_a_normal_disk_is_recorded_as_normal(conn):
    cm.load(conn, _file(), "upload")
    learn_models.judge(conn, MODEL, "X", 400)
    assert [d["verdict"] for d in _decisions(conn)] == [community.OK]


def test_a_local_base_always_wins_and_the_brain_writes_nothing(conn):
    cm.load(conn, _file(), "upload")                                     # the community says 410
    for serial, mbps in (("A", 100), ("B", 110), ("C", 90)):             # this server measured ~100 for the same model
        _speed(conn, serial, mbps)
    got = learn_models.judge(conn, MODEL, "X", 95)
    assert got["slow"] is False and got["median"] == 100, "judged against the local median, not the community's 410"
    assert _decisions(conn) == []


def test_two_local_measurements_are_not_a_base_yet_and_the_community_speaks(conn):
    cm.load(conn, _file(), "upload")
    _speed(conn, "A", 100)
    _speed(conn, "B", 110)                                               # MIN_SAMPLES is 3
    assert learn_models.judge(conn, MODEL, "X", 100)["slow"] is None
    assert len(_decisions(conn)) == 1


@pytest.mark.parametrize("servers,samples", [(community.MIN_SERVERS - 1, 50), (community.MIN_SERVERS, community.MIN_SAMPLES - 1)])
def test_too_few_servers_or_measurements_is_not_a_prior(conn, servers, samples):
    cm.load(conn, _file(_disk(servers=servers, samples=samples)), "upload")
    learn_models.judge(conn, MODEL, "X", 100)
    assert _decisions(conn) == []


def test_unknown_model_nothing_loaded_or_no_measurement_records_nothing(conn):
    learn_models.judge(conn, MODEL, "X", 100)                            # nothing loaded
    cm.load(conn, _file(), "upload")
    learn_models.judge(conn, "Unknown Model", "X", 100)                  # the community does not know it
    learn_models.judge(conn, MODEL, "X", None)                           # this disk was not measured
    learn_models.judge(conn, MODEL, None, 100)                           # no serial to attach it to
    assert _decisions(conn) == []


def test_the_same_wave_polled_again_is_one_row_and_a_new_measurement_is_a_new_row(conn):
    cm.load(conn, _file(), "upload")
    for _ in range(3):
        learn_models.judge(conn, MODEL, "X", 200)
    assert len(_decisions(conn)) == 1
    learn_models.judge(conn, MODEL, "X", 210)
    assert len(_decisions(conn)) == 2


def test_brain_off_records_nothing(conn):
    cm.load(conn, _file(), "upload")
    db.set_setting(conn, "brain_veto_mode", "off")
    learn_models.judge(conn, MODEL, "X", 200)
    assert _decisions(conn) == []


def test_a_brain_failure_never_changes_what_judge_answers(conn, monkeypatch):
    cm.load(conn, _file(), "upload")

    def boom(*a, **k):
        raise RuntimeError("memory is down")
    monkeypatch.setattr(memory, "record", boom)
    assert learn_models.judge(conn, MODEL, "X", 200)["slow"] is None


# --- the API ----------------------------------------------------------------------------------------


def test_api_is_off_by_default_and_shows_what_is_loaded(server):
    admin = server["admin"]
    assert admin.get("/api/console/settings").json()[cm.SETTING] == "false"
    got = admin.get("/api/console/community-models").json()
    assert got["enabled"] is False and got["loaded"]["models"] == 0 and got["last_pull"] is None and got["url"] == cm.URL
    assert admin.post("/api/console/settings", json={cm.SETTING: True}).status_code == 200
    assert admin.get("/api/console/community-models").json()["enabled"] is True


def test_api_upload_takes_a_valid_file_and_refuses_a_bad_one_in_hebrew(server):
    admin, conn = server["admin"], server["ctx"].conn
    ok = admin.post("/api/console/community-models", content=_file())
    assert ok.status_code == 200 and ok.json() == {"ok": True, "models": 1}
    assert admin.get("/api/console/community-models").json()["loaded"] == {
        "models": 1, "generated": "2026-12-01T03:00:00Z", "loaded_at": cm.status(conn)["loaded"]["loaded_at"], "via": "upload"}
    bad = admin.post("/api/console/community-models", content=_file(_disk(model="10.9.9.9")))
    assert bad.status_code == 400 and "נראה כמו זהות" in bad.json()["detail"]
    assert admin.post("/api/console/community-models", content=b"nope").status_code == 400
    assert len(_rows(conn)) == 1, "the refused files changed nothing"


def test_api_deploy_may_not_see_or_upload_anything(server):
    deploy = server["deploy"]
    assert deploy.get("/api/console/community-models").status_code == 403
    assert deploy.post("/api/console/community-models", content=_file()).status_code == 403
    assert deploy.post("/api/console/settings", json={cm.SETTING: "true"}).status_code == 403
    assert _rows(server["ctx"].conn) == []
