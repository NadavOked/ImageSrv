"""#4347 -- `POST /api/console/room` with a body that is not a JSON object is a 400, not a 500.

`open_` read `await request.json()` bare: a broken body raised `JSONDecodeError` and the client
got `Internal Server Error` (LabRoot v0.102.2, 30/11). The sibling endpoints already guard it.
The refusal must not fall back to an empty body (principle 5): a body that was not understood
opens no round, so the guard tests also count the rows in `room_rounds`.

Negative control: see the PR body.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from test_server_room import (  # noqa: F401 -- room_server is a fixture
    CLONER1, room_body, room_server,
)


def rounds(ctx) -> int:
    return ctx.conn.execute("SELECT COUNT(*) FROM room_rounds").fetchone()[0]


def post_raw(client, body: bytes):
    return client.post("/api/console/room", content=body, headers={"content-type": "application/json"})


@pytest.mark.parametrize("raw", [
    pytest.param(b"{'image_id': 'img_7f3a91'}", id="single-quoted-body"),
    pytest.param(b"", id="empty-body"),
    pytest.param(b"not json", id="not-json"),
    pytest.param(b"\xff\xfe\x00", id="not-utf8"),
    pytest.param(b"[1, 2]", id="json-list"),
    pytest.param(b"\"text\"", id="json-string"),
    pytest.param(b"null", id="json-null"),
])
def test_a_body_that_is_not_a_json_object_is_400_and_opens_no_round(room_server, raw):
    before = rounds(room_server["ctx"])
    response = post_raw(room_server["deploy"], raw)
    assert response.status_code == 400, (response.status_code, response.text)
    assert response.json()["detail"], response.text
    assert rounds(room_server["ctx"]) == before


def test_a_valid_body_still_opens_the_round(room_server):
    """Guard (passes in both states): the 400 is not a refusal of every request."""
    body = room_body(room_server, 2, {CLONER1: ["S1", "S2"]})
    response = room_server["deploy"].post("/api/console/room", json=body)
    assert response.status_code == 200, response.text
    assert rounds(room_server["ctx"]) == 1
