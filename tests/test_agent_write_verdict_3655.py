"""#3655 סעיף 4 (A5): הסוכן שואל את המוח "האם הדיסק איטי" ומבצע את הפסק (`agent/lib/restore/writeverdict.sh`).

מה שנבדק:

- **יש פסק = הסוכן אינו משווה כלל.** `_wc_slow_why` מוחלף בסטאב שמסמן שנקרא; פסק `SLOW` מדפיס את הסיבה של המוח, פסק `OK` מדפיס כלום,
  ושניהם בלי שההשוואה המקומית רצה. דיסק ש-31 MB/s נמצא מתחת לרצפה והמוח אומר `OK` -- עובר (המוח הוא המקור היחיד).
- **אין פסק = ההשוואה של הסוכן** (ברירת המחדל הבטוחה): `null` (צל), שרת שלא ענה, פסק שאינו מוכר, `SLOW` בלי סיבה. "לא קיבלתי תשובה" אינו "תקין".
- **שרת שנפל נשאל פעם אחת בסבב**, לא פעם לכל דיסק (`wv.down`), וחוזר להישאל אחרי `WV_DOWN_S`.
- **מה שנשלח:** הדיסק, הסוג, הרצפה שחלה עליו (ל-HDD במתג דלוק: זו של ה-HDD), המתג, ושאר המגירות -- בלי הדיסק עצמו.
- **השרשרת האמיתית:** `write_speed_verdict` מכשיל דיסק בשמו לפי הסיבה של המוח, גם כשהמדידה שלו מעל הרצפה; ובלי הספרייה הנטענת הוא משווה כמו קודם.
- **התאמה:** `server.brain.writejudge.judge` נותן בדיוק מה ש-`_wc_slow_why` נותן, על אותה טבלה (אותו נוסח, אותם מספרים).

**בקרה שלילית:** בבסיס אין `writeverdict.sh`, והשורה ב-`write_speed_verdict` קוראת ישר ל-`_wc_slow_why`.
"""

from __future__ import annotations

import json
import shutil

import pytest
from test_smart import AGENT, BASH, posix, sh  # noqa: F401

from agentlib import flat_lib
from native import requires_native

pytestmark = requires_native(("bash", BASH), ("jq", shutil.which("jq")))

LIBS = ("common", "waits", "sysinfo", "diskinfo", "progress", "failmark", "writecheck", "writeverdict")
ALL = "sda 31 מוצק\nsdb 400 מוצק\nsdc 380 מוצק\n"


def run(tmp_path, body: str, *, libs=LIBS, reply: str | None = None, post_rc: int = 0, env: str = "") -> dict:
    """body רץ אחרי הטעינה, עם `http_post_json` מדומה: מוסיף שורה ל-`posts`, שומר את הגוף ב-`wv.req.N`, ועונה `reply` (או נכשל)."""
    run_dir = tmp_path / "run"
    run_dir.mkdir(exist_ok=True)
    (tmp_path / "reply.json").write_text(reply if reply is not None else "{}", encoding="utf-8", newline="\n")
    prelude = "".join(f"[ ! -f {posix(flat_lib())}/{n}.sh ] || . {posix(flat_lib())}/{n}.sh; " for n in libs)
    stub = (f'http_post_json() {{ echo "$1" >> {posix(run_dir)}/posts; cp "$2" {posix(run_dir)}/req.$(wc -l < {posix(run_dir)}/posts); '
            f'[ {post_rc} = 0 ] || return {post_rc}; cat {posix(tmp_path)}/reply.json; }}; ')
    out = sh(f"export RUN_DIR={posix(run_dir)!r} SYSROOT={posix(tmp_path / 'sysroot')!r} MAC=aa:bb:cc:00:00:01 SERVER=http://srv {env}; "
             f"{prelude}{stub}{body}")
    log = run_dir / "agent.log"
    posts = run_dir / "posts"
    return {"rc": out.returncode, "out": out.stdout.strip(), "err": out.stderr, "run": run_dir,
            "log": log.read_text(encoding="utf-8") if log.exists() else "",
            "posts": posts.read_text().split() if posts.exists() else []}


def said(verdict: str | None, reason: str = "") -> str:
    return json.dumps({"ok": True, "verdict": None if verdict is None else {"verdict": verdict, "reason": reason}}, ensure_ascii=False)


LOCAL = '_wc_slow_why() { printf "LOCAL"; }; '
ASK = "wv_slow_why sda \"$(printf '%s\n' 'sda 31 מוצק' 'sdb 400 מוצק' 'sdc 380 מוצק')\" 50 '' ''; echo \"|rc=$?\""


