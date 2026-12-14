"""#5303 -- negative control for `agent/lib/postdeploy/unattend.sh`: the mutants that survived
`test_sysprep_name_1976.py`, each killed here. Each failure is a NAMED one (principle 5): the message says which
step could not be done, not only that the name is not in the file.

* `_unattend_insert` failing is lost (`return 1` -> `return 0`): the later read-back reports another sentence
  -> `test_a_file_with_no_place_for_the_name_says_so`
* the image-state read judged by `&&` instead of `||`: a nonzero rc with text, or rc 0 with no text, passes
  -> `test_an_image_state_read_that_failed_or_came_back_empty_is_a_named_failure`
* an unreadable processor architecture is not a failure, for a new file and for an edited one
  -> `test_an_unreadable_architecture_is_a_named_failure`
* a Panther folder that cannot be made is not a failure  -> `test_a_panther_folder_that_cannot_be_made_is_a_named_failure`
* the in-place edit of an existing ComputerName failing is not a failure  -> `test_an_edit_that_failed_is_a_named_failure`
"""

from __future__ import annotations

import pytest
import test_sysprep_name_1976 as base
from test_sysprep_name_1976 import GENERALIZED, answer, name, windows


def test_a_file_with_no_place_for_the_name_says_so(tmp_path):
    script, _ = windows(tmp_path, GENERALIZED, {"Windows/Panther/unattend.xml": "<notxml/>\n"})
    result = name(script)
    assert result["ok"] is False and result["code"] == "unattend_failed", result
    assert "לא מצאנו היכן להוסיף ComputerName" in result["error"], result


@pytest.mark.parametrize("variant", [
    ('[ -n "$IMAGE_STATE" ] || exit 2; echo "$IMAGE_STATE";;', 'echo "$IMAGE_STATE"; exit 3;;'),   # rc 3, with text
    ('[ -n "$IMAGE_STATE" ] || exit 2; echo "$IMAGE_STATE";;', ";;"),                              # rc 0, no text
], ids=["rc-with-text", "text-less-rc0"])
def test_an_image_state_read_that_failed_or_came_back_empty_is_a_named_failure(tmp_path, monkeypatch, variant):
    assert variant[0] in base.HIVEWRITE
    monkeypatch.setattr(base, "HIVEWRITE", base.HIVEWRITE.replace(*variant))
    script, _ = windows(tmp_path, GENERALIZED, {"Windows/Panther/unattend.xml": answer()})
    result = name(script)
    assert result["ok"] is False and "ImageState" in result["error"], result


@pytest.mark.parametrize("files", [{}, {"Windows/Panther/unattend.xml": answer("<RegisteredOwner>College</RegisteredOwner>")}],
                         ids=["new-file", "edited-file"])
def test_an_unreadable_architecture_is_a_named_failure(tmp_path, monkeypatch, files):
    monkeypatch.setattr(base, "HIVEWRITE", base.HIVEWRITE.replace("*PROCESSOR_ARCHITECTURE*) echo AMD64;;",
                                                                  "*PROCESSOR_ARCHITECTURE*) :;;"))
    script, _ = windows(tmp_path, GENERALIZED, files)
    result = name(script)
    assert result["ok"] is False and "ארכיטקטורת המעבד" in result["error"], result


def test_a_panther_folder_that_cannot_be_made_is_a_named_failure(tmp_path):
    script, _ = windows(tmp_path, GENERALIZED, {"Windows/Panther": "a file where the folder should be"})
    result = name(script)
    assert result["ok"] is False and "Panther/unattend.xml" in result["error"], result


def test_an_edit_that_failed_is_a_named_failure(tmp_path, monkeypatch):
    real_box = base.box
    fail_i = 'case "$1" in -i) exit 1;; esac; exec /usr/bin/sed "$@"'
    monkeypatch.setattr(base, "box", lambda tmp, fakes: real_box(tmp, {**fakes, "sed": fail_i}))
    script, _ = windows(tmp_path, GENERALIZED, {"Windows/Panther/unattend.xml": answer()})
    result = name(script)
    assert result["ok"] is False and "unattend.xml נכשלה" in result["error"], result
