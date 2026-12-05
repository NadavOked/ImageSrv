"""#4681: CHUNKCAST_FEC is the one switch for packet repair, and it is OFF unless asked for.

Real send/recv processes over the loopback relay. Four things are pinned:
unset and "off" put the same bytes on the wire as the release before the switch (legacy layout, no parity);
"on" is byte-for-byte what `--fec` is; a receiver repairs a lost packet only when ITS switch is on; and a value
that is neither is refused before anything starts (a typo must not run as "off")."""
import json
import struct
import subprocess

import pytest

import chunkcast_rig as C
from native import requires_native
from test_chunk_b3_3332 import b3_list

pytestmark = requires_native("gcc", "zstd", posix=True, why="Linux chunkcast loopback")

PARITY = 4


@pytest.fixture(scope="module")
def cc(tmp_path_factory):
    return C.build_binaries(tmp_path_factory.mktemp("fecsw-bin"))


@pytest.fixture(scope="module")
def img(cc, tmp_path_factory):
    return C.build(tmp_path_factory.mktemp("fecsw-img"), cc / "fanout", kind="raw", chunks=0.03125)


def _send_wire(cc, img, tmp_path, monkeypatch, env=None, extra=()):
    """Every datagram one sender puts out, in order (a relay that keeps them and forwards none)."""
    monkeypatch.delitem(C.ENV, "CHUNKCAST_FEC", raising=False)
    if env is not None:
        monkeypatch.setitem(C.ENV, "CHUNKCAST_FEC", env)
    wire = []

    def keep(receiver, kind, chunk, seq, packet):
        wire.append(packet)
        return []

    relay = C.Relay(1, keep)
    session = C.new_session()
    try:
        tx = C.send(cc, img, relay.addr, session, tag=tmp_path / "sender", extra=extra)
        assert tx.wait() == 0, tx.log()
    finally:
        relay.close()
    return wire, session


def _legacy(img, session):
    def header(kind):
        return struct.pack(">IBBHQ", 0x49534331, kind, 1, 3, int(session, 16))

    control = struct.pack(">IQQ", 1, img.n, int(img.index_xxh, 16))
    frame = img.frame(0)
    data = [header(2) + struct.pack(">QII", 0, len(frame), i // 1440) + frame[i:i + 1440]
            for i in range(0, len(frame), 1440)]
    return [header(1) + control] * 2 + data + [header(3) + control] * 6


@pytest.mark.parametrize("env", [None, "off"])
def test_off_is_the_legacy_wire(cc, img, tmp_path, monkeypatch, env):
    wire, session = _send_wire(cc, img, tmp_path, monkeypatch, env)
    assert wire == _legacy(img, session)
    assert not [p for p in wire if p[4] == PARITY]


def test_on_is_what_the_flag_is(cc, img, tmp_path, monkeypatch):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    flag, _ = _send_wire(cc, img, tmp_path / "a", monkeypatch, None, ("--fec",))
    env, session = _send_wire(cc, img, tmp_path / "b", monkeypatch, "on")
    groups = ((len(img.frame(0)) + 1439) // 1440 + 31) // 32
    parity = [p for p in env if p[4] == PARITY]
    assert len(parity) == groups >= 2
    # the session differs between two runs: compare what the datagrams say, not who said it
    strip = lambda wire: [p[:8] + p[16:] for p in wire]  # noqa: E731 (the 8 session bytes sit at 8..16)
    assert strip(env) == strip(flag)
    # and the originals are the very bytes of the legacy layout: parity is only added
    assert [p for p in env if p[4] != PARITY] == _legacy(img, session)


@pytest.mark.parametrize("sender,receiver,repaired", [
    ("on", "on", True),
    (None, None, False),
    ("on", None, False),     # the receiver's own switch decides: parity it did not ask for is not used
    (None, "on", False),     # nothing to repair with: the loss stands, and nothing breaks
])
def test_a_lost_packet_is_repaired_only_when_the_receiver_switch_is_on(cc, img, tmp_path, monkeypatch,
                                                                      sender, receiver, repaired):
    monkeypatch.delitem(C.ENV, "CHUNKCAST_FEC", raising=False)
    if sender is not None:
        monkeypatch.setitem(C.ENV, "CHUNKCAST_FEC", sender)
    listed, digest = b3_list(cc, img, tmp_path)
    relay = C.Relay(1, lambda r, kind, chunk, seq, packet: [] if (kind == C.DATA and seq == 5) else [packet])
    disk, state, session = img.blank(tmp_path / "disk"), tmp_path / "state", C.new_session()
    env = {k: v for k, v in C.ENV.items() if k != "CHUNKCAST_FEC"}    # the receiver's own switch, not the sender's
    if receiver:
        env["CHUNKCAST_FEC"] = receiver
    try:
        rx = C.recv(cc, img, [disk], relay.listen(0), session, state, tag=tmp_path / "rx", env=env,
                    extra=("--b3-file", str(listed), "--b3-file-hash", digest))
        tx = C.send(cc, img, relay.addr, session, tag=tmp_path / "tx")
        assert tx.wait() == 0, tx.log()
        assert rx.wait() == 0, rx.log()
    finally:
        relay.close()
    have = {0} if repaired else set()
    assert C.state_of(state)[str(disk)]["durable"] == have
    assert disk.read_bytes() == img.expected(have)
    line, = [s for s in rx.out.read_text().splitlines() if s.startswith("loss_shape ")]
    assert json.loads(line.split(" ", 1)[1])["lost"] == 1


@pytest.mark.parametrize("verb", ["send", "recv"])
def test_a_value_that_is_not_off_or_on_is_refused(cc, tmp_path, verb):
    env = {**C.ENV, "CHUNKCAST_FEC": "onn"}
    done = subprocess.run([str(cc / "chunkcast"), verb, "--session", C.new_session(), "--pass", "1"], env=env,
                          capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
    assert done.returncode == 2
    assert "CHUNKCAST_FEC=onn is not off or on" in done.stdout + done.stderr
    ok = subprocess.run([str(cc / "chunkcast"), verb, "--session", C.new_session(), "--pass", "1"],
                        env={**C.ENV, "CHUNKCAST_FEC": "on"}, capture_output=True, text=True, timeout=30,
                        stdin=subprocess.DEVNULL)
    assert "is not off or on" not in ok.stdout + ok.stderr    # control: "on" passes the switch (it stops on its other arguments)


def test_the_switch_does_not_skip_the_blake3_rule_of_the_flag(cc, img, tmp_path):
    """`--fec` without a verified BLAKE3 list is exit 2; the variable is the same thing, not a way round it."""
    disk, state = img.blank(tmp_path / "disk"), tmp_path / "state"
    cmd = [str(cc / "chunkcast"), "recv", "--listen", "127.0.0.1:19", "--session", C.new_session(), "--part", "3",
           "--pass", "1", *C.image_args(img), "--state", str(state), str(disk)]
    by_env = subprocess.run(cmd, env={**C.ENV, "CHUNKCAST_FEC": "on"}, capture_output=True, text=True,
                            timeout=30, stdin=subprocess.DEVNULL)
    by_flag = subprocess.run([*cmd[:2], "--fec", *cmd[2:]], env={k: v for k, v in C.ENV.items() if k != "CHUNKCAST_FEC"},
                             capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
    assert by_env.returncode == by_flag.returncode == 2
    assert by_env.stdout + by_env.stderr == by_flag.stdout + by_flag.stderr
    assert "BLAKE3" in by_env.stdout + by_env.stderr