def test_the_brains_slow_is_carried_out_and_the_local_comparison_does_not_run(tmp_path):
    r = run(tmp_path, LOCAL + ASK, reply=said("SLOW", "איטי — 31 MB/s, מתחת לסף 50 MB/s"))
    assert r["out"] == "איטי — 31 MB/s, מתחת לסף 50 MB/s|rc=0", r
    assert r["posts"] == ["http://srv/api/v1/agent/write-verdict"]


def test_the_brains_ok_beats_a_number_under_the_floor_and_nothing_is_compared(tmp_path):
    r = run(tmp_path, LOCAL + ASK, reply=said("OK"))
    assert r["out"] == "|rc=0", r                 # no LOCAL, no reason: the brain is the one voice


@pytest.mark.parametrize("reply,post_rc", [
    (said(None), 0),                           # shadow: the server writes it down and says nothing
    ("{}", 0), ("not json", 0),                # a server that does not speak of it
    (said("SLOW", ""), 0),                     # SLOW with no reason is no word
    (said("MAYBE", "x"), 0),
    ('{"ok":true,"verdict":"SLOW"}', 0),
    (said(None), 22),                          # the call failed (404 from an old server, a dead server)
])
def test_no_word_is_the_agents_own_comparison_never_fine(tmp_path, reply, post_rc):
    r = run(tmp_path, LOCAL + ASK, reply=reply, post_rc=post_rc)
    assert r["out"] == "LOCAL|rc=0", r


def test_a_dead_server_is_asked_once_for_the_round_and_again_after_the_pause(tmp_path):
    body = LOCAL + ASK + "; " + ASK + "; echo 0 > $RUN_DIR/wv.down; " + ASK
    r = run(tmp_path, body, post_rc=22, env="WV_DOWN_S=120")
    assert r["out"].count("LOCAL") == 3 and len(r["posts"]) == 2, r      # the 2nd is skipped; the 3rd (down since 1970) asks again
    assert "the server did not answer" in r["log"]


def test_what_is_sent_is_the_disk_its_floor_and_the_others_without_itself(tmp_path):
    r = run(tmp_path, LOCAL + ASK, reply=said(None), env="WC_HDD=off")
    sent = json.loads((r["run"] / "req.1").read_text(encoding="utf-8"))
    assert sent == {"mac": "aa:bb:cc:00:00:01", "hdd": "off", "disk": {"dev": "sda", "mbps": 31, "kind": "מוצק", "floor": 50, "note": ""},
                    "peers": [{"dev": "sdb", "mbps": 400, "kind": "מוצק"}, {"dev": "sdc", "mbps": 380, "kind": "מוצק"}]}, sent


def test_a_mechanical_disk_with_the_switch_on_is_sent_with_its_own_floor_and_note(tmp_path):
    body = LOCAL + "wv_slow_why sdb \"$(printf '%s\n' 'sda 300 מוצק' 'sdb 25 מכני')\" 50 22 ' (הציפייה שנלמדה)'"
    r = run(tmp_path, body, reply=said(None), env="WC_HDD=on")
    sent = json.loads((r["run"] / "req.1").read_text(encoding="utf-8"))
    assert sent["hdd"] == "on" and sent["disk"] == {"dev": "sdb", "mbps": 25, "kind": "מכני", "floor": 22, "note": " (הציפייה שנלמדה)"}
    assert sent["peers"] == [{"dev": "sda", "mbps": 300, "kind": "מוצק"}]


def test_a_disk_that_was_not_measured_is_not_asked_about(tmp_path):
    r = run(tmp_path, LOCAL + "wv_slow_why sdz \"$(printf '%s\n' 'sda 31 מוצק')\" 50 '' ''", reply=said("OK"))
    assert r["out"] == "LOCAL" and r["posts"] == []         # nothing to judge: the old function says its own "nothing"


# --- השרשרת האמיתית: write_speed_verdict ---------------------------------------------------------------------------------------


def chain(tmp_path, disks: dict[str, int], *, libs=LIBS, reply: str | None = None, post_rc: int = 0) -> dict:
    (tmp_path / "manifest.json").write_text("{}", encoding="utf-8")
    pre = ""
    for name, mbps in disks.items():
        t = tmp_path / "run" / "targets" / name
        t.mkdir(parents=True)
        q = tmp_path / "sysroot" / "sys" / "block" / name / "queue"
        q.mkdir(parents=True)
        (q / "rotational").write_text("0\n", newline="\n")
        for f, v in (("state", "writing"), ("write_check_state", "ok"), ("write_check_mbps", str(mbps))):
            (t / f).write_text(v + "\n" if f == "state" else v, newline="\n")
    r = run(tmp_path, f"write_speed_verdict {posix(tmp_path / 'manifest.json')} {' '.join(disks)}; echo RC=$?", libs=libs, reply=reply, post_rc=post_rc)
    for name in disks:
        t = tmp_path / "run" / "targets" / name
        r[name] = ((t / "state").read_text().strip(), (t / "error").read_text().strip() if (t / "error").exists() else "")
    return r


