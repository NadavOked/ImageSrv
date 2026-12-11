"""#2579 -- the image manifest of `interfaces-image.md` section 1 is held against the code that reads it.

The contract was split by domain (see `test_interfaces_split_2579.py`); what was left of #2579 is a schema test, so a
contract the code no longer accepts -- or a field the code requires that the contract never mentions -- fails here
and not in front of an operator. This is the manifest; the task's is `test_task_schema_2579.py`.

The example in the document is the contract's own, so the check is two-sided:
* the example is accepted by `ImageLibrary._validate`, the one function every manifest passes (capture, import, scan);
* every field the code requires (`REQUIRED_FIELDS`, `REQUIRED_PARTITION_FIELDS`) is in the example, and taking it out is
  refused BY NAME -- a field renamed on one side only is a refusal of every image.
"""

from __future__ import annotations

import copy
import json
import re

import pytest
from interfaces_doc import ARCHITECTURE

from server.library.images import REQUIRED_FIELDS, REQUIRED_PARTITION_FIELDS, ImageLibrary

_SECTION = re.compile(r"^## 1\. ", re.M)
_NEXT = re.compile(r"^## ", re.M)
_JSON_BLOCK = re.compile(r"```json\n(.*?)\n```", re.S)


def _example() -> dict:
    text = (ARCHITECTURE / "interfaces-image.md").read_text(encoding="utf-8")
    start = _SECTION.search(text)
    assert start, "section 1 (the manifest) is not in interfaces-image.md"
    body = text[start.end():]
    end = _NEXT.search(body)
    block = _JSON_BLOCK.search(body[: end.start() if end else len(body)])
    assert block, "section 1 has no json example"
    manifest = json.loads(block.group(1))
    for part in manifest["partitions"]:
        if part["sha256"] == "...":     # the document's placeholder; the code wants 64 hex digits, and that is not what is under test
            part["sha256"] = "0" * 64
    return manifest


def test_the_example_in_the_contract_is_a_manifest_the_code_accepts():
    assert ImageLibrary._validate(_example()) is None


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_every_field_the_code_requires_is_in_the_example_and_its_absence_is_refused_by_name(field):
    manifest = _example()
    assert field in manifest, f"the contract's example does not show the required field {field!r}"
    del manifest[field]
    assert ImageLibrary._validate(manifest) == f"missing field: {field}"


@pytest.mark.parametrize("field", REQUIRED_PARTITION_FIELDS)
def test_every_partition_field_the_code_requires_is_in_every_example_partition_and_refused_by_name(field):
    manifest = _example()
    assert all(field in part for part in manifest["partitions"]), field
    broken = copy.deepcopy(manifest)
    del broken["partitions"][0][field]
    assert ImageLibrary._validate(broken) == f"partition missing field: {field}"
