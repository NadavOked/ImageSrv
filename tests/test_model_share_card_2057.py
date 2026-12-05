"""#2057 (Nadav 01/12, mockup item 22 of the 01/12 package, approved): the settings card "שיתוף דגמי חומרה".

The card (`server/static/model_share.js`) sits under "עדכונים ותחזוקה": a switch (off by default), a warning that the report is
public, what would be sent right now (also while off, so it is seen before turning on), "פתח דיון" (active only while on) and
"הורד קובץ" (always active, for a server with no internet). The server sends nothing: the button is a link to GitHub.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "server" / "static"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")

#: the card's own file, run in a bare context with only what the console would give it (`esc`, `UI.note`, `api`).
HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const ctx = {esc: (s) => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'),
  UI: {note: (c, h) => `<div class="note ${c}">${h}</div>`}, api: async () => { throw new Error('boom'); }, console};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8') + '\n;this.run = (s) => { MODEL_SHARING = s.m; modelSharingError = s.err || ""; return modelShareHtml(); };'
  + 'this.load = async () => { await loadModelSharing(); return [MODEL_SHARING, modelSharingError]; };', ctx);
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
(async () => { const out = cases.map((c) => ctx.run(c)); out.push(JSON.stringify(await ctx.load())); console.log(JSON.stringify(out)); })();
"""

REPORT = {"schema": 1, "disks": [{"model": "Samsung SSD 870 EVO 500GB", "median_mbps": 412, "samples": 38},
                                 {"model": "WDC WD5000AAKX", "median_mbps": 118, "samples": 9}],
          "computers": ["HP ProDesk 600 G1", "Dell OptiPlex 7010"], "omitted": {"disks": 0, "computers": 1}}
URL = "https://github.com/NadavOked/ImageSrv/discussions/new?category=hardware-reports"


def _run(*states):
    with tempfile.TemporaryDirectory() as tmp:
        harness = Path(tmp) / "harness.js"
        harness.write_text(HARNESS, encoding="utf-8")
        proc = subprocess.run([NODE, str(harness), str(STATIC / "model_share.js")], input=json.dumps(list(states)), capture_output=True,
                              text=True, encoding="utf-8", stdin=None)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def _m(enabled, github=None, report=REPORT):
    return {"enabled": enabled, "report": report, "public": True, "repo": "NadavOked/ImageSrv", "github": github}


@needs_node
def test_off_shows_the_report_and_the_warning_and_open_discussion_is_disabled_and_download_is_not():
    off = _run({"m": _m(False)})[0]
    assert "הדוח ציבורי." in off and 'class="note warn"' in off
    assert "מה היה נשלח עכשיו" in off and "כך תראה את הדוח לפני שמדליקים" in off
    assert "Samsung SSD 870 EVO 500GB" in off and ">412<" in off and ">38<" in off
    assert "HP ProDesk 600 G1 · Dell OptiPlex 7010" in off
    assert re.search(r'<button class="btn primary sm" type="button" disabled>פתח דיון</button>', off)
    assert 'onclick="modelShareDownload()">הורד קובץ</button>' in off and "הורד קובץ</button>" in off
    assert not re.search(r'disabled>הורד קובץ', off)
    assert "כדי לפתוח דיון, הדליקו את השיתוף." in off
    assert "href=" not in off, "no link to GitHub while sharing is off"


@needs_node
def test_on_opens_the_prefilled_discussion_in_a_new_tab_without_opener():
    on = _run({"m": _m(True, {"url": URL, "with_text": True})})[0]
    assert f'<a class="btn primary sm" href="{URL}" target="_blank" rel="noopener noreferrer">פתח דיון</a>' in on
    assert "כדי לפתוח דיון" not in on and "disabled" not in on


@needs_node
def test_a_report_too_long_for_an_address_says_so_and_points_at_the_file():
    on = _run({"m": _m(True, {"url": "https://github.com/x/discussions/new", "with_text": False})})[0]
    assert "הדוח ארוך מדי לכתובת" in on and "הורידו את הקובץ" in on


@needs_node
def test_what_was_left_out_is_said_in_the_singular_and_the_plural_and_not_when_nothing_was():
    one, many, none = _run({"m": _m(False)}, {"m": _m(False, report={**REPORT, "omitted": {"disks": 2, "computers": 1}})},
                           {"m": _m(False, report={**REPORT, "omitted": {"disks": 0, "computers": 0}})})[:3]
    assert "דגם אחד לא נכלל, כי נראה כמו שם של מחשב ולא כמו דגם." in one
    assert "3 דגמים לא נכללו" in many
    assert "לא נכלל" not in none and "לא נכללו" not in none


@needs_node
def test_no_disks_measured_is_said_not_shown_as_an_empty_table():
    empty = _run({"m": _m(False, report={**REPORT, "disks": [], "computers": []})})[0]
    assert "עוד לא נמדד אף דיסק" in empty and "<table" not in empty and "<span class=\"muted\">אין</span>" in empty


@needs_node
def test_a_model_is_escaped_and_laid_out_left_to_right():
    html = _run({"m": _m(False, report={**REPORT, "disks": [{"model": "<b>X</b> & Y", "median_mbps": 1, "samples": 1}]})})[0]
    assert "<b>X</b>" not in html and "&lt;b&gt;X&lt;/b&gt; &amp; Y" in html and '<bdi dir="ltr">' in html


@needs_node
def test_a_report_that_could_not_be_read_is_an_error_not_an_empty_report():
    out = _run({"m": None, "err": "HTTP 500"}, {"m": None})
    assert 'class="note err"' in out[0] and "HTTP 500" in out[0] and "<table" not in out[0]
    assert "לא נטען" in out[1]
    assert json.loads(out[2]) == [None, "boom"], "a failed load keeps the failure and drops the old report"


def test_the_card_is_wired_into_the_settings_page_below_updates_and_loaded_with_the_settings():
    js, html, css = (STATIC / "console.js").read_text(encoding="utf-8"), (STATIC / "index.html").read_text(encoding="utf-8"), (STATIC / "console.css").read_text(encoding="utf-8")
    assert js.index('{ card: "update", title: "עדכונים ותחזוקה"') < js.index('{ card: "modelshare", title: "שיתוף דגמי חומרה", small: "כבוי כברירת מחדל"')
    assert re.search(r'\{ key: "share_models", card: "modelshare", label: "שיתוף דגמי חומרה בין התקנות", type: "switch",', js)
    assert 'g.card === "modelshare" && typeof modelShareHtml === "function" ? modelShareHtml()' in js
    assert 'typeof loadModelSharing === "function" && isAdmin()) await loadModelSharing();' in js
    assert re.search(r'<script src="model_share\.js\?v=__IMAGESRV_V__"></script>', html)
    assert ".ms-acts" in css and ".ms-tbl" in css