def test_the_chain_fails_a_disk_by_the_brains_reason_even_above_the_floor(tmp_path):
    r = chain(tmp_path, {"sda": 400, "sdb": 390}, reply=said("SLOW", "איטי — 400 MB/s: הסיבה של המוח"))
    assert r["sda"] == ("failed", "איטי — 400 MB/s: הסיבה של המוח") and r["sdb"][0] == "failed", r
    assert "RC=1" in r["out"]


def test_the_chain_passes_a_disk_the_brain_calls_ok_though_it_is_under_the_floor(tmp_path):
    r = chain(tmp_path, {"sda": 31, "sdb": 400}, reply=said("OK"))
    assert r["sda"][0] == "writing" and r["sdb"][0] == "writing" and "RC=0" in r["out"], r


def test_the_chain_without_a_word_is_the_comparison_it_always_was(tmp_path):
    r = chain(tmp_path, {"sda": 31, "sdb": 400}, reply=said(None))
    state, why = r["sda"]
    why = "".join(c for c in why if c not in "\u2066\u2067\u2068\u2069")   # #2900: the agent isolates the numbers of a Hebrew line for the bidi algorithm
    assert (state, why) == ("failed", "איטי — 31 MB/s, מתחת לסף 50 MB/s") and r["sdb"][0] == "writing", r


def test_the_chain_without_the_library_loaded_still_compares(tmp_path):
    r = chain(tmp_path, {"sda": 31, "sdb": 400}, libs=LIBS[:-1], reply=said("OK"))
    assert r["sda"][0] == "failed" and r["posts"] == [], r        # no writeverdict.sh: no question, and a slow disk stays slow


# --- ההתאמה לשרת ---------------------------------------------------------------------------------------------------------------

CASES = [   # (the disk, [(dev, mbps, kind)], floor, hdd_switch, note)
    ("sda", 31, "מוצק", [("sdb", 400, "מוצק")], 50, "", ""),
    ("sda", 120, "מוצק", [("sdb", 400, "מוצק"), ("sdc", 380, "מוצק")], 50, "", ""),
    ("sda", 120, "מוצק", [("sdb", 400, "מוצק"), ("sdc", 381, "מוצק"), ("sdd", 200, "מוצק")], 50, "", ""),   # an odd median
    ("sda", 120, "מוצק", [("sdb", 400, "מכני"), ("sdc", 380, "מכני")], 50, "", ""),
    ("sda", 120, "?", [("sdb", 400, "?"), ("sdc", 380, "?")], 50, "", ""),
    ("sda", 200, "מוצק", [("sdb", 400, "מוצק"), ("sdc", 400, "מוצק")], 50, "", ""),                      # exactly half: not slow
    ("sdb", 80, "מכני", [("sda", 300, "מוצק")], 50, "off", ""),
    ("sdb", 15, "מכני", [("sda", 300, "מוצק")], 50, "on", " (הערכת פתיחה ל-HDD, לא נמדדה)"),
    ("sdb", 25, "מכני", [("sdc", 90, "מכני"), ("sdd", 90, "מכני")], 50, "on", " (הציפייה שנלמדה ל-HDD הזה)"),
    ("sda", 60, "מוצק", [("sdb", 61, "מוצק")], 50, "off", ""),
]


@pytest.mark.parametrize("dev,mbps,kind,peers,floor,hdd,note", CASES)
def test_the_server_judge_is_the_agents_comparison(tmp_path, dev, mbps, kind, peers, floor, hdd, note):
    from server.brain import writejudge
    everyone = " ".join(f"'{d} {m} {k}'" for d, m, k in [(dev, mbps, kind), *peers])
    hfloor = 22 if hdd == "on" and kind == "מכני" else ""
    r = run(tmp_path, f"WC_HDD={hdd}; _wc_slow_why {dev} \"$(printf '%s\n' {everyone})\" {floor} '{hfloor}' '{note}'", libs=LIBS[:-1])
    me = writejudge.one({"dev": dev, "mbps": mbps, "kind": kind, "floor": (hfloor or 0) if hdd == "on" and kind == "מכני" else floor, "note": note})
    verdict, reason = writejudge.judge(me, [writejudge.one({"dev": d, "mbps": m, "kind": k}) for d, m, k in peers], hdd)
    # #4948 wraps the numbers of the agent's texts in bidi isolates (U+2066/U+2069); the words and numbers are what must agree
    said_here = r["out"].replace("\u2066", "").replace("\u2069", "")
    assert said_here == reason, (r, verdict, reason)
    assert (verdict == "SLOW") == bool(r["out"])
