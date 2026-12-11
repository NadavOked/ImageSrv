"""#4946 -- a queue run is marked (`IMAGESRV_LAB_QUEUE=1`), and on a marked run a required package that is missing fails by name.

Without the mark, a test that needs uvloop (#4931) vanishes without a trace the day uvloop is removed from the testrunner.
The part that exports the mark (`q/runone`, a testrunner file) is in test_lab_queue_runone_4946.py, which is private.
"""

from __future__ import annotations

import pytest

import conftest

MARKED = {conftest.LAB_QUEUE_ENV: "1"}


def _only_missing(*gone: str):
    return lambda name: None if name in gone else object()


def test_marked_run_with_a_missing_required_package_fails_by_name():
    with pytest.raises(pytest.fail.Exception) as err:
        conftest.require_lab_packages(MARKED, _only_missing("uvloop"))
    assert "uvloop" in str(err.value) and conftest.LAB_QUEUE_ENV in str(err.value)


def test_marked_run_with_every_required_package_passes():
    assert conftest.missing_lab_packages(MARKED, _only_missing()) == []
    conftest.require_lab_packages(MARKED, _only_missing())


@pytest.mark.parametrize("env", [{}, {conftest.LAB_QUEUE_ENV: ""}, {conftest.LAB_QUEUE_ENV: "0"}])
def test_unmarked_run_does_not_require_them(env):
    assert conftest.missing_lab_packages(env, _only_missing("uvloop")) == []


def test_uvloop_is_declared_required():
    assert "uvloop" in conftest.LAB_REQUIRED_PACKAGES
