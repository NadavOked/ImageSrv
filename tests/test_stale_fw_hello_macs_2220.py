"""#2220 (נדב 01/12): a server upgraded from a version without the build machine's block gets its firewall rewritten.

`deploy/nftables-rules.sh` declares `build_macs` and `hello_macs` since #2220. An upgrade keeps `/etc/nftables.conf`: a ruleset
that already has `known_macs`, the 77xx ports, the /boot listener and the TLS line, but not the two sets, passed
`deploy_net.stale_firewall` as "current". Then `build_fw.sync` (server start, machine-list change) and `hello_fw.touch` (every
hello) fail on a missing set -- a line in the journal -- and a build machine that booted into Windows is not blocked on the
broadcast ports. The check must call such a file stale, so the same rewrite that #3224 gave `known_macs` runs.

Negative control: see the PR body -- `server/net/deploy_net.py` reverted to the base.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from server.net import deploy_net

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "nftables"


def _without_set(text: str, name: str) -> str:
    """The generator's ruleset minus the `set <name> { ... }` block (what a file written before #2220 looks like)."""
    out, n = re.subn(rf"\n(?:[ \t]*#[^\n]*\n)*[ \t]*set {name} \{{.*?\n[ \t]*\}}\n", "\n", text, count=1, flags=re.S)
    assert n == 1 and f"set {name}" not in out
    return out


def _conf(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "nftables.conf"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


@pytest.mark.parametrize("name", ["primary.conf", "secondary.conf", "mcast-custom.conf"])
def test_what_the_generator_writes_today_declares_both_sets_and_is_not_stale(name):
    text = (FIXTURES / name).read_text(encoding="utf-8")
    assert deploy_net.BUILD_MACS_DECL in text and deploy_net.HELLO_MACS_DECL in text
    assert deploy_net.stale_firewall(FIXTURES / name) is None


@pytest.mark.parametrize("missing", ["build_macs", "hello_macs"])
def test_a_77xx_conf_without_a_build_set_is_stale_and_says_which(tmp_path, missing):
    old = _without_set((FIXTURES / "primary.conf").read_text(encoding="utf-8"), missing)
    # everything else a current file has: the older checks do not fire, only the new one can
    for mark in (deploy_net.KNOWN_MACS_DECL, deploy_net.PORTS_MARK, deploy_net.BOOT_MARK, deploy_net.TLS_MARK):
        assert mark in old
    reason = deploy_net.stale_firewall(_conf(tmp_path, old))
    assert reason and "build_macs" in reason and "hello_macs" in reason and "2220" in reason
