"""#5554: the status table at the top of `docs/architecture/trident.md` (active / implemented but off / not connected).

The external review of the public repo asked for each capability to carry one of three levels; its example was FEC: in the binary, but the
server and the agent never pass `--fec`. Each "off" and "not connected" row stands on a default, and the tests read that default from
the code instead of from the doc: when someone turns one on, the row is false and the test says which one.
"""
import re
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "docs" / "architecture" / "trident.md").read_text(encoding="utf-8")


def _rows() -> dict[str, tuple[str, str]]:
    """capability -> (level, where in the code), from the table under "מצב היכולות"."""
    block = DOC.split("## מצב היכולות: מה פעיל ומה לא", 1)[1].split("\n## ", 1)[0]
    rows = {}
    for line in block.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == 4 and cells[1] in ("פעילה", "ממומשת, כבויה", "לא מחוברת"):
            rows[cells[0]] = (cells[1], cells[3])
    return rows


def _settings_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
    return conn


def test_the_table_has_all_three_levels_and_every_row_points_at_a_real_file():
    rows = _rows()
    assert {lvl for lvl, _ in rows.values()} == {"פעילה", "ממומשת, כבויה", "לא מחוברת"}
    assert len(rows) == 12
    for name, (_, where) in rows.items():
        for path in re.findall(r"`([\w./-]+\.(?:py|c|h|sh))(?::[\w.]+)?`", where):
            assert (ROOT / path).is_file(), f"{name}: {path} is not in the repo"


def test_fec_is_off_by_default_and_nothing_in_the_product_turns_it_on():
    from server.rounds.chunklog import fec_mode
    assert fec_mode({}) is None and fec_mode({"CHUNKCAST_FEC": "off"}) is None
    assert fec_mode({"CHUNKCAST_FEC": "rs"}) == "rs"      # the switch exists, it is the default that is off
    setters = []
    for top in ("deploy", "installer", "tools", "server", "agent/lib"):
        for f in (ROOT / top).rglob("*"):
            if f.is_file() and f.suffix in (".service", ".sh", ".py", ".conf", ".toml", ".env", ""):
                try:
                    text = f.read_text(encoding="utf-8")
                except (UnicodeDecodeError, OSError):
                    continue
                setters += [f"{f.relative_to(ROOT)}:{n}" for n, line in enumerate(text.splitlines(), 1)
                            if not line.lstrip().startswith("#") and re.search(r"""(CHUNKCAST_FEC\s*=\s*(on|rs)\b|["']--fec["'])""", line)]
    assert setters == [], f"something now turns FEC on, so the row 'כבויה' is false: {setters}"


def test_p2p_fill_and_carousel_are_off_with_no_setting():
    from server.brain import carousel, peer
    conn = _settings_db()
    assert peer.mode(conn) == peer.SHADOW
    from server.db import get_setting
    assert get_setting(conn, carousel.SETTING) != carousel.ON


def test_parallel_http_is_off_as_shipped():
    feed = (ROOT / "agent" / "lib" / "restore" / "chunkfeed.sh").read_text(encoding="utf-8")
    assert 'CHUNK_PARALLEL="${CHUNK_PARALLEL:-0}"' in feed


def test_segment_index_is_not_connected():
    """The four parts of #5006 are in the code, and the source is not connected: nothing calls `direct_open_stream`, nothing sends the
    early manifest, and the server's switch is off. The receiver goes into the open mode only on a manifest the server serves (#5521:
    `earlyread.sh`), so it is the one other file that sets `CHUNK_OPEN`."""
    for f in list((ROOT / "agent").rglob("*.sh")) + list((ROOT / "server").rglob("*.py")) + list((ROOT / "deploy").rglob("*")):
        if not f.is_file() or f.name in ("chunkindex.sh", "earlyread.sh"):
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        assert not re.search(r"\bCHUNK_OPEN\s*=", text), f"{f.relative_to(ROOT)} sets CHUNK_OPEN: the row 'לא מחוברת' is false"
    from server.db import get_setting
    assert get_setting(_settings_db(), "direct_stream_index") != "true"
    callers = [str(f.relative_to(ROOT)) for f in list((ROOT / "agent").rglob("*.sh")) + [ROOT / "agent" / "imagesrv-agent"]
               if f.is_file() and f.name != "directopen.sh" and re.search(r"\bdirect_open_(stream|upload)\b", f.read_text(encoding="utf-8"))]
    assert callers == [], f"the source opens a stream now, so the row 'לא מחוברת' is false: {callers}"
    sent = [str(f.relative_to(ROOT)) for f in (ROOT / "agent").rglob("*.sh") if "manifest-early" in f.read_text(encoding="utf-8")
            and f.name != "earlyread.sh"]
    assert sent == [], f"the source sends the early manifest now, so the row 'לא מחוברת' is false: {sent}"


def test_the_always_on_row_matches_the_engine():
    from server.rounds import chunksend
    assert chunksend.engine_of(None) == chunksend.CHUNK
    assert "engine_of" in _rows()["שידור מולטיקאסט במעבר אחד, בלי אישורים"][1]
