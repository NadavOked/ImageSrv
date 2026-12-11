"""#3003/#2594 (slice 3): the agent side's routes, moved out of `server/app.py` as they were -- no change of behaviour.

`_add_agent_routes(app, rt, ...)` mounts what the agent (initramfs) and the firmware see: `/api/v1`, the capture routes, the
build machine's kiosk channel and, in the combined app, the `/boot` listener. It is still importable from `server.app`, which
calls it from `create_agent_app` and `create_app`.
"""

from __future__ import annotations

from fastapi import Depends, FastAPI
from fastapi import Request, Response

from server.agent.api import create_agent_router
from server.agent.hello import off_deploy_vlan
from server.agent.kiosk import create_kiosk_router, mark_build_gui
from server.app_boot import _boot_asgi, _record_verified
from server.app_http import _kiosk_room_wake, _server_version
from server.agent.api import identity_gate
from server.brain import writejudge as brain_writejudge
from server.brain import ask_api as brain_ask_api   # #3654 (K14): the brain's one channel to the user -- expiry runs on the room clock; its console and machine answers
from server.brain import netprobe_api   # #4427: the capacity probe's stream and result, on the agent port
from server.console.drivers import create_agent_drivers_router   # #720
from server.disks.write_backup import create_write_backup_router   # #3268
from server.learn import boot_marks   # #2830
from server.library.capture import create_agent_capture_router
from server.rounds import direct
from server.rounds.cloner_round import create_cloner_round_router
from server.runtime import ServerRuntime
from server.system.health import default_hooks as health_default_hooks


def _add_agent_routes(app: FastAPI, rt: ServerRuntime, *, gui_channel: bool = True,
                      boot: bool = True) -> None:
    """הצד שהסוכן (initramfs) והקושחה רואים: /api/v1 (hello/login/pulls/
    progress/disk-event/images), capture הסוכן, מסך התחנה, ומאזין ה-/boot.

    #824: `create_station_router` (`/api/v1/agent/{state,groups,sessions}`)
    הוא גם ה-API שהסוכן על המכונה צורך — guistate.sh/guibridge.sh/
    guiparent.sh/classround.sh קוראים אותו דרך `$SERVER`, שהוא פורט הסוכן.
    הנתיבים האלה מחזירים את מה ש-hello מחזיר ממילא למכונה (ראה ה-docstring
    של `station_state`), ואין ביניהם נתיב ניהול — הפעולה היחידה, פתיחת סבב,
    דורשת שם וסיסמה. ולכן הם חיים כאן ולא על הקונסולה (#703: הגבול הוא
    ה-socket). #1247: מסך התחנה בדפדפן והמאזין של הקיוסק הוסרו; הגואי הנייטיב
    הוא הצרכן היחיד."""
    app.include_router(create_agent_router(
        rt.ctx, rt.server_base, rt.data_dir,
        clock_status={**health_default_hooks(), **(rt.health_hooks or {})}["timesync_status"]))   # #1843
    @app.get("/api/v1/agent/boot-step")
    def agent_boot_step(request: Request, mac: str, s: str, up: str | None = None):
        from boot.http import record_step
        if not off_deploy_vlan(request.scope, rt.server_base):
            record_step(lambda m, step: _record_verified(rt, request.scope, m, step),
                        mac, s, request.client.host if request.client else None, raw_up=up,
                        marks_record=lambda m, marks: boot_marks.record(rt.conn, m, marks))
        return Response(status_code=204)

    app.include_router(create_agent_drivers_router(rt.ctx))   # #720
    app.include_router(create_write_backup_router(rt.ctx))   # #3268: the waiting-screen write check's copy
    app.include_router(brain_writejudge.create_agent_router(rt.ctx))   # #3655 (A5): "slow disk" is the brain's word; the agent asks and carries it out
    app.include_router(brain_ask_api.create_agent_router(rt.ctx))   # #3654: the person at a machine's screen answers the brain's question
    app.include_router(netprobe_api.create_agent_router(rt.ctx))   # #4427: the 10 s capacity probe of a cloner with no proof (shadow)
    app.include_router(create_cloner_round_router(rt.ctx))   # 16/10: a cloner opens a round on its own drawers
    app.include_router(create_agent_capture_router(rt.ctx))
    app.include_router(direct.create_direct_router(rt.ctx, identity_gate))   # #715, #2531
    # 17/09 (מדוד על השרת החי): הכניסה במסך מחשב הבנייה קיבלה 404 —
    # buildmenu.sh/roomflow.sh קוראים `$SERVER/api/console/{login,folders,
    # images,tasks/capture,room…}` על פורט הסוכן. אותה משפחה כמו #824:
    # allowlist מחשב הבנייה (בלי שום נתיב ניהול); `create_station_router` כלול בו.
    # #1576: מה שנכנס כאן הוא ערוץ הגואי של מחשב הבנייה -- השרת מסמן, לא הגוף.
    app.include_router(create_kiosk_router(rt.ctx, room_wake=_kiosk_room_wake(rt),
                                           version=_server_version(rt)),
                       dependencies=[Depends(mark_build_gui)] if gui_channel else [])
    # #3486: בייצור ה-/boot יושב במאזין משלו (`create_boot_app`), לא באפליקציית הסוכן.
    # `boot=True` רק במעטפת המשולבת של הבדיקות (`create_app`).
    if boot:
        app.mount("/boot", _boot_asgi(rt))
