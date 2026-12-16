"""#5598: `tools/usb/stick-install-test.py` hands its parsed arguments to `tools/iso/install-test.py`'s `drive()`.

`drive()` (and `first_boot` / `watch_first_boot` / `installed_cmd` / `fail` under it) read `args.role`, `args.first_boot` and
`args.first_boot_timeout`; the stick's wrapper builds its own parser and defined none of the three, so a run that had got
as far as the installed engine (the stick booted, F4, the dialog, "opening") died with
`AttributeError: 'Namespace' object has no attribute 'role'`, and then with `first_boot`.

What is checked: the Namespace the wrapper's real `main()` produces from a real command line, against every `args.<name>` the
real `drive()` reads (found by walking its source, and the functions it passes `args` to). A name added to `install-test.py`
and not to the wrapper fails here, not twenty minutes into a QEMU run. `main()` is stopped before QEMU by an empty PATH
(exit 2, "not run"), which is how `test_stick_install_test_cov.py` stops it too.
"""

from __future__ import annotations

import argparse
import ast
import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
STICK = REPO / "tools" / "usb" / "stick-install-test.py"
ISO = REPO / "tools" / "iso" / "install-test.py"


def _args_read_by_drive() -> set[str]:
    """Every `args.<name>` read in `drive()` and in the module functions it passes `args` on to, to any depth."""
    funcs = {n.name: n for n in ast.parse(ISO.read_text(encoding="utf-8")).body if isinstance(n, ast.FunctionDef)}
    todo, seen, names = ["drive"], set(), set()
    while todo:
        fn = todo.pop()
        if fn in seen or fn not in funcs:
            continue
        seen.add(fn)
        for node in ast.walk(funcs[fn]):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "args":
                names.add(node.attr)
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and any(isinstance(a, ast.Name) and a.id == "args" for a in node.args)):
                todo.append(node.func.id)
    return names


def _namespace_of_main(monkeypatch, tmp_path, *extra: str) -> argparse.Namespace:
    """Run the wrapper's real main() on a command line and return the Namespace its parser built."""
    spec = importlib.util.spec_from_file_location("stick_install_test_5598", STICK)
    stick = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stick)
    seen: list[argparse.Namespace] = []
    real = argparse.ArgumentParser.parse_args

    def spy(self, *a, **k):
        ns = real(self, *a, **k)
        seen.append(ns)
        return ns

    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", spy)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))   # no qemu, no qemu-img, no mtype: "not run" before anything starts
    monkeypatch.setattr(sys, "argv", ["stick-install-test.py", "--stick", "x", "--out", str(tmp_path / "o"), *extra])
    assert stick.main() == 2
    assert len(seen) == 1
    return seen[0]


def test_the_wrappers_namespace_has_every_argument_drive_reads(monkeypatch, tmp_path):
    ns = _namespace_of_main(monkeypatch, tmp_path)
    reads = _args_read_by_drive()
    # the walk found the three that crashed -- a walk that finds nothing would pass for the wrong reason
    assert {"role", "first_boot", "first_boot_timeout"} <= reads, reads
    missing = sorted(n for n in reads if not hasattr(ns, n))
    assert not missing, f"drive() reads args.{', args.'.join(missing)}; the stick wrapper's parser does not define it"


def test_the_new_flags_default_to_install_test_pys_and_take_what_they_are_given(monkeypatch, tmp_path):
    ns = _namespace_of_main(monkeypatch, tmp_path)
    # no silent first boot and no silent role: the defaults are install-test.py's own
    assert (ns.role, ns.first_boot, ns.first_boot_timeout) == ("standalone", False, 3600)
    ns = _namespace_of_main(monkeypatch, tmp_path, "--role", "secondary", "--first-boot", "--first-boot-timeout", "2400")
    assert (ns.role, ns.first_boot, ns.first_boot_timeout) == ("secondary", True, 2400)

