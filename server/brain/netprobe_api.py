"""#4427: הנתיבים של בדיקת קיבולת הרשת בפורט הסוכן -- השידור והתוצאה, על `server/brain/netprobe.py`.

מכונה מזוהה לפי ה-MAC מול חכירת ה-DHCP (`identity_gate`, כמו `ask-answer`), **ורק מי שהשרת הציע לו כרטיס חי** מקבל שידור או
רושם תוצאה: מכונה אחרת, או כרטיס שפג, מקבלת 409. כך השידור אינו דרך לעמוס את הרשת בבקשה אקראית.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse

from server.brain import netprobe


def create_agent_router(ctx) -> APIRouter:
    from server.agent import registry                  # noqa: PLC0415
    from server.agent.api import _error, _read_body, identity_gate, lenient_mac   # noqa: PLC0415 -- api.py טוען את המודול הזה לפני כן
    router = APIRouter(prefix="/api/v1/agent")

    def _who(request: Request, raw: object, where: str):
        """`(mac, None)` למכונה רשומה ומזוהה, או `(None, תשובת סירוב)`."""
        mac = lenient_mac(raw)
        if mac is None:
            return None, _error(400, "missing or malformed mac", "bad_mac")
        refused = identity_gate(ctx, mac, request, where)
        if refused is not None:
            return None, refused
        if registry.lookup(ctx.conn, mac) is None:
            return None, _error(403, "this mac is not registered", "unknown_mac")
        return mac, None

    @router.get("/netprobe")
    async def netprobe_stream(request: Request, mac: str = "", token: str = ""):
        """אפסים מהזיכרון למשך `SECONDS`, למשכפל שיש לו כרטיס חי (ה-`net_probe` שב-hello שלו). בלי Content-Length: הסוכן מודד לפי מה
        שהגיע בזמן שעבר."""
        who, refused = await run_in_threadpool(_who, request, mac, "netprobe")
        if refused is not None:
            return refused
        if not netprobe.holds(who, token):
            return _error(409, "no live network probe was offered to this mac", "no_probe")
        if not await run_in_threadpool(netprobe.quiet, ctx.conn):      # a wave opened after the offer: the probe never loads its card
            return _error(409, "a round or a wave is open: no network probe now", "busy")
        if not netprobe.begin_stream(who, token):                      # one ticket = one stream: a second GET cannot open a second one
            return _error(409, "this network probe ticket already streamed", "already_streamed")

        async def still_quiet() -> bool:
            return await run_in_threadpool(netprobe.quiet, ctx.conn)

        return StreamingResponse(netprobe.stream(still_quiet=still_quiet), media_type="application/octet-stream",
                                 headers={"Cache-Control": "no-store"})

    @router.post("/netprobe")
    async def netprobe_result(request: Request) -> JSONResponse:
        """`{"mac", "token", "bytes", "elapsed_ms", "rc"}` -- מה שהמשכפל מדד. 200 עם הפסק (`MEASURED`/`UNMEASURED`); 409 בלי כרטיס חי."""
        body, refused = await _read_body(request)
        if refused is not None:
            return refused
        if not isinstance(body, dict):
            return _error(400, "body is not an object", "bad_json")
        return await run_in_threadpool(_result, request, body)

    def _result(request: Request, body: dict) -> JSONResponse:
        who, refused = _who(request, body.get("mac"), "netprobe")
        if refused is not None:
            return refused
        elapsed_ms = body.get("elapsed_ms")
        elapsed_s = elapsed_ms / 1000 if isinstance(elapsed_ms, (int, float)) and not isinstance(elapsed_ms, bool) else None
        got = netprobe.record(ctx.conn, who, body.get("token"), body.get("bytes"), elapsed_s, body.get("rc"))
        if got is None:
            return _error(409, "no live network probe was offered to this mac", "no_probe")
        return JSONResponse({"ok": True, **got})

    return router
