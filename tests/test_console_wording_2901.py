"""#2901 (a console slice): what the operator reads in the permissions page and the journal.

Three behaviours, each run on the real console code in node:
- the permissions page shows no Issue number and no "API paths" wording;
- a raw English sentence in a journal row of any event goes behind "technical details";
- the "no endpoint" tooltips say it in Hebrew about the server.
"""

import re
import shutil
import subprocess
from pathlib import Path

from console_src import console_js
from native import requires_native

REPO = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


def _node(probe: str, blocks: list[str]) -> None:
    result = subprocess.run([NODE, "-"], cwd=REPO, input="\n".join([*blocks, probe]),
                            capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert result.returncode == 0, result.stderr


def _functions(source: str, names: tuple[str, ...]) -> list[str]:
    pattern = r"^function (" + "|".join(names) + r")\([^\n]*\n.*?^}"
    return [m[0] for m in re.finditer(pattern, source, re.M | re.S)]


@requires_native(("node", NODE))
def test_permissions_page_shows_no_issue_number_and_no_api_wording():
    source = console_js()
    matrix = re.search(r"^const ROLE_MATRIX = \[.*?^\];", source, re.M | re.S)[0]
    blocks = [matrix, *_functions(source, ("permissions",)), re.search(r"^const ESC_MAP = .*", source, re.M)[0],
              *_functions(source, ("esc",))]
    probe = r"""
const assert = require("node:assert/strict");
const USERS = [{username: "admin", role: "admin"}], usersError = "", currentTab = 0;
const pagePlaceholder = () => "", userRowHtml = () => "", uiIcon = () => "";
const UI = {
  objHeader: () => "", pill: () => "", note: () => "",
  card: (o) => o.body || "", status: (cls, text) => text,
  datagrid: (o) => o.rows.map((r) => (Array.isArray(r) ? r.join("|") : String(r))).join("\n"),
};
const html = permissions();
assert.match(html, /אין הרשאה שקטה/);                      // the page really rendered the permission notes
assert.match(html, /title="[^"]*room_operator[^"]*"/);     // the hover details are still there
assert.doesNotMatch(html, /#\d{3,5}/, "an Issue number reached the operator");
assert.doesNotMatch(html, /נתיבי ה-API/, "API wording reached the operator");
assert.match(html, /הפרטים הטכניים שלו/);
for (const row of ROLE_MATRIX) assert.doesNotMatch(row[3], /#\d{3,5}/, row[0]);
"""
    _node(probe, blocks)


@requires_native(("node", NODE))
def test_journal_row_hides_a_raw_english_sentence_for_any_event():
    source = console_js()
    blocks = [re.search(r"^const ESC_MAP = .*", source, re.M)[0],
              *_functions(source, ("esc", "isRawTechnical", "isSystemDiagnostic", "technicalDetails",
                                   "journalDiagnostic", "logRowHtml", "openLogDetail"))]
    probe = r"""
const assert = require("node:assert/strict");
const journalCls = () => "warn";
const isToday = () => true, fmtDate = () => "", fmtHour = () => "";
const LOG_SEV_HE = {}, LOG_SEV_SHORT = {};
const UI = {pill: () => "", status: () => "", kv: (pairs) => pairs.map((p) => p[1]).join("")};
let drawer;
const openDrawer = (_title, body) => { drawer = body; };
const LOG = {rows: []};
const raw = "machine identity could not be verified: no DHCP lease for this mac";
LOG.rows.push({label: "זהות מחשב לא אומתה", event: "hello_rejected", text: raw});
const row = logRowHtml(LOG.rows[0], 0).cells[0];
assert.doesNotMatch(row, /DHCP lease|identity could not/, "raw English stayed in the journal row");
assert.match(row, /פירוט טכני · הפירוט בפרטי האירוע/);
assert.doesNotMatch(row, /שגיאת מערכת/, "an informational event is not a system error");
openLogDetail(0);
assert.match(drawer, /<details[^>]*><summary>פרטים טכניים<\/summary><code dir="ltr">machine identity could not be verified: no DHCP lease for this mac<\/code><\/details>/);
// what is not an English sentence stays where it was
LOG.rows.push({label: "מחשב אתחל שוב ושוב", event: "boot_loop_local", text: "LAB303-03"});
LOG.rows.push({label: "סבב נפתח", event: "session_open", text: "Office 2024 לכיתה 303"});
LOG.rows.push({label: "העברה נכשלה", event: "storage_transfer_failed", text: "timeout"});
for (const [i, want] of [[1, /LAB303-03/], [2, /Office 2024 לכיתה 303/], [3, /timeout/]])
  assert.match(logRowHtml(LOG.rows[i], i).cells[0], want);
// a server error with an Errno keeps its old wording
LOG.rows.push({label: "שגיאת שרת", event: "server_error", text: "[Errno 13] Permission denied: '/x'"});
assert.match(logRowHtml(LOG.rows[4], 4).cells[0], /שגיאת מערכת · הפירוט בפרטי האירוע/);
"""
    _node(probe, blocks)


def test_no_endpoint_tooltips_speak_hebrew_about_the_server():
    source = console_js()
    titles = re.findall(r'<b title="([^"]*)">עדיין לא זמין</b>', source)
    assert len(titles) == 3, titles
    for title in titles:
        assert "endpoint" not in title.lower(), title
        assert title.startswith("השרת עדיין לא"), title


def test_no_unread_message_names_an_api_path_in_the_operators_line():
    """#2901 (Nadav 01/12, "כן, את כולם"): "X לא נקרא" says the screen's name in Hebrew; the path moves to a hover or to "פרטים טכניים"."""
    import glob
    paths = r"/(?:net(?:/\w+)?|sessions|monitor(?:/machines)?|storage-nodes|storage-locations|overview|health|users|ups|journal(?:/events)?|disks|drivers|vmupdate/network|tools/catalog)"
    bad = []
    for name in sorted(glob.glob(str(REPO / "server/static/*.js"))):
        text = Path(name).read_text(encoding="utf-8")
        code = re.sub(r"/\*.*?\*/", lambda m: chr(10) * m.group(0).count(chr(10)), text, flags=re.S)   # a comment is not the operator's line
        for n, line in enumerate(code.splitlines(), 1):
            line = re.sub(r"(?<!:)//.*$", "", line)
            if re.search(paths + r" לא נקרא", line) or re.search(r'>דורש API<|"דורש API|— דורש API', line):
                bad.append(f"{Path(name).name}:{n}")
    assert not bad, bad
