"""#2579 -- the `task` of `interfaces-agent.md` ("### `task`") is held against the `task` the server really sends in `hello`.

The manifest has had its schema test since 98d0590ad (`test_manifest_schema_2579.py`); this is the task's.
A capture task is ordered through the console and read back from the answer to the build machine's `hello` -- the
one door the agent reads it from -- so a field renamed, dropped or added on one side only fails here, not in front
of an agent that reads `TASK_TOKEN` or `disk_serial` from a task that no longer carries it.

The contract names the fields in two places: the JSON example, and the bold-code bullets under it (`disk_serial`
and `token` are in bullets only). Both count. The check is two-sided:
* every field the contract names is in the answer, and every field in the answer is named by the contract;
* the example's values have the shape the server really gives (`tsk_`/`img_` ids, the type, the disk).

Scope: the capture task (the first block of the section). The `direct_send` block, with its `direct` object, is a
different producer (`rounds/direct.task_block`) and is not held here.
"""

from __future__ import annotations

import json
import re

import pytest
from interfaces_doc import ARCHITECTURE

pytest.importorskip("fastapi")

from conftest import hello_body  # noqa: E402
from test_capture import make_task, setup_build_machine  # noqa: E402,F401 -- `server` is a fixture (conftest)

_HEADING = re.compile(r"^### `task` ", re.M)
_NEXT = re.compile(r"^#{1,4} ", re.M)
_JSON_BLOCK = re.compile(r"```json\n(.*?)\n```", re.S)
_BULLET_FIELD = re.compile(r"^- \u200f?\*\*`([a-z_]+)`", re.M)


def _section() -> str:
    text = (ARCHITECTURE / "interfaces-agent.md").read_text(encoding="utf-8")
    start = _HEADING.search(text)
    assert start, "the `task` section is not in interfaces-agent.md"
    body = text[start.end():]
    end = _NEXT.search(body)          # the next heading, "#### direct_send": the capture task is what comes before it
    return body[: end.start() if end else len(body)]


def _example() -> dict:
    block = _JSON_BLOCK.search(_section())
    assert block, "the `task` section has no json example"
    return json.loads("{" + block.group(1) + "}")["task"]      # the document shows the member, not the object around it


def _documented_fields() -> set[str]:
    named = set(_BULLET_FIELD.findall(_section()))
    assert {"disk_serial", "token"} <= named, f"the bullets of the contract were not read: {sorted(named)}"
    return set(_example()) | named


def _task_in_hello(server) -> dict:
    mac = setup_build_machine(server)
    created = make_task(server, mac, description="d", folder="f").json()
    task = server["anon"].post("/api/v1/agent/hello", json=hello_body(mac)).json()["task"]
    assert task is not None and task["id"] == created["id"], "the build machine did not get its task in hello"
    return task


def test_the_fields_of_the_task_in_hello_are_the_fields_the_contract_names(server):
    sent = set(_task_in_hello(server))
    documented = _documented_fields()
    assert sent - documented == set(), f"the server sends fields the contract does not name: {sorted(sent - documented)}"
    assert documented - sent == set(), f"the contract names fields the server does not send: {sorted(documented - sent)}"


def test_the_example_of_the_contract_has_the_shape_of_a_real_task(server):
    task, example = _task_in_hello(server), _example()
    assert example["type"] == task["type"] == "capture"
    assert example["disk"] == task["disk"] == "sda"
    assert example["id"].startswith("tsk_") and task["id"].startswith("tsk_")
    assert example["image_id"].startswith("img_") and task["image_id"].startswith("img_")
    for field in ("name", "description", "folder"):
        assert isinstance(example[field], str) and isinstance(task[field], str), field
    assert re.fullmatch(r"[0-9a-f]{48}", task["token"]), "the contract says: 48 hex characters"
