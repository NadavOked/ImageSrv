"""Remote mode API (#3066): the deploy actions under `/api/console/remote/` -- images and rounds only.

No logic of its own: the room router and the image list are the ones the console calls (the room router is
built a second time with another prefix, a short list of routes and `origin="remote"`; the image list is
`library.list_images`). Everything else under the prefix does not exist (404), and the whole router sits
behind one gate: the switch is on, and the person is a deploy user or an admin. The deploy role boundary
is not widened here -- the routes kept are the ones the build-machine kiosk already gives a deploy user.
One more: `POST /me/password`, the person's own password ("שנה סיסמה" in the account menu, mockup 01/12) --
yourself only, never another user's (Nadav 10/10: others get a reset, in the full console).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from server.console import auth, login_guard, remote_mode, users
from server.console.library import list_images
from server.rounds import room_console, suggest
from server.rounds.room import create_room_router

#: (method, path inside the room router). Not here on purpose: `/missing/{mac}/poweroff` (typed-name power off)
#: and `/driver-models`. Closing a round and answering the interrupt keep their own rules (see room.py).
ROOM_ROUTES = frozenset({
    ("GET", ""), ("GET", "/suggest"), ("POST", ""), ("POST", "/start"), ("POST", "/wake"),
    ("POST", "/drawer/cancel"), ("POST", "/close"), ("POST", "/interrupt"),
})


def create_remote_router(ctx, wake=None, tls=None) -> APIRouter:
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

    @router.post("/me/password")
    async def change_own_password(request: Request, response: Response, user=Depends(gate)):
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(400, "גוף הבקשה אינו אובייקט")
        ip = request.client.host if request.client else "?"
        return await run_in_threadpool(_change_own_password, body, ip, response, user)   # #2750

    def _change_own_password(body: dict, ip: str, response: Response, user: tuple[str, str]) -> dict:
        """The console's `/me/password`, with two differences. The new cookie is a remote one, whatever the old
        one was: it never widens into the full console (no MFA here, Nadav 01/12). And there is no MFA
        enrollment step. The current password is a guess like a login: same counter and limits (#2414)."""
        try:
            login_guard.check(ctx.conn, user[0], ip)
        except login_guard.LoginBlocked as exc:
            headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after is not None else {}
            raise HTTPException(exc.status, exc.message, headers=headers)
        try:
            users.change_own_password(ctx.conn, user[0], str(body.get("current_password") or ""),
                                      str(body.get("new_password") or ""))
        except users.WrongCurrentPassword as exc:
            login_guard.record_failure(ctx.conn, user[0], ip)
            raise HTTPException(400, str(exc))
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        login_guard.clear(ctx.conn, user[0], ip)
        # the change ended every session of this user (#1120); this phone goes on with a new remote one
        auth.attach_cookie(response, ctx.conn, user[0], user[1], tls, purpose=auth.PURPOSE_REMOTE)
        return {"ok": True}

    @router.get("/images")
    def images():
        return list_images(ctx)

    router.include_router(create_room_router(ctx, wake=wake, origin="remote", prefix="/room", only=ROOM_ROUTES,
                                           suggest=suggest, console=room_console))
    return router
