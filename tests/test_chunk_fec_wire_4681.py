"""#4681 (third slice) -- packet repair (`CHUNKCAST_FEC=on|rs`, the XOR and Reed-Solomon of the two earlier slices) reaches a real wave.

Before: the binary had the switch and nothing in the server or the agent set it, so no wave could run with repair. Now one setting
-- the SERVER's environment, `CHUNKCAST_FEC`, off unless asked for -- decides both sides: the sender the server starts inherits it
as it stands, and `session.chunk.fec` tells the receivers, whose `chunk_gate` exports it for `chunkcast recv`.

Server: `chunklog.fec_mode` and `session_fields` (a real engine, the rig of test_chunksend_2533.py). Agent: the real `chunk_gate`
in bash, then what `chunkcast recv` would find in its environment.

**Negative control:** reverting `chunklog.py`, `chunksend.py` and `chunkgate.sh` fails every test here that asks for repair (no
`fec` in the session, `CHUNKCAST_FEC` empty at the receiver); the "off" tests pass in both states, as they must.

The sender needs no change of its own (it inherits the server's environment, as before), so the tests of the sender -- the dict of
`sender_env` and the real child of the engine's runner -- are guards that pass in BOTH states: they prove the switch reaches the
process that `chunkcast send` is, in its environment (there is no `--fec` in its argv, by design), not that the PR put it there.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys

import pytest

from native import requires_native
from test_agent import AGENT, BASH, posix
from test_chunk_reader_default_3535 import production  # noqa: F401 -- pytest fixture: the engine's own runner, logs under tmp
from test_chunksend_2533 import SID, rig  # noqa: F401 -- pytest fixture

from server.rounds import chunklog

REPO = AGENT.parent
JQ_FN = "" if shutil.which("jq") else f'jq() {{ python "{posix(REPO / "tests" / "jq_shim.py")}" "$@"; }}; '
CHUNK = {"group": "239.84.82.1", "port": 17713, "key": "0123456789abcdef"}


@pytest.mark.parametrize("value,mode", [("on", "on"), ("rs", "rs"), ("off", None), ("", None), ("onn", None), ("RS", None)])
def test_fec_mode_is_what_the_servers_environment_says_and_nothing_else(value, mode):
    assert chunklog.fec_mode({"CHUNKCAST_FEC": value}) == mode


def test_fec_mode_is_off_when_the_variable_is_not_set():
    assert chunklog.fec_mode({}) is None


@pytest.mark.parametrize("value", ["on", "rs"])
def test_the_sender_the_server_starts_inherits_the_switch_as_it_stands(value):
    env = chunklog.sender_env(["chunkcast", "send", "--file", "/x/part1.zst"], {"CHUNKCAST_FEC": value, "PATH": "/bin"})
    assert env is not None and env["CHUNKCAST_FEC"] == value


#: stands in for `chunkcast send`: says what its environment holds for the switch (a line that is not progress, so `log_tail` reads it)
CHILD = "import os; print('fec=%s' % os.environ.get('CHUNKCAST_FEC'))"


def _fec_the_child_sees(production) -> str:    # noqa: F811
    process = production["runner"]([sys.executable, "-c", CHILD, "--file", str(production["part"])])
    assert process.wait(30) == 0
    return chunklog.log_tail(chunklog.log_path(production["part"]))


@requires_native(posix=True, why="nice/ionice and a real child process")
@pytest.mark.parametrize("operator_set_the_rest", [False, True], ids=["defaults-added", "env-left-as-is"])
@pytest.mark.parametrize("value", ["on", "rs"])
def test_the_child_of_the_engines_runner_has_the_switch_in_its_environment(production, monkeypatch, value, operator_set_the_rest):    # noqa: F811
    """Guard (passes before the PR too): the process the server really starts, in both ways `run_process` builds its environment
    (`sender_env` adds the reader and pacing defaults, or returns None and the child gets the server's own)."""
    monkeypatch.setenv("CHUNKCAST_FEC", value)
    for name, setting in (("CHUNKCAST_READER", "inline"), ("CHUNKCAST_PACE", "legacy")):
        if operator_set_the_rest:
            monkeypatch.setenv(name, setting)
        else:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("CHUNKCAST_AHEAD", raising=False)
    assert _fec_the_child_sees(production) == f"fec={value}"


@requires_native(posix=True, why="nice/ionice and a real child process")
def test_the_child_has_no_switch_when_the_server_was_not_asked_for_repair(production, monkeypatch):    # noqa: F811
    """Guard (both states): off unless asked for -- nothing here sets the variable on the server's behalf."""
    monkeypatch.delenv("CHUNKCAST_FEC", raising=False)
    assert _fec_the_child_sees(production) == "fec=None"


@pytest.mark.parametrize("value", ["on", "rs"])
def test_the_session_tells_the_receivers_the_same_value(rig, monkeypatch, value):    # noqa: F811
    monkeypatch.setenv("CHUNKCAST_FEC", value)
    chunk = rig.make().session_fields(SID)["chunk"]
    assert chunk["fec"] == value and {"group", "port", "key"} <= set(chunk)


@pytest.mark.parametrize("value", [None, "off", "onn"])
def test_without_a_valid_request_the_session_has_no_fec_field(rig, monkeypatch, value):    # noqa: F811
    if value is None:
        monkeypatch.delenv("CHUNKCAST_FEC", raising=False)
    else:
        monkeypatch.setenv("CHUNKCAST_FEC", value)
    assert "fec" not in rig.make().session_fields(SID)["chunk"]


# --- the agent -----------------------------------------------------------------------------------------------------------

pytestmark_agent = requires_native(("bash", BASH))


def _gate(tmp_path, chunk: dict, before: str = "") -> str:
    """`rc=<rc> fec=<CHUNKCAST_FEC after the gate> why=<refusal>`; `before` runs first, in the same shell (a previous wave)."""
    (tmp_path / "resp.json").write_text(json.dumps({"session": {"id": "s1", "engine": "chunk", "chunk": chunk}}), encoding="utf-8")
    (tmp_path / "manifest.json").write_text(json.dumps({"id": "i1", "image_format": 2}), encoding="utf-8")
    script = (f"export RUN_DIR={posix(tmp_path)!r} LOG_FILE={posix(tmp_path / 'agent.log')!r}; {before} "
              f". {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/core/jsonq.sh; . {posix(AGENT)}/lib/restore/chunkgate.sh; "
              + JQ_FN + "chunkcast() { :; }; "
              + f"chunk_gate {posix(tmp_path / 'resp.json')!r} {posix(tmp_path / 'manifest.json')!r}; "
              'echo "rc=$? fec=[${CHUNKCAST_FEC-unset}] why=$CHUNK_REFUSAL"')
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", cwd=str(REPO), stdin=subprocess.DEVNULL)
    return next(ln for ln in (proc.stdout + proc.stderr).splitlines() if ln.startswith("rc="))


@pytestmark_agent
@pytest.mark.parametrize("value", ["on", "rs"])
def test_the_gate_exports_the_servers_value_for_chunkcast_recv(tmp_path, value):
    assert _gate(tmp_path, {**CHUNK, "fec": value}).startswith(f"rc=0 fec=[{value}] ")


@pytestmark_agent
def test_a_wave_without_the_field_runs_without_repair_even_after_one_that_had_it(tmp_path):
    assert _gate(tmp_path, CHUNK, before="export CHUNKCAST_FEC=rs;").startswith("rc=0 fec=[unset] ")


@pytestmark_agent
@pytest.mark.parametrize("bad", ["onn", "RS", "off", 1, True])
def test_a_value_the_agent_does_not_know_is_refused_by_name_and_nothing_is_written(tmp_path, bad):
    out = _gate(tmp_path, {**CHUNK, "fec": bad})
    assert out.startswith("rc=1 ") and "fec" in out and "is not usable -- nothing was written" in out, out
