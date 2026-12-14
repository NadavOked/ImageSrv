"""#5158 -- negative control for `server/paths.py`: the five locations point at the real tree, not at a name.

Every other test that imports one of these takes it on trust; a constant that drifted (a folder renamed, a
`.parent` lost) would make a caller read a path that does not exist, and most callers meet a missing path as "no
data" and carry on. Here each one is compared to a thing only the real location holds.

Mutants (one at a time, `ship.py --mutate-base`), each failing the test named:

* `SERVER_DIR = ....parent` without `.parent`, or `REPO_ROOT = SERVER_DIR.parent` without `.parent`
  -> `test_the_repo_root_is_the_folder_that_holds_server_and_agent`, `test_the_server_dir_is_the_one_that_holds_this_module`
* `"static"` renamed  -> `test_the_static_dir_holds_the_console_pages`
* `"agent" / "lib"` renamed  -> `test_the_agent_lib_is_the_folder_of_the_agents_shell_libraries`
* `"data"` renamed  -> `test_the_agent_lib_data_holds_the_tables_the_server_and_the_agent_both_read`
"""

from __future__ import annotations

from pathlib import Path

from server import paths


def test_the_server_dir_is_the_one_that_holds_this_module():
    assert paths.SERVER_DIR == Path(paths.__file__).resolve().parent
    assert (paths.SERVER_DIR / "paths.py").is_file() and (paths.SERVER_DIR / "app.py").is_file()


def test_the_repo_root_is_the_folder_that_holds_server_and_agent():
    assert paths.REPO_ROOT == paths.SERVER_DIR.parent
    assert (paths.REPO_ROOT / "server").samefile(paths.SERVER_DIR)
    assert (paths.REPO_ROOT / "agent").is_dir() and (paths.REPO_ROOT / "CHANGELOG.md").is_file()


def test_the_static_dir_holds_the_console_pages():
    assert paths.STATIC_DIR == paths.SERVER_DIR / "static"
    assert (paths.STATIC_DIR / "index.html").is_file()


def test_the_agent_lib_is_the_folder_of_the_agents_shell_libraries():
    assert paths.AGENT_LIB == paths.REPO_ROOT / "agent" / "lib"
    assert (paths.AGENT_LIB / "core" / "waits.sh").is_file()


def test_the_agent_lib_data_holds_the_tables_the_server_and_the_agent_both_read():
    assert paths.AGENT_LIB_DATA == paths.AGENT_LIB / "data"
    assert (paths.AGENT_LIB_DATA / "disk-rule.tsv").is_file()
