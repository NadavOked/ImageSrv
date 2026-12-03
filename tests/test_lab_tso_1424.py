"""#1424 -- tools/lab/lab-tso.sh: is TSO off on the lab server's distribution NIC, and turn it off with a readback.

A fake `ssh` first on PATH keeps one state file (`tso`: on/off) and records every remote command. What is checked:
the default run only READS; `--apply` sends `ethtool -K <nic> tso off`; "off" is the readback and not the exit code of
-K (a NIC that ignores -K stays "on" and exits 1); and every way of not being able to read is exit 2, never "off".

Negative control: see the PR body.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "lab" / "lab-tso.sh"
BASH = shutil.which("bash") or shutil.which("bash.exe")

pytestmark = pytest.mark.skipif(BASH is None, reason="bash is required")

FAKE_SSH = r'''#!/bin/bash
echo "$*" >> "$FAKE_DIR/argv"
cat >/dev/null
[ -n "${FAKE_RC:-}" ] && exit "$FAKE_RC"
state=$(cat "$FAKE_DIR/tso" 2>/dev/null || echo on)
case "$*" in
  *"ethtool -K "*" tso off"*) [ -n "${FAKE_STICKY:-}" ] || echo off > "$FAKE_DIR/tso"; exit "${FAKE_K_RC:-0}" ;;
  *"ethtool -k "*)
    [ -n "${FAKE_BLANK:-}" ] && exit 0
    echo "Features for ens34:"
    echo "rx-checksumming: on"
    echo "tcp-segmentation-offload: $state${FAKE_SUFFIX:-}"
    echo "generic-segmentation-offload: on"
    exit 0 ;;
esac
exit 0
'''


@pytest.fixture()
def fake(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    ssh = bindir / "ssh"
    ssh.write_bytes(FAKE_SSH.encode())
    ssh.chmod(0o755)
    env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ["PATH"], FAKE_DIR=tmp_path.as_posix())
    return tmp_path, env


def run(env, *args, **extra):
    return subprocess.run([BASH, str(TOOL), *args], env=dict(env, **extra), capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=60)


def argv(tmp_path) -> str:
    f = tmp_path / "argv"
    return f.read_text(encoding="utf-8") if f.exists() else ""


def test_default_run_only_reads_and_says_on_with_exit_1(fake):
    tmp_path, env = fake
    r = run(env)
    assert r.returncode == 1, r.stdout + r.stderr
    assert r.stdout.strip() == "TSO ens34 on"
    assert "ethtool -K" not in argv(tmp_path), "a default run must not change anything"


def test_a_nic_that_is_already_off_exits_0_without_touching_it(fake):
    tmp_path, env = fake
    (tmp_path / "tso").write_text("off")
    r = run(env)
    assert (r.returncode, r.stdout.strip()) == (0, "TSO ens34 off"), r.stdout + r.stderr
    assert "ethtool -K" not in argv(tmp_path)


def test_apply_sends_tso_off_and_the_readback_says_off(fake):
    tmp_path, env = fake
    r = run(env, "--apply")
    assert (r.returncode, r.stdout.strip()) == (0, "TSO ens34 off"), r.stdout + r.stderr
    assert "ethtool -K ens34 tso off" in argv(tmp_path)


def test_apply_on_a_nic_that_ignores_the_change_exits_1(fake):
    """-K returned 0 but the readback still says on: the tool must not report success from the exit code."""
    tmp_path, env = fake
    r = run(env, "--apply", FAKE_STICKY="1")
    assert (r.returncode, r.stdout.strip()) == (1, "TSO ens34 on"), r.stdout + r.stderr


def test_a_failing_k_with_a_readback_of_off_is_still_off(fake):
    """The readback is the evidence: -K may exit non-zero on a NIC whose TSO is already off, and that is fine."""
    tmp_path, env = fake
    (tmp_path / "tso").write_text("off")
    r = run(env, "--apply", FAKE_STICKY="1", FAKE_K_RC="1")
    assert (r.returncode, r.stdout.strip()) == (0, "TSO ens34 off"), r.stdout + r.stderr
    assert "did not return 0" in r.stderr


def test_a_fixed_off_nic_reads_as_off(fake):
    tmp_path, env = fake
    (tmp_path / "tso").write_text("off")
    r = run(env, FAKE_SUFFIX=" [fixed]")
    assert r.returncode == 0 and r.stdout.strip() == "TSO ens34 off", r.stdout


@pytest.mark.parametrize("extra", [{"FAKE_RC": "255"}, {"FAKE_BLANK": "1"}])
def test_not_being_able_to_read_is_exit_2_never_off(fake, extra):
    tmp_path, env = fake
    (tmp_path / "tso").write_text("off")
    r = run(env, **extra)
    assert (r.returncode, r.stdout.strip()) == (2, "TSO ens34 unknown"), r.stdout + r.stderr
    r = run(env, "--apply", **extra)
    assert r.returncode == 2, r.stdout + r.stderr


def test_a_bad_nic_name_is_refused_before_ssh_is_touched(fake):
    tmp_path, env = fake
    r = run(env, "--nic", "ens34;reboot")
    assert r.returncode == 2 and "--nic" in r.stderr
    assert argv(tmp_path) == ""


def test_the_host_and_nic_are_passed_through(fake):
    tmp_path, env = fake
    r = run(env, "--host", "root@10.9.8.7", "--nic", "eth1")
    assert r.returncode == 1
    a = argv(tmp_path)
    assert "root@10.9.8.7" in a and "ethtool -k eth1" in a, a
