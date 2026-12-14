"""#5240: a stage name is exactly one of the known names -- not the name plus a trailing newline, and not a unicode digit."""
from __future__ import annotations

import pytest

from server.agent import restore_stages


def _clean(name: str):
    return restore_stages.clean([[name, 0], ["end", 1.5]])


@pytest.mark.parametrize("name", ["gpt", "expand", "p1", "p12", "p128", "readback", "grow"])
def test_every_known_stage_name_is_accepted(name):
    assert _clean(name) == [{"stage": name, "seconds": 1.5}]


@pytest.mark.parametrize("name", ["gpt\n", "grow\n", "p1\n", "readback\n", "expand\n"])
def test_a_known_name_with_a_trailing_newline_is_refused(name):
    assert _clean(name) is None


def test_the_end_mark_with_a_trailing_newline_is_not_the_end():
    assert restore_stages.clean([["gpt", 0], ["end\n", 1]]) is None


@pytest.mark.parametrize("name", ["p٣", "p١٢", "p１"])
def test_a_unicode_digit_is_not_a_partition_number(name):
    assert _clean(name) is None


@pytest.mark.parametrize("name", ["", "p", "p1234", "gptx", "xgpt", "GPT", " gpt", "gpt "])
def test_anything_else_is_refused(name):
    assert _clean(name) is None


def test_clean_targets_drops_the_stages_of_a_target_with_a_newline_name_and_keeps_the_rest():
    targets = [{"dev": "sda", "stages": [["grow\n", 0], ["end", 2]]},
               {"dev": "sdb", "stages": [["grow", 0], ["end", 2]]}]
    restore_stages.clean_targets(targets)
    assert "stages" not in targets[0]
    assert targets[1]["stages"] == [{"stage": "grow", "seconds": 2.0}]
