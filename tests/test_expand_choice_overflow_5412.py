"""#5412 -- `expand_partition: Infinity` is a 400, not a 500.

Python's `json` reads the bare word `Infinity` as `inf`, and `int(float("inf"))` raises `OverflowError`, which
`validate_expand_choice` did not catch: the console answered 500 instead of the 400 it gives any other choice it
does not know.  Both ways to open a round (the classroom `POST /sessions` and the room `POST /room`) turn a
`ValueError` into 400.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from conftest import MANIFEST_256, setup_classroom
from test_server_room import room_server  # noqa: F401

from server.library.imagefit import validate_expand_choice

JSON = {"content-type": "application/json"}


@pytest.mark.parametrize("raw", [float("inf"), float("-inf")])
def test_an_infinite_choice_is_refused_with_the_same_message_as_any_unknown_value(raw):
    with pytest.raises(ValueError) as exc:
        validate_expand_choice(MANIFEST_256, raw)
    assert str(exc.value) == f"בחירת הרחבה לא מוכרת: {raw!r}"


@pytest.mark.parametrize("word", ["Infinity", "-Infinity"])
def test_opening_a_classroom_round_with_an_infinite_choice_is_400(server, word):
    ids = setup_classroom(server)
    body = (f'{{"group_id": "{ids["group"]}", "image_id": "img_7f3a91", "prefix": "LAB1", "expected_clients": 2,'
            f' "expand_partition": {word}}}')
    opened = server["admin"].post("/api/console/sessions", content=body, headers=JSON)
    assert opened.status_code == 400
    assert "בחירת הרחבה לא מוכרת" in opened.json()["detail"]


@pytest.mark.parametrize("word", ["Infinity", "-Infinity"])
def test_opening_a_room_round_with_an_infinite_choice_is_400_and_wakes_nothing(room_server, word):  # noqa: F811
    body = f'{{"image_id": "img_7f3a91", "target_drives": 2, "expand_partition": {word}}}'
    response = room_server["deploy"].post("/api/console/room", content=body, headers=JSON)
    assert response.status_code == 400
    assert "בחירת הרחבה לא מוכרת" in response.json()["detail"]
    assert not room_server["woken"]
