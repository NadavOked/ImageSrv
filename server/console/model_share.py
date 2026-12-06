"""#2057: the API of voluntary model sharing. **admin only**; the sending is never done by the server (`server/system/model_share.py`)."""

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from server.console import auth
from server.system import model_share
from server.agent.api import ServerContext
from server.db import journal


def create_model_share_router(ctx: ServerContext) -> APIRouter:
    router = APIRouter(prefix="/api/console/model-sharing")
    _, admin_only = auth.dependencies(ctx.conn)

    @router.get("")
    def preview(user=Depends(admin_only)):
        """`report` is always the text that **would** be sent, so the person sees it before turning sharing on;
        `github` (the prefilled "new discussion" link) exists only when sharing is on. The text is public."""
        rep = model_share.report(ctx.conn)
        on = model_share.enabled(ctx.conn)
        return {"enabled": on, "report": rep, "public": True,
                "repo": model_share.REPO, "github": model_share.github_link(rep) if on else None}

    @router.get("/export")
    def export(user=Depends(admin_only)):
        """The same report as a small file, for a server with no internet. **Always available**, also while sharing is off (the
        approved mockup, 01/12: "download" is never disabled): `GET ""` already shows the same text, so nothing is revealed."""
        text = model_share.export_text(model_share.report(ctx.conn))
        journal(ctx.conn, "model_share_export", f"{len(text)} בייט", user[0])
        return Response(text, media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="imagesrv-hardware-report.json"'})

    return router
