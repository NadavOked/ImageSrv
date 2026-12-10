"""Remote mode API (#3066): the deploy actions under `/api/console/remote/` -- images and rounds only.

No logic of its own: the room router and the image list are the ones the console calls (the room router is
built a second time with another prefix, a short list of routes and `origin="remote"`; the image list is
`library.list_images`). Everything else under the prefix does not exist (404), and the whole router sits
behind one gate: the switch is on, and the person is a deploy user or an admin. The deploy role boundary
is not widened here -- the routes kept are the ones the build-machine kiosk already gives a deploy user.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from server.console import auth, remote_mode
from server.console.library import list_images
from server.rounds import room_console, suggest
from server.rounds.room import create_room_router

#: (method, path inside the room router). Not here on purpose: `/missing/{mac}/poweroff` (typed-name power off)
#: and `/driver-models`. Closing a round and answering the interrupt keep their own rules (see room.py).
ROOM_ROUTES = frozenset({
    ("GET", ""), ("GET", "/suggest"), ("POST", ""), ("POST", "/start"), ("POST", "/wake"),
    ("POST", "/drawer/cancel"), ("POST", "/close"), ("POST", "/interrupt"),
})


def create_remote_router(ctx, wake=None) -> APIRouter:
    current_user, _admin_only = auth.dependencies(ctx.conn)

    def gate(user=Depends(current_user)) -> tuple[str, str]:
        """The switch is read on every request, and only deploy or admin pass. The deploy refusal text is
        for the deploy role alone (test_roles_v1: an admin never sees it); a switch that is off says so."""
        if user[1] not in ("deploy", "admin"):
            raise HTTPException(403, auth.DEPLOY_NO_CONSOLE_HE)
        if not remote_mode.enabled(ctx.conn):
            raise HTTPException(403, remote_mode.OFF_HE)
        return user

    router = APIRouter(prefix=remote_mode.PATH_PREFIX.rstrip("/"), dependencies=[Depends(gate)])

    @router.get("/me")
    def me(user=Depends(gate)):
        return {"username": user[0], "role": user[1]}

    @router.get("/images")
    def images():
        return list_images(ctx)

    router.include_router(create_room_router(ctx, wake=wake, origin="remote", prefix="/room", only=ROOM_ROUTES,
                                           suggest=suggest, console=room_console))
    return router
