"""#4725 -- multicast that does not reach a receiver AT ALL ends in HTTP, not in a failed round after 6 minutes.

VM lab 03/12 (s42: `tc` + netem loss 100% on 224.0.0.0/4 at the cloner's tap, HTTP untouched): `chunkcast recv`
heard nothing, so it never ended the pass (it waits 600 s for a first packet), the server gave up on the missing
`ended` after ~6 minutes ("אף מחשב לא דיווח על סיום המעבר ... אין לדעת מה נכתב") and the GPT was wiped. #4685 fixed the
case where SOME packets arrive; with none, no repair round was ever planned.

Three layers, each proved by running it:

1. the server tells a receiver that asks `listening` how long ago the pass finished going out (`sent_s`);
2. the agent (`chunk_nostream_tick`, chunkloss.sh) stops a receiver that has no `stream` line (chunkcast's own word for
   "the first packet came") CHUNK_NOSTREAM_S after that, and `ended` is told with nothing durable;
3. end to end: a real server and the real `chunkcast`, every packet of the group dropped -- the target is the source,
   fetched over HTTP, and the round does not fail.

Negative control: agent/chunkcast.c, agent/lib/restore/chunkloss.sh, agent/lib/restore/chunkrecv.sh and
server/rounds/chunksend.py back to the base -- see the PR.
"""

from __future__ import annotations

import subprocess

import pytest

import test_chunk_e2e_2533 as E
from native import requires_native
from test_agent import AGENT, BASH, posix
from server.brain import ceilings as brain_ceilings

REPO = AGENT.parent
ALL = [[0, 9]]


# --- 1. the server's word ---------------------------------------------------------------------------------------------


def test_the_answer_to_listening_says_how_long_ago_the_pass_went_out(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    import test_chunksend_2533 as S
    chunksend = S.chunksend
    monkeypatch.setattr(chunksend, "POLL_S", 0.01)
    monkeypatch.setattr(brain_ceilings, "ENDED_GRACE_S", 0)
    runner = S.Runner()
    events: list = []
    engine = chunksend.ChunkEngine(
        S.Lib(tmp_path), live_members=lambda sid: ["a", "b"], lost_wait=lambda: 1, write_floor=lambda: 50, runner=runner,
        max_wait=1, start_timeout=1, wave_bitrate=lambda session: "700m", ledger=S.C.MemLedger(),
        on_event=lambda event, detail, sid: events.append(event))
    try:
        for mac in ("a", "b"):
            engine.note_agent(mac, ["chunk"])
        assert engine.start({"id": S.SID, "image_id": "img_1"}) is None

        def listening(mac, rnd):
            return engine.report(S.SID, mac, {"part": 3, "pass": rnd, "state": "listening",
                                              "targets": [{"serial": mac.upper() + "1", "durable": [{"part": 3, "ranges": []}]}]})
        first = listening("a", 1)
        assert first == {"ok": True, "action": "receive", "pass": 1}, first       # nothing is on the air yet
        listening("b", 1)
        assert S.wait_for(lambda: len(runner.commands) == 1)
        assert S.wait_for(lambda: isinstance(listening("a", 1).get("sent_s"), int)), listening("a", 1)   # RED: the answer was `receive` and nothing else
        assert 0 <= listening("a", 1)["sent_s"] < 5
        assert "sent_s" not in listening("a", 2)                                  # the next pass has not gone out
    finally:
        engine.close()


# --- 2. the agent's verdict -------------------------------------------------------------------------------------------

TICK = r'''
export RUN_DIR="$1" LOG_FILE="$1/agent.log" SYSROOT="$1/sysroot"; mkdir -p "$RUN_DIR/chunk" "$SYSROOT/proc/net"
. agent/lib/core/common.sh; . agent/lib/core/jsonq.sh; . agent/lib/core/waits.sh; . agent/lib/restore/chunkloss.sh
MAC=aa:bb:cc:00:00:21; SERVER=http://srv; CHUNK_SESSION=ses_1; CHUNK_DIR="$RUN_DIR/chunk"; _cp_idx=3; _cp_pass=1
CHUNK_NOSTREAM_POLL=1; CHUNK_NOSTREAM_S=20
printf '%s\n' $OUT_LINES > "$CHUNK_DIR/recv.out"
http_post_json() { cp "$2" "$RUN_DIR/asked.json"; [ -z "$ASK_FAILS" ] || return 22; printf '%s' "$ANSWER"; }
printf 'Udp: InDatagrams NoPorts InErrors OutDatagrams RcvbufErrors
Udp: 1 0 2 1 7
' > "$SYSROOT/proc/net/snmp"
chunk_loss_tell "$CHUNK_DIR/recv.out"   # the call the receiver's loop makes once a second (chunkrecv.sh)
[ -e "$CHUNK_DIR/nostream" ] && echo STOPPED || echo GOING
'''


def _tick(tmp_path, answer: str, out: str = "listening", fails: bool = False) -> str:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "tick.sh").write_text(TICK, encoding="utf-8", newline="\n")
    env = {"ANSWER": answer, "OUT_LINES": out, "ASK_FAILS": "1" if fails else ""}
    cmd = " ".join(f"{k}={v!r}" for k, v in env.items()) + f" . {posix(tmp_path / 'tick.sh')!r} {posix(tmp_path)!r}"
    proc = subprocess.run([BASH, "-c", cmd], capture_output=True, text=True, encoding="utf-8", cwd=str(REPO),
                          stdin=subprocess.DEVNULL)
    last = proc.stdout.strip().splitlines()[-1:] or [""]       # `log` also says it on the console
    assert last[0] in ("STOPPED", "GOING"), proc.stdout + proc.stderr
    return last[0]


