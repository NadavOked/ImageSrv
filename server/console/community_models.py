"""#2057 (Nadav 01/12): the console side of learning from the community. **admin only** (deploy gets 403).

`GET` = the setting, what is loaded, and how the last daily pull ended. `POST` = the administrator uploads the community file
(`community/hardware-models.json`) -- the way in for a server with no internet. The body is the file itself; a file that fails
the schema is refused whole with the reason in Hebrew (400) and the table stays as it was. The screen for this is waiting for a
mockup (`docs/architecture/interfaces.md`).
"""

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from server.agent.api import ServerContext
from server.console import auth
from server.system import community_models


def create_community_models_router(ctx: ServerContext) -> APIRouter:
    router = APIRouter(prefix="/api/console/community-models")
    _, admin_only = auth.dependencies(ctx.conn)

    @router.get("")
    def show(user=Depends(admin_only)):
        return community_models.status(ctx.conn)

    @router.post("")
    async def upload(request: Request, user=Depends(admin_only)):
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > community_models.MAX_BYTES:
            raise HTTPException(413, "הקובץ גדול מדי")
        raw = await request.body()
        try:
            n = await run_in_threadpool(community_models.load, ctx.conn, raw, "upload", user[0])
        except community_models.CommunityFileError as exc:
            raise HTTPException(400, str(exc))
        return {"ok": True, "models": n}

    return router
