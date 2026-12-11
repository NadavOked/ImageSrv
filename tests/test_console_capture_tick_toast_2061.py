"""#2061 C7 -- a server that does not answer lights the error toast once, not on every 2-second tick.

`startStatusWatch` samples the capture tasks every 2 s; a failed sample used to call `toast(e.message)` each time, and a toast
stays 2.6 s, so the same sentence was on screen without a break for as long as the server was silent. The page already keeps the
failure itself (`HOME.err.tasks`, drawn as "לא נקראו: משימות"), so the toast only has to say it when it is NEW: the previous
sample succeeded, or the reason is another one.

The test runs the REAL `startStatusWatch` and `captureTickFailed` from console.js under node, with a fake `setInterval` that hands
back the tick, a `loadCaptures` that fails or succeeds on demand, and a `toast` that records.

Negative control: console.js back to main -- the tick calls `toast(e.message)` itself; the first test sees 4 toasts, not 1.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess

from console_src import console_js
from native import requires_native

NODE = shutil.which("node")


def _fn(name: str, js: str, optional: bool = False) -> str:
    m = re.search(rf"^function {name}\(.*?^\}}", js, re.M | re.S)
    assert m or optional, name
    return m.group(0) if m else ""


PROBE_HEAD = """
const toasts = []; let tick = null; let mode = "fail", reason = "boom";
const toast = (m) => toasts.push(m);
const setInterval = (fn) => { tick = fn; return 1; }, clearInterval = () => {};
const document = { hidden: false };
const ME = { role: "admin" }; let current = "home", pollTimer = null, MACHINES_CLASS = false, BOOT_PREVIEW_AT = 0;
let HOME = { err: {} };
const isAdmin = () => true, refreshStatus = () => {}, refreshServerDots = () => {}, refreshGroupLive = () => Promise.resolve();
const loadCaptures = () => mode === "fail" ? Promise.reject(new Error(reason)) : Promise.resolve();
const flush = () => new Promise((r) => setImmediate(r));
const step = async (m, r) => { mode = m; if (r) reason = r; tick(); await flush(); };
"""


def _run(tmp_path, body: str) -> dict:
    js = console_js()
    probe = tmp_path / "probe.cjs"
    # the old tick had the toast inline: no captureTickFailed to find -- then the VALUE (4 toasts, not 1) fails the test
    probe.write_text(PROBE_HEAD + _fn("captureTickFailed", js, optional=True) + "\n" + _fn("startStatusWatch", js) + "\n"
                     + "(async () => { startStatusWatch();\n" + body + "\n"
                     + "console.log(JSON.stringify({ toasts, err: HOME.err.tasks === undefined ? null : HOME.err.tasks }));\n})();\n",
                     encoding="utf-8", newline="\n")
    got = subprocess.run([NODE, str(probe)], capture_output=True, text=True, encoding="utf-8",
                         stdin=subprocess.DEVNULL, timeout=60)
    assert got.returncode == 0, got.stderr
    return json.loads(got.stdout)


@requires_native(("node", NODE))
def test_a_silent_server_lights_the_toast_once_and_the_failure_stays_on_the_page(tmp_path):
    out = _run(tmp_path, 'for (let i = 0; i < 4; i++) await step("fail");')
    assert out["toasts"] == ["boom"], out
    assert out["err"] == "boom", "the failure itself is still kept for the page (principle 5)"


@requires_native(("node", NODE))
def test_a_new_outage_and_a_new_reason_each_say_it_again(tmp_path):
    out = _run(tmp_path, 'await step("fail"); await step("fail"); await step("ok"); await step("fail"); await step("fail", "other"); await step("fail");')
    assert out["toasts"] == ["boom", "boom", "other"], out   # outage 1, outage 2 after a good sample, then a different reason
    assert out["err"] == "other"


@requires_native(("node", NODE))
def test_a_good_sample_clears_the_failure(tmp_path):
    out = _run(tmp_path, 'await step("fail"); await step("ok");')
    assert out["toasts"] == ["boom"] and out["err"] is None, out