needs_bash = requires_native(("bash", BASH), "jq", why="the agent's shell and its JSON reader")


@needs_bash
def test_a_receiver_with_no_packet_is_stopped_once_the_server_says_the_pass_went_out(tmp_path):
    """RED: there was no verdict at all -- the receiver waited its 600 s."""
    answer = '{"ok":true,"action":"receive","pass":1,"sent_s":40}'
    assert _tick(tmp_path, answer) == "STOPPED"
    body = (tmp_path / "asked.json").read_text()
    assert '"state":"listening"' in body and '"part":3' in body and '"pass":1' in body and '"targets":[]' in body, body
    assert "multicast does not arrive" in (tmp_path / "agent.log").read_text()


@needs_bash
@pytest.mark.parametrize("name, answer, out, fails", [
    ("a packet came", '{"ok":true,"sent_s":40}', "listening stream", False),
    ("the pass went out a moment ago", '{"ok":true,"sent_s":5}', "listening", False),
    ("the server says nothing of it", '{"ok":true,"action":"receive","pass":1}', "listening", False),
    ("the server holds the pass for another machine", '{"ok":true,"sent_s":99,"held":true}', "listening", False),
    ("the server does not answer", '{"ok":true,"sent_s":99}', "listening", True),
    ("the receiver does not say it listens", '{"ok":true,"sent_s":99}', "rcvbuf", False),
])
def test_it_judges_nothing_without_both_facts(tmp_path, name, answer, out, fails):
    """Guards (they pass on the base too): "not asked", "not answered" and "a packet came" are not "it never came"."""
    assert _tick(tmp_path, answer, out, fails) == "GOING", name


@needs_bash
def test_a_new_pass_does_not_inherit_the_last_ones_verdict(tmp_path):
    (tmp_path / "chunk").mkdir(parents=True)
    (tmp_path / "chunk" / "nostream").write_text("")
    script = ('export RUN_DIR="$1" LOG_FILE="$1/agent.log" SYSROOT="$1/sysroot"; mkdir -p "$SYSROOT/proc/net"\n'
              '. agent/lib/core/common.sh; . agent/lib/core/jsonq.sh; . agent/lib/core/waits.sh; . agent/lib/restore/chunkloss.sh\n'
              'CHUNK_DIR="$RUN_DIR/chunk"; chunk_loss_mark; [ -e "$CHUNK_DIR/nostream" ] && echo KEPT || echo CLEARED\n')
    (tmp_path / "mark.sh").write_text(script, encoding="utf-8", newline="\n")
    proc = subprocess.run([BASH, "-c", f". {posix(tmp_path / 'mark.sh')!r} {posix(tmp_path)!r}"], capture_output=True,
                          text=True, encoding="utf-8", cwd=str(REPO), stdin=subprocess.DEVNULL)
    assert proc.stdout.strip() == "CLEARED", proc.stdout + proc.stderr


# --- 3. end to end ----------------------------------------------------------------------------------------------------

@pytest.fixture()
def blackhole(tmp_path, monkeypatch):
    """The real server, the real chunkcast, and a relay that drops EVERY packet of the group: s42's IGMP snooping without a querier."""
    monkeypatch.setenv("CHUNK_NOSTREAM_S", "3")
    s = E.Stack(tmp_path)
    s.relay.rule = lambda receiver, kind, chunk, seq, packet: []
    try:
        yield s
    finally:
        s.close()


@requires_native("gcc", "zstd", "jq", "curl", ("bash", BASH), posix=True,
                 why="a real server, the real chunkcast and the agent's real shell")
def test_multicast_that_never_arrives_is_completed_over_http(blackhole):
    """RED: the agent waited out the stream's start ceiling ("הזרם לא הגיע") and failed the partition -- the round was lost."""
    _image, wave, runs = E._round(blackhole, {E.CLONER_A: ["E2E-A1"]})
    repairs = E._after(blackhole, wave, runs)            # every target is the source, the ledger says so, the journal has no failure
    assert len(repairs) == 2 and all("multicast=0 " in r for r in repairs), repairs      # both partitions: all of it over HTTP
    log = (runs[E.CLONER_A][0] / "agent.log").read_text(errors="replace")
    assert log.count("multicast does not arrive") == 2, log[-3000:]
    assert "chunk fetch:" in log, log[-3000:]
