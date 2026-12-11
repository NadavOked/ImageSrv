"""כיסוי tools/iso/netinst-lift.py (#3217) בתוך התהליך.

`test_iso_netinst_security_lift_3217.py` מריץ אותו כתהליך-בן ובודק שהחבילה המעבר מקבלת הרמה ושום דבר אחר. כיסוי
אינו רואה תהליך-בן, ולכן כאן אותן הכרעות בקריאה ישירה על אותם טקסטים של `apt-cache policy`, ועוד כל דרך ל"לא נבדק".
"""

from __future__ import annotations

import gzip
import importlib.util
import io
import sys
from pathlib import Path

import pytest

from test_iso_netinst_security_lift_3217 import NETINST, POLICY, POLICY_APT_TRANSPORT, POLICY_HELLO, POLICY_SSL_UPDATES

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "iso" / "netinst-lift.py"
_spec = importlib.util.spec_from_file_location("netinst_lift_cov_under_test", SCRIPT)
nl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nl)


def _index_file(tmp_path, text=NETINST, name="Packages.gz"):
    path = tmp_path / name
    path.write_bytes(gzip.compress(text.encode()) if name.endswith(".gz") else text.encode())
    return str(path)


def test_parse_policy_reads_the_candidate_the_versions_and_the_suite_of_each():
    got = nl.parse_policy(POLICY_SSL_UPDATES + POLICY_APT_TRANSPORT)
    candidate, versions = got["libssl3t64"]
    assert candidate == "3.5.2-1" and versions["3.5.2-1"] == {"trixie-updates"}
    assert versions["3.5.1-1"] == {"trixie"}                             # the "*** installed" line starts a version too
    assert got["apt-transport-https"][0] == "3.0.4"
    assert got["apt-transport-https"][1]["3.0.4"] == {"trixie-security"}


def test_parse_policy_a_package_apt_does_not_know_has_no_candidate_and_stray_lines_are_ignored():
    got = nl.parse_policy("stray line before any package\nghost:\n  Installed: (none)\n  Candidate: (none)\n")
    assert got == {"ghost": (None, {})}
    assert nl.parse_policy("") == {}


def test_lift_names_a_candidate_newer_than_the_netinsts_version_from_any_suite():
    index = {"apt-transport-https": {"Version": "3.0.3"}, "hello": {"Version": "2.10-3"}, "libssl3t64": {"Version": "3.5.1-1"}}
    assert nl.lift(index, POLICY) == (["apt-transport-https=3.0.4", "libssl3t64=3.5.2-1"], [])


def test_lift_reports_what_apt_does_not_know_and_does_not_lift_it():
    index = {"hello": {"Version": "2.10-3"}, "ghost": {"Version": "1"}}
    lifts, unknown = nl.lift(index, POLICY_HELLO + "ghost:\n  Candidate: (none)\n  Version table:\n")
    assert lifts == [] and unknown == ["ghost"]


def test_lift_with_no_policy_at_all_or_none_of_the_packages_known_is_not_checked():
    with pytest.raises(nl.NotChecked, match="answered no package"):
        nl.lift({"hello": {"Version": "1"}}, "")
    with pytest.raises(nl.NotChecked, match="apt knows none of the 1 packages"):
        nl.lift({"zzz": {"Version": "1"}}, POLICY_HELLO)


def test_lift_a_candidate_missing_from_its_own_version_table_is_not_checked():
    broken = "hello:\n  Candidate: 9.9\n  Version table:\n     2.10-3 500\n        500 http://s/ trixie/main amd64 Packages\n"
    with pytest.raises(nl.NotChecked, match="candidate 9.9 is not in its own version table"):
        nl.lift({"hello": {"Version": "2.10-3"}}, broken)


def test_main_names_prints_every_package_of_the_index_sorted(tmp_path, capsys):
    assert nl.main(["netinst-lift.py", "names", _index_file(tmp_path)]) == 0
    assert capsys.readouterr().out.split() == ["apt-transport-https", "hello", "libssl3t64"]


def test_main_lift_prints_name_equals_version_for_the_lifted_ones(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(POLICY))
    assert nl.main(["netinst-lift.py", "lift", _index_file(tmp_path)]) == 0
    assert capsys.readouterr().out.split() == ["apt-transport-https=3.0.4", "libssl3t64=3.5.2-1"]


def test_main_lift_says_on_stderr_which_packages_apt_dropped_and_cuts_a_long_list(tmp_path, monkeypatch, capsys):
    many = "".join(f"Package: gone{i:02d}\nVersion: 1\n\n" for i in range(25)) + "Package: hello\nVersion: 2.10-3\n\n"
    monkeypatch.setattr(sys, "stdin", io.StringIO(POLICY_HELLO))
    assert nl.main(["netinst-lift.py", "lift", _index_file(tmp_path, many)]) == 0
    err = capsys.readouterr().err
    assert "25 netinst packages have no candidate in apt" in err and err.rstrip().endswith("...")


@pytest.mark.parametrize("argv", [["x"], ["x", "names"], ["x", "bogus", "f"]])
def test_main_usage_is_exit_two(argv, capsys):
    assert nl.main(argv) == 2
    assert "usage: netinst-lift.py names|lift" in capsys.readouterr().err


def test_main_not_checked_is_exit_two_for_an_unreadable_index_an_empty_one_and_an_empty_policy(tmp_path, monkeypatch, capsys):
    assert nl.main(["x", "names", str(tmp_path / "missing")]) == 2
    assert "not checked" in capsys.readouterr().err
    assert nl.main(["x", "names", _index_file(tmp_path, "", name="empty")]) == 2
    assert "no packages in" in capsys.readouterr().err
    monkeypatch.setattr(sys, "stdin", io.StringIO("N: Unable to locate package hello\n"))
    assert nl.main(["x", "lift", _index_file(tmp_path)]) == 2
    assert "answered no package" in capsys.readouterr().err


def test_running_the_file_as_a_script_exits_with_the_mains_code(monkeypatch):
    import runpy
    monkeypatch.setattr(sys, "argv", ["netinst-lift.py"])
    with pytest.raises(SystemExit) as ex:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert ex.value.code == 2
