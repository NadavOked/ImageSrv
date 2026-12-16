"""API הקונסולה לניהול מרשם המשניים (#655, tracer #2 / #727).

ניהול **קבוצות** וניהול **רשומות משניים קיימות** — שינוי שם, שיוך
לקבוצה, השבתה/הפעלה ומחיקה. אין כאן הוספת משני: הוספה היא enrollment
(כתובת + אישורי מנהל + טביעת TLS) והיא שלב נפרד בשרשרת (#3), כמו
הוספת מארח ל-vCenter.

RBAC כפול (עיקרון 5 + ההיררכיה החד-כיוונית של #655):

- ``admin_only`` — deploy מקבל 403, בדיוק כמו בשאר מסכי הניהול.
- ``require_standalone`` — משני מקבל 409: הוא אינו מנהל ילדים, וההיררכיה
  זורמת מלמעלה למטה בלבד. האכיפה חוזרת גם בשכבת ה-service, כדי שקריאה
  ישירה לפונקציה על משני תיכשל בדיוק כמו דרך ה-API.
"""

from __future__ import annotations

import logging
import os
from contextlib import closing
import re
import sqlite3
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.websockets import WebSocketDisconnect

from server.console import auth, monitor, viewer_sessions
from server.agent import registry
from server.interserver import (api as interserver_api, auth as interserver_auth, peer_safe, source_routing,
                                storage_client, storage_nodes, storage_transfer)
from server.agent.api import ServerContext
from server.offloop import off_loop   # #2750
from server.db import journal, now_iso
from server.core import ports as product_ports   # #3871

log = logging.getLogger("imagesrv.console_storage")


def secondary_unreachable(exc: BaseException, port=None) -> str:
    """הודעה בעברית כשהשרת המשני לא ענה (#1016). הטקסט הגולמי של מערכת
    ההפעלה ([WinError 10061], connection refused) הולך ללוג בלבד; הכישלון
    עצמו נשאר גלוי (עיקרון 5)."""
    log.warning("secondary unreachable: %s: %s", type(exc).__name__, exc)
    shown = port if port else product_ports.INTERSERVER
    text = f"שרת המשנה לא עונה בכתובת הזו — בדקו כתובת, פורט {shown} וחומת אש"
    if shown == product_ports.RETIRED_INTERSERVER:
        # #3871: שרת משנה ששודך לפני 77xx נשאר עם הכתובת של אז, והיא אינה מומרת — הכישלון נשאר גלוי, עם הסיבה והצעד.
        text += (f". זה הפורט הבין-שרתי שלפני מעבר המוצר לפורטי 77xx; השרת עונה היום בפורט "
                 f"{product_ports.INTERSERVER}: נתקו את שרת המשנה ושדכו אותו מחדש")
    return text


def contact_failure(exc: BaseException, port=None) -> str:
    """#595: מה הלקוח רואה כשהפנייה למשני נכשלה. הודעה עוברת רק מחריגה
    שאנחנו כותבים (ערוץ, קובץ אישורים, זהות — אחרי ``redact_secrets``);
    ``OSError`` — המשפט של #1016; כל חריגה אחרת — משפט קבוע, והפרטים ליומן."""
    if isinstance(exc, (storage_client.InterserverClientError, interserver_auth.CredentialFileError,
                        interserver_auth.InterserverURLError, storage_nodes.IdentityError)):
        return interserver_auth.redact_secrets(str(exc))
    if isinstance(exc, OSError):
        return secondary_unreachable(exc, port)
    log.warning("secondary contact failed: %s: %s", type(exc).__name__,
                interserver_auth.redact_secrets(str(exc)))
    return "הפנייה לשרת המשנה נכשלה — הפרטים ביומן השרת"


def _node_port(node) -> int | None:
    """הפורט מכתובת הרשומה, להודעה של #1016; כתובת שלא נקראת — ברירת המחדל."""
    try:
        return interserver_auth.parse_interserver_url(node["base_url"])[1]
    except interserver_auth.InterserverURLError:
        return None


class _NotSent(Exception):
    """#1179 שלב 2: הכתיבה לא יצאה מהראשי (אין זהות/טוקן, החיבור לא נפתח)."""


def create_storage_router(ctx: ServerContext, data_dir=None) -> APIRouter:
    router = APIRouter(prefix="/api/console")
    _current_user, admin_only = auth.dependencies(ctx.conn)

    def require_standalone(user=Depends(admin_only)) -> tuple[str, str]:
        """מנהל **וגם** שרת ראשי. deploy נופל ב-403 מ-``admin_only``
        עוד לפני שמגיעים לכאן; משני נופל כאן ב-409."""
        if storage_nodes.role(ctx.conn) != storage_nodes.ROLE_STANDALONE:
            raise HTTPException(
                409, "ניהול שרתי משנה אפשרי רק בשרת ראשי (standalone)")
        return user

    # --- קבוצות אחסון -------------------------------------------------------

    @router.get("/storage-node-groups")
    def list_groups(user=Depends(require_standalone)):
        return storage_nodes.list_groups(ctx.conn, user)

    @router.post("/storage-node-groups")
    async def create_group(request: Request, user=Depends(require_standalone)):
        label = (await request.json()).get("label", "")
        try:
            gid = await run_in_threadpool(storage_nodes.create_group, ctx.conn, label, user)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return {"id": gid}

    @router.post("/storage-node-groups/order")
    async def reorder_groups(request: Request, user=Depends(require_standalone)):
        ids = (await request.json()).get("ids")
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise HTTPException(400, "צריך רשימת מזהים")
        try:
            await run_in_threadpool(storage_nodes.reorder_groups, ctx.conn, ids, user)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return {"ok": True}

    @router.put("/storage-node-groups/{gid}")
    async def rename_group(gid: str, request: Request,
                           user=Depends(require_standalone)):
        label = (await request.json()).get("label", "")
        try:
            await run_in_threadpool(storage_nodes.rename_group, ctx.conn, gid, label, user)
        except ValueError as exc:
            raise HTTPException(404 if "לא קיימת" in str(exc) else 400, str(exc))
        return {"ok": True}

    @router.delete("/storage-node-groups/{gid}")
    def delete_group(gid: str, user=Depends(require_standalone)):
        try:
            storage_nodes.delete_group(ctx.conn, gid, user)
        except ValueError as exc:
            raise HTTPException(404, str(exc))
        return {"ok": True}

    # --- משניים רשומים ------------------------------------------------------

    @router.get("/storage-nodes")
    def list_nodes(user=Depends(require_standalone)):
        return storage_nodes.list_nodes(ctx.conn, user)

    @router.put("/storage-nodes/{nid}")
    async def edit_node(nid: str, request: Request,
                        user=Depends(require_standalone)):
        """שינוי שם ו/או שיוך לקבוצה, ב**טרנזאקציה אחת** (#732).
        ``group_id`` הנוכח בגוף — כולל ``null`` — משמעו שיוך מפורש
        (``null`` = ניתוק). שדה שאינו בגוף אינו נוגע בערך הקיים."""
        body = await request.json()
        kwargs = {}
        if "label" in body:
            kwargs["label"] = body["label"]
        if "group_id" in body:
            kwargs["group_id"] = body["group_id"]
        try:
            await run_in_threadpool(storage_nodes.edit_node, ctx.conn, nid, user, **kwargs)
        except ValueError as exc:
            raise HTTPException(404 if "לא קיים" in str(exc) else 400, str(exc))
        return {"ok": True}

    # --- #1233: ניתוב לפי מיקום (מוקאפ 11) ---------------------------------------

    @router.get("/storage-routing")
    def routing_table(user=Depends(require_standalone)):
        """הטבלה "מיקום כל שרת": מיקום ומקור מועדף לכל משני, ומיקום הראשי; `enabled` = הערך שבתוקף."""
        storage_nodes.assert_can_manage_nodes(ctx.conn, user)
        return {"enabled": source_routing.enabled(ctx.conn),
                "primary_location": source_routing.primary_location(ctx.conn),
                "nodes": source_routing.table(ctx.conn)}

    @router.put("/storage-routing/{nid}")
    async def routing_set(nid: str, request: Request, user=Depends(require_standalone)):
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(400, "גוף הבקשה חייב להיות אובייקט")

        def write():
            storage_nodes.assert_can_manage_nodes(ctx.conn, user)
            source_routing.set_route(ctx.conn, nid, user, location=body.get("location", ""),
                                     preferred_source=body.get("preferred_source"))
        try:
            await run_in_threadpool(write)
        except ValueError as exc:
            raise HTTPException(404 if "לא קיים" in str(exc) else 400, str(exc))
        return {"ok": True}

    @router.get("/storage-nodes/{nid}/source")
    def routing_source(nid: str, image: str, user=Depends(require_standalone)):
        """מאיפה `nid` יקבל את האימג' לפי הכלל. שואל כל מועמד אם האימג' אצלו; שרת שלא ענה נרשם "unknown" ולא נבחר."""
        from server.library.images import valid_image_id
        storage_nodes.assert_can_manage_nodes(ctx.conn, user)
        if storage_transfer._node(ctx.conn, nid) is None:
            raise HTTPException(404, "שרת משנה לא קיים")
        if not valid_image_id(image):
            raise HTTPException(400, f"מזהה אימג' לא תקין: {image!r}")

        def has_image(stop: str):
            node = storage_transfer._node(ctx.conn, stop)
            client, token = storage_nodes.node_client(ctx.conn, data_dir, node)
            with client:
                return client.get_json(f"/images/{image}", token).get("present") is True

        return source_routing.choose_source(ctx.conn, nid, has_image)

    @router.post("/storage-nodes/{nid}/disabled")
    async def set_disabled(nid: str, request: Request,
                           user=Depends(require_standalone)):
        # #732: פרסור בוליאני קפדני. ``bool("false")`` הוא ``True``,
        # ולכן ``{"disabled": "false"}`` היה **משבית** משני. מקבלים רק
        # בוליאני אמיתי; מחרוזת/מספר/אובייקט נדחים ב-400.
        disabled = (await request.json()).get("disabled")
        if not isinstance(disabled, bool):
            raise HTTPException(400, "השדה disabled חייב להיות בוליאני (true/false)")
        try:
            await run_in_threadpool(storage_nodes.set_node_disabled, ctx.conn, nid, disabled, user)
        except ValueError as exc:
            raise HTTPException(404, str(exc))
        return {"ok": True}

    @router.delete("/storage-nodes/{nid}")
    def delete_node(nid: str, user=Depends(require_standalone)):
        try:
            storage_nodes.delete_node(ctx.conn, nid, user)
        except ValueError as exc:
            raise HTTPException(404, str(exc))
        return {"ok": True}

    # --- העברת אימג' ראשי→משני (#655 v1) ------------------------------------
    #
    # admin+standalone. ההעברה היא משימת רקע; כאן רק פתיחה ותצוגה. הכניסה
    # לספריית המשני עוברת אימות sha256 **שם** (import_tar) — הראשי מדווח
    # ``done`` רק אחרי 200 שהמשני החזיר אחרי האימות.

    @router.post("/storage-nodes/{nid}/transfer")
    async def start_transfer(nid: str, request: Request,
                             user=Depends(require_standalone)):
        body = await request.json()
        image_id = str(body.get("image_id") or "")
        location_id = str(body.get("location_id") or "loc_local")
        try:
            tid = storage_transfer.start_transfer(
                ctx, data_dir, nid, image_id, user, location_id=location_id)
        except storage_transfer.TransferError as exc:
            raise HTTPException(exc.status, exc.detail)
        return {"id": tid}

    @router.get("/storage-transfers")
    def all_transfers(user=Depends(require_standalone)):
        return storage_transfer.list_transfers(ctx.conn, user)

    @router.post("/storage-transfers/{tid}/cancel")
    def cancel_transfer(tid: str, user=Depends(require_standalone)):
        try:
            return storage_transfer.cancel_transfer(ctx.conn, tid, user)
        except storage_transfer.TransferError as extra:
            raise HTTPException(extra.status, extra.detail)

    # --- משיכת אימג' משני→ראשי (#1071) ---------------------------------------
    #
    # היוזם תמיד הראשי. המשני רק עונה GET. deploy → 403 (אין קונסולה, #1073);
    # שרת שאינו standalone → 409. אימג' שכבר קיים בראשי → 409, לא דריסה.

    @router.post("/storage-nodes/{nid}/pull")
    async def start_pull(nid: str, request: Request,
                         user=Depends(require_standalone)):
        body = await request.json()
        image_id = str(body.get("image_id") or "")
        # #1781: מיקום היעד בראשי, כמו ב-``…/transfer``. בלי בחירה — ``loc_local``.
        location_id = str(body.get("location_id") or "loc_local")
        try:
            tid = storage_transfer.start_pull(ctx, data_dir, nid, image_id, user,
                                              location_id=location_id)
        except storage_transfer.TransferError as extra:
            raise HTTPException(extra.status, extra.detail)
        return {"id": tid}

    # #1017: כל פרוקסי רושם את תוצאת הקריאה על השורה (``record_contact``)
    # ומחזיר את שלושת שדות המגע (``last_seen_at``/``last_error``/
    # ``last_error_at``) — זמן השרת, לא שעון הדפדפן. "תשובה לא צפויה" היא
    # מגע (המשני ענה) **וגם** כשל (התשובה אינה שמישה) — נרשמת ככשל.

    def _contact(node, error: str | None) -> dict:
        storage_nodes.record_contact(ctx.conn, node["id"], error=error)
        return storage_nodes.contact_fields(ctx.conn, node["id"])

    @router.post("/storage-nodes/{nid}/check")
    def node_check(nid: str, user=Depends(require_standalone)):
        """#1017: "בדוק חיבור" — ``GET /ping`` המאומת של המשני בלבד, בלי
        לשלוף מכונות או אימג'ים. ``connected:false`` עם הסיבה — 200, לא 5xx;
        משני מושבת אינו נשאל (ואינו נרשם כ"לא ענה")."""
        node = storage_nodes.node_row(ctx.conn, nid)
        if node is None:
            raise HTTPException(404, "שרת משנה לא קיים")
        if node["disabled_at"]:
            return {"connected": False, "error": "שרת המשנה מושבת",
                    "checked_at": now_iso(), "node_id": None, "protocol_version": None,
                    **storage_nodes.contact_fields(ctx.conn, node["id"])}
        try:
            client, token = storage_nodes.node_client(ctx.conn, data_dir, node)
            with client:
                answer = client.ping(token)
        except Exception as exc:                             # noqa: BLE001
            error = contact_failure(exc, _node_port(node))      # #595
            return {"connected": False, "error": error, "checked_at": now_iso(),
                    "node_id": None, "protocol_version": None,
                    **_contact(node, error)}
        if not isinstance(answer, dict) or answer.get("ok") is not True:
            error = "תשובה לא צפויה משרת המשנה"
            return {"connected": False, "error": error, "checked_at": now_iso(),
                    "node_id": None, "protocol_version": None,
                    **_contact(node, error)}
        storage_nodes.record_version(ctx.conn, node["id"], answer)   # #1300
        return {"connected": True, "error": None, "checked_at": now_iso(),
                "node_id": answer.get("node_id"),
                "protocol_version": answer.get("protocol_version"),
                **_contact(node, None)}

    @router.get("/storage-nodes/{nid}/images")
    def node_images(nid: str, user=Depends(require_standalone)):
        """פרוקסי ל-``GET /images`` של המשני. כשל חיבור = ``connected:false``."""
        node = storage_nodes.node_row(ctx.conn, nid)
        if node is None:
            raise HTTPException(404, "שרת משנה לא קיים")
        if node["disabled_at"]:
            return {"connected": False, "error": "שרת המשנה מושבת", "images": [],
                    **storage_nodes.contact_fields(ctx.conn, node["id"])}
        try:
            client, token = storage_nodes.node_client(ctx.conn, data_dir, node)
            with client:
                answer = client.get_json("/images", token)
        except Exception as extra:                           # noqa: BLE001
            error = contact_failure(extra, _node_port(node))    # #595
            return {"connected": False, "error": error, "images": [],
                    **_contact(node, error)}
        if not isinstance(answer, list):
            error = "תשובה לא צפויה משרת המשנה"
            return {"connected": False, "error": error, "images": [],
                    **_contact(node, error)}
        # #1634: כמו ה-relay — המשני אינו מקור אמין לדפדפן של הראשי.
        return {"connected": True, "error": None, "images": peer_safe.defang(answer),
                **_contact(node, None)}

    # --- צפייה במשני: המכונות שלו (#655 v1) ----------------------------------
    #
    # הראשי שואל את המשני בערוץ המאומת ומחזיר את התשובה כפי שהיא. כשל
    # חיבור אינו 5xx אלא ``connected:false`` עם הסיבה — כרטיס הסניף מציג
    # "לא מחובר" במקום להיעלם (עיקרון 5: לא-הצלחנו-לשאול ≠ אין מכונות).

    @router.get("/storage-nodes/{nid}/machines")
    def node_machines(nid: str, user=Depends(require_standalone)):
        node = storage_nodes.node_row(ctx.conn, nid)
        if node is None:
            raise HTTPException(404, "שרת משנה לא קיים")
        if node["disabled_at"]:
            return {"connected": False, "error": "שרת המשנה מושבת", "machines": [],
                    **storage_nodes.contact_fields(ctx.conn, node["id"])}
        try:
            client, token = storage_nodes.node_client(ctx.conn, data_dir, node)
            with client:
                answer = client.get_json("/machines", token)
        except Exception as exc:                             # noqa: BLE001
            error = contact_failure(exc, _node_port(node))      # #595
            return {"connected": False, "error": error, "machines": [],
                    **_contact(node, error)}
        machines = answer.get("machines")
        if not isinstance(machines, list):
            error = "תשובה לא צפויה משרת המשנה"
            return {"connected": False, "error": error, "machines": [],
                    **_contact(node, error)}
        storage_nodes.record_version(ctx.conn, node["id"], answer)   # #1300
        return {"connected": True, "error": None, "machines": peer_safe.defang(machines),   # #1634
                "node_id": peer_safe.defang(answer.get("node_id")), **_contact(node, None)}

    # --- הקונסולה של המשני דרך הראשי: GET מרשימה מותרת (#1179) ---------------
    #
    # הדפדפן קורא ל-``…/storage-nodes/{id}/console/<נתיב קונסולה>`` כשנבחר משני
    # (``api()`` ב-console.js), והעמוד של הראשי מצייר את מה שחוזר — אותם
    # עמודים ואותן לשוניות. רק GET ורק נתיב מ-``CONSOLE_GETS``; נתיב אחר אינו
    # נשלח למשני. כשל חיבור/דחייה של הערוץ → 502 עם הסיבה (העמוד מציג "לא
    # נקרא"), לא תשובה ריקה. 401/403 של המשני אינם עוברים כפי שהם — 401 היה
    # שולח את הדפדפן לכניסה **לראשי**. כל מחרוזת עוברת ``peer_safe.defang``.

    @router.get("/storage-nodes/{nid}/console/{path:path}")
    def node_console(nid: str, path: str, request: Request,
                     user=Depends(require_standalone)):
        sub = "/" + path
        kind = interserver_api.console_get_type(sub)
        if kind is None:
            raise HTTPException(404, "הנתיב אינו זמין דרך שרת המשנה")
        node = storage_nodes.node_row(ctx.conn, nid)
        if node is None:
            raise HTTPException(404, "שרת משנה לא קיים")
        label = node["label"] or "שרת המשנה"
        if node["disabled_at"]:
            raise HTTPException(409, f"{label} מושבת — לא נשאל")
        query = request.url.query
        # ``sub`` כבר עבר את ``console_get_type`` (בלי ``%``/``\``/``..``) — עובר כפי שהוא.
        target = "/console" + sub + (f"?{query}" if query else "")
        try:
            client, token = storage_nodes.node_client(ctx.conn, data_dir, node)
            with client:
                status, answer = client.get_answer(
                    target, token, {"ImageSrv-Acting-User": user[0]})
        except Exception as exc:                             # noqa: BLE001
            error = contact_failure(exc, _node_port(node))      # #2543
            _contact(node, error)
            raise HTTPException(502, f"{label} לא ענה: {error}")
        if status != 200:
            error = f"הערוץ סירב ({status}): {answer.get('detail') if isinstance(answer, dict) else ''}"
            _contact(node, error)
            raise HTTPException(502, f"{label} לא ענה: {error}")
        if (not isinstance(answer, dict) or not isinstance(answer.get("status"), int)
                or isinstance(answer.get("status"), bool) or "body" not in answer):
            _contact(node, "תשובה לא צפויה משרת המשנה")
            raise HTTPException(502, f"{label}: תשובה לא צפויה מהמשני")
        _contact(node, None)
        inner, body = answer["status"], peer_safe.defang(answer["body"])
        if inner == 200:
            if not isinstance(body, kind):
                raise HTTPException(
                    502, f"{label}: תשובה לא צפויה מהמשני ל-{sub} (לא {kind.__name__})")
            sent = answer.get("headers") if isinstance(answer.get("headers"), dict) else {}
            # הכותרות האלה הן זמן ISO / true / מספר — ערך אחר אינו עובר כלל.
            forward = {k: v for k, v in sent.items()
                       if k in interserver_api.CONSOLE_HEADERS and isinstance(v, str)
                       and re.fullmatch(r"[A-Za-z0-9:.+\-]{1,64}", v)}
            return JSONResponse(body, headers=forward)
        detail = body.get("detail") if isinstance(body, dict) else None
        detail = detail if isinstance(detail, str) else f"שגיאה {inner}"
        if inner in (400, 404, 409, 422):
            raise HTTPException(inner, detail)
        raise HTTPException(502, f"{label} החזיר {inner}: {detail}")

    # --- כתיבה למשני מהראשי, מרשימה מותרת (#1179 שלב 2) ---------------------
    #
    # admin + standalone כמו כל הנתיבים כאן. רק ``(שיטה, נתיב)`` מ-``CONSOLE_WRITES``
    # — אחר 404 בלי לשאול. גוף עד ``MAX_CONSOLE_WRITE_BODY``, JSON. **ערך שעבר
    # ``defang`` אינו חוזר למשני**: גוף שנושא תו כזה → 409, גלוי (ראו ``peer_safe``).
    # כל ניסיון נרשם ביומן הראשי (``peer_write``) עם התוצאה; המשני רושם משלו.
    # כשל: לפני שהבקשה נכתבה במלואה (החיבור לא נפתח, או ECONNRESET בתוך ה-sendall)
    # → 502 "לא נשלחה"; אחרי כתיבה מלאה → 502 "לא ידוע אם בוצעה" —
    # שני מצבים שונים (עיקרון 5), לא "נכשל" אחד.

    @router.api_route("/storage-nodes/{nid}/console/{path:path}",
                      methods=["POST", "PUT", "DELETE"])
    async def node_console_write(nid: str, path: str, request: Request,
                                 user=Depends(require_standalone)):
        import asyncio
        import json
        method, sub = request.method, "/" + path
        if not interserver_api.console_write_allowed(method, sub):
            raise HTTPException(404, "הפעולה אינה זמינה על שרת המשנה מכאן")
        node = await run_in_threadpool(storage_nodes.node_row, ctx.conn, nid)   # #2750
        if node is None:
            raise HTTPException(404, "שרת משנה לא קיים")
        label = node["label"] or "שרת המשנה"
        what = f"{label} ({nid}): {method} {sub}"
        if node["disabled_at"]:
            raise HTTPException(409, f"{label} מושבת — לא נשאל")
        raw = await request.body()
        if len(raw) > interserver_api.MAX_CONSOLE_WRITE_BODY:
            raise HTTPException(413, "גוף הבקשה גדול מהתקרה")
        try:
            body = json.loads(raw) if raw else None
        except ValueError:
            raise HTTPException(400, "גוף JSON לא תקין")
        tainted = peer_safe.carries_defanged(body)
        if tainted is not None:
            raise HTTPException(409, (
                "הערך כולל תו שהוחלף בתצוגה משרת המשנה (‹ › ” ’ ˋ ＆) — שמירה מכאן הייתה "
                f"משנה אותו בשקט במשני: \"{tainted[:80]}\". תקנו את הערך בקונסולה של {label}."))
        query = request.url.query
        target = "/console" + sub + (f"?{query}" if query else "")

        def send() -> tuple[int, object]:
            try:
                client, token = storage_nodes.node_client(ctx.conn, data_dir, node)
                slow = interserver_api.CONSOLE_WRITE_TIMEOUTS.get(sub)   # #1776
                if slow is not None:
                    client.request_timeout = slow
                client.open()
            except Exception as exc:                         # noqa: BLE001
                raise _NotSent(contact_failure(exc, _node_port(node)))   # #2543
            try:
                with closing(client):
                    return client.send_answer(method, target, token, body,
                                              {"ImageSrv-Acting-User": user[0]})
            except storage_client.RequestNotSent as exc:
                raise _NotSent(contact_failure(exc))                     # #2543

        try:
            status, answer = await asyncio.to_thread(send)
        except _NotSent as exc:
            await run_in_threadpool(_contact, node, str(exc))
            await run_in_threadpool(journal, ctx.conn, "peer_write", f"{what} → לא נשלחה: {exc}", user[0])
            raise HTTPException(502, f"{label} לא ענה — הפעולה לא נשלחה: {exc}")
        except Exception as exc:                             # noqa: BLE001
            # #2543: אחרי השליחה "לא עונה בכתובת הזו" אינו נכון — חריגה שלנו עוברת,
            # וכל טקסט אחר (OSError, SSL) ליומן השרת.
            if isinstance(exc, storage_client.InterserverClientError):
                error = interserver_auth.redact_secrets(str(exc))
            else:
                log.warning("secondary write dropped after send: %s: %s", type(exc).__name__,
                            interserver_auth.redact_secrets(str(exc)))
                error = "הפרטים ביומן השרת"
            await run_in_threadpool(_contact, node, error)
            await run_in_threadpool(journal, ctx.conn, "peer_write", f"{what} → לא ידוע: {error}", user[0])
            raise HTTPException(502, f"החיבור ל-{label} נפל אחרי השליחה — לא ידוע אם "
                                     f"הפעולה בוצעה. רעננו ובדקו: {error}")
        if status != 200 or not isinstance(answer, dict) or not isinstance(
                answer.get("status"), int) or isinstance(answer.get("status"), bool):
            detail = answer.get("detail") if isinstance(answer, dict) else ""
            error = f"הערוץ סירב ({status}): {detail}" if status != 200 else "תשובה לא צפויה משרת המשנה"
            if status == 404:
                # #1776: ``(method, sub)`` כבר עבר את הרשימה **שלנו** למעלה. 404 מהערוץ
                # = הרשימה של המשני אינה מכירה אותו, כלומר המשני ישן מהראשי (נמדד 20/10:
                # חיפה v0.75.0 מול /update/check). התשובה שלו נשארת בסוגריים, כראיה.
                what = ("לעדכון מרחוק" if sub.startswith("/update/")
                        else f"לפעולה הזו מרחוק ({method} {sub})")
                error = (f"שרת המשנה בגרסה ישנה מדי {what} — עדכנו אותו פעם אחת "
                         f"מהקונסולה שלו (הערוץ ענה 404: {detail})")
            await run_in_threadpool(_contact, node, error)
            await run_in_threadpool(journal, ctx.conn, "peer_write", f"{what} → {error}", user[0])
            raise HTTPException(502, f"{label}: {error}")
        await run_in_threadpool(_contact, node, None)
        inner, reply = answer["status"], peer_safe.defang(answer.get("body"))
        await run_in_threadpool(journal, ctx.conn, "peer_write", f"{what} → {inner}", user[0])
        if inner == 200:
            return JSONResponse(reply)
        detail = reply.get("detail") if isinstance(reply, dict) else None
        detail = detail if isinstance(detail, str) else f"שגיאה {inner}"
        if inner in (400, 404, 409, 422):
            raise HTTPException(inner, detail)
        raise HTTPException(502, f"{label} החזיר {inner}: {detail}")

    # --- מוניטור למכונה של המשני, דרך המשני (#655 v1) ------------------------
    #
    # פרוקסי-של-פרוקסי: הדפדפן ↔ הראשי (WebSocket) ↔ המשני (מנהרה בערוץ
    # המאומת) ↔ המכונה (RFB). הראשי לעולם אינו רואה סוד של מכונה — המשני
    # מזדהה מולה בסוד שלו (#846) ומעביר לראשי זרם שכבר עבר SecurityResult.
    # קודי הסגירה כמו במוניטור המקומי (סעיף 14 ב-interfaces.md); כשל שהגיע
    # מהמשני חוזר כ-4000+הקוד שלו עם ה-detail שלו כסיבה.

    #: #1129: הכותב אל המנהרה של כל מוניטור-דרך-משני פתוח, לפי ``nid/mac``
    #: — הנתיב היחיד של פקודת כוח למכונה של המשני (ראו ``monitor.power``).
    tunnels: dict[str, object] = {}
    refusals = monitor.RefusalLog()   # #1855: כשלי התחברות לפני הגשר — ליומן, בצבירה

    @router.post("/storage-nodes/{nid}/monitor/{mac}/power")
    async def remote_power(nid: str, mac: str, body: dict,
                           user=Depends(require_standalone)):
        """#1129: כוח למכונה של המשני — אותו חוזה כמו `POST /monitor/{mac}/power`,
        אלא שהשם הקנוני מגיע מרשימת המכונות של **המשני** (הראשי אינו רושם
        אותה), והפריים נכתב למנהרה הפתוחה — המשני מעביר אותו למכונה
        כמו כל בייט אחר אחרי SecurityResult."""
        import asyncio
        node = await run_in_threadpool(storage_nodes.node_row, ctx.conn, nid)   # #2750
        if node is None:
            raise HTTPException(404, "שרת משנה לא קיים")
        canonical = registry.normalize_mac(mac)
        if canonical is None:
            raise HTTPException(404, "מכונה לא מוכרת")
        action = body.get("action")
        if action not in monitor.POWER_ACTIONS:
            raise HTTPException(400, "פעולה לא מוכרת — reboot או poweroff")

        def remote_row() -> dict | None:
            client, token = storage_nodes.node_client(ctx.conn, data_dir, node)
            with client:
                answer = client.get_json("/machines", token)
            machines = answer.get("machines") if isinstance(answer, dict) else None
            for row in machines or []:
                if isinstance(row, dict) and row.get("mac") == canonical:
                    return row
            return None

        try:
            row = await asyncio.to_thread(remote_row)
        except Exception as exc:                             # noqa: BLE001
            raise HTTPException(502, "שרת המשנה אינו זמין: "
                                + contact_failure(exc, _node_port(node)))   # #2543
        name = row.get("name") if row else None
        if name is None:
            raise HTTPException(404, "המכונה אינה רשומה בשרת המשנה")
        if body.get("confirm") != name:
            raise HTTPException(403, monitor.POWER_NAME_STALE)   # #1850: איש אינו מקליד
        # #2240: כמו ב-`monitor.power` — באמצע שיכפול מקומי (לפי המשני) לא נשלח
        # `poweroff -f` בלי בחירה; דרך הסוכן = `…/console/monitor/{mac}/agent-power`.
        # משני ישן שאינו מדווח `local_copy` — ההתנהגות שלפני #2240.
        copying = row.get("local_copy") is True
        if copying and body.get("immediate") is not True:
            return JSONResponse(status_code=409, content={
                "detail": monitor.POWER_OVER_LOCAL_COPY, "local_copy": True})
        writer = tunnels.get(f"{nid}/{canonical}")
        if writer is None:
            raise HTTPException(
                409, "המחשב לא מחובר, ולכן אי אפשר לשלוח לו את הפקודה. אם הוא כבוי, הדליקו אותו (WoL) ונסו שוב")
        writer.write(monitor.power_frame(action))
        await writer.drain()
        await run_in_threadpool(
            journal, ctx.conn, "monitor_power", f"{canonical} {action} node={nid}"
            + (" — מיידי, באמצע שיכפול מקומי, בלי סימון היעדים" if copying else ""), user[0])
        return {"ok": True, "action": action}

    @router.websocket("/storage-nodes/{nid}/monitor/{mac}")
    async def remote_monitor(websocket: WebSocket, nid: str, mac: str):
        import asyncio
        if not monitor.origin_allowed(websocket.headers):   # #1129: לפני accept
            await websocket.close(code=monitor.WS_FORBIDDEN,
                                  reason=monitor.ORIGIN_REFUSED)
            return
        await monitor.accept_browser(websocket)             # #904: קוד וסיבה, לא 403
        found = await off_loop(auth.check, ctx.conn, websocket.cookies.get(auth.COOKIE_NAME))
        if found is None:
            await websocket.close(code=monitor.WS_UNAUTHENTICATED, reason="נדרשת התחברות")
            return
        if found[1] != "admin":
            await websocket.close(code=monitor.WS_FORBIDDEN, reason="פעולה למנהל בלבד")
            return
        canonical = registry.normalize_mac(mac)
        where = canonical or monitor.path_word(mac)

        async def refuse(code: int, reason: str) -> None:
            """#1855: סגירה לפני הגשר — ליומן (בצבירה) ולדפדפן, באותה סיבה."""
            reason = monitor.close_reason(reason)
            await off_loop(refusals.record, ctx.conn, where, found[0], code, reason, monitor.path_word(nid))
            await websocket.close(code=code, reason=reason)

        if await off_loop(storage_nodes.role, ctx.conn) != storage_nodes.ROLE_STANDALONE:
            await refuse(4409, "צפייה בשרת המשנה אפשרית רק משרת ראשי")
            return
        node = await off_loop(storage_nodes.node_row, ctx.conn, nid)
        if node is None:
            await refuse(4404, "שרת משנה לא קיים")
            return
        if node["disabled_at"]:
            await refuse(4409, "שרת המשנה מושבת")
            return
        if canonical is None:
            await refuse(4404, "מכונה לא מוכרת")
            return
        try:
            token = interserver_auth.load_credential(node["credential_ref"])
            ident = await off_loop(storage_nodes.identity, ctx.conn, data_dir=data_dir)
            host, port, _ = interserver_auth.parse_interserver_url(node["base_url"])
        except Exception as exc:                             # noqa: BLE001
            await refuse(4500, contact_failure(exc))                 # #2543
            return
        # #1853: כמו המוניטור המקומי — logout/מחיקה/הורדה ל-deploy סוגרים את הגשר.
        cookie = websocket.cookies.get(auth.COOKIE_NAME) or ""
        task = asyncio.current_task()
        if task is not None:
            viewer_sessions.register(cookie, found[0], task)
        writer = None
        try:
            if not await off_loop(monitor.still_admin, ctx.conn, cookie):   # #1853: ביטול בין הבדיקה לרישום
                await websocket.close(code=monitor.WS_UNAUTHENTICATED,
                                      reason=monitor.SESSION_ENDED_REASON)
                return
            try:
                reader, writer = await asyncio.wait_for(storage_client.open_tunnel(
                    host, port, expected_secondary_spki=node["pinned_spki"],
                    cert_path=ident["server_cert_ref"], key_path=ident["server_key_ref"],
                    path=f"/monitor/{canonical}", token=token), timeout=15.0)
            except storage_client.InterserverTunnelRefused as exc:
                await refuse(4000 + exc.status, exc.detail)
                return
            except (OSError, asyncio.TimeoutError, storage_client.InterserverClientError) as exc:
                await refuse(4502, f"השרת המשני אינו זמין: {contact_failure(exc, port)}")   # #2543
                return
            tunnels[f"{nid}/{canonical}"] = writer
            await off_loop(refusals.settle, ctx.conn, canonical, found[0], monitor.path_word(nid))   # #1855
            await off_loop(journal, ctx.conn, "monitor_connected", f"{canonical} node={nid}", found[0])
            outcome = "error"
            try:
                outcome = await monitor.bridge_until_revoked(
                    websocket, task, monitor.bridge_browser(websocket, reader, writer))
            except (WebSocketDisconnect, asyncio.CancelledError):
                outcome = "browser"
                raise
            finally:
                await off_loop(journal, ctx.conn, "monitor_closed",
                               f"{canonical} {outcome} node={nid}", found[0])
        except (WebSocketDisconnect, asyncio.CancelledError):
            await monitor.close_if_revoked(websocket, task)   # #1853: ביטול לפני הגשר
        finally:
            tunnels.pop(f"{nid}/{canonical}", None)
            if task is not None:
                viewer_sessions.forget(cookie, task)
            if writer is not None:
                writer.close()
                try:
                    await writer.wait_closed()
                except Exception:                            # noqa: BLE001
                    pass

    # --- הצד המקומי של המשני: חלון pairing ו-break-glass (#740) --------------
    #
    # פעולות שמנהל מפעיל **מקומית** על המשני. שלושה שומרים, וכולם
    # נאכפים: ``admin_only`` (deploy→403), locality (peer שאינו loopback
    # →403 — נאכף על כתובת ה-peer של ASGI, לא על ``X-Forwarded-For``),
    # ותפקיד secondary (ראשי/עצמאי→409, בשכבת ה-service). היות מנהל
    # מאומת אינו מספיק לבדו — כך דורש הדגל הנעול.

    def require_local(request: Request, user=Depends(admin_only)) -> tuple[str, str]:
        client = request.client
        if not interserver_auth.is_loopback(client.host if client else None):
            raise HTTPException(403, "פעולת pairing מקומית מותרת מ-loopback בלבד")
        return user

    def _pairing_http(exc: Exception) -> HTTPException:
        if isinstance(exc, storage_nodes.NodeManagementUnauthorized):
            return HTTPException(403, str(exc))
        return HTTPException(409, str(exc))   # NotSecondary / ParentAlreadyEnrolled

    @router.post("/storage-pairing-window")
    def open_pairing_window(user=Depends(require_local)):
        """פותח חלון pairing מקומי ומחזיר את הקוד **פעם אחת בלבד**."""
        try:
            return storage_nodes.open_local_pairing(ctx.conn, user)
        except (storage_nodes.NotSecondaryError,
                storage_nodes.ParentAlreadyEnrolledError,
                storage_nodes.NodeManagementUnauthorized) as exc:
            raise _pairing_http(exc)

    @router.get("/storage-pairing-window")
    def pairing_window_status(user=Depends(require_local)):
        """מצב החלון — **בלי הקוד**. refresh/status לעולם אינם מחזירים אותו."""
        try:
            return storage_nodes.local_pairing_status(ctx.conn, user)
        except (storage_nodes.NotSecondaryError,
                storage_nodes.NodeManagementUnauthorized) as exc:
            raise _pairing_http(exc)

    @router.delete("/storage-parent")
    def unbind_parent(user=Depends(require_local)):
        """פינוי מקומי (break-glass): מנתק את האב הרשום וסוגר חלון פתוח."""
        try:
            storage_nodes.unbind_parent(ctx.conn, user)
        except (storage_nodes.NotSecondaryError,
                storage_nodes.NodeManagementUnauthorized) as exc:
            raise _pairing_http(exc)
        return {"ok": True}

    # --- הצד של הראשי: הוספת משני דרך enrollment מוקשח (#740) ----------------
    #
    # admin+standalone (``require_standalone``). המנהל מזין כתובת מפורשת,
    # קוד חד-פעמי, ואת ה-SPKI של המשני כפי שהוא מוצג שם. ``preview`` קורא
    # את ה-SPKI של השרת כדי שהמנהל יַשווה **לפני** שהוא שולח את הקוד; אין
    # כאן שם משתמש/סיסמה של המשני (הדגם הנעול הסיר את זה).

    def _identity():
        if data_dir is None:
            raise HTTPException(500, "data_dir לא הוגדר — אין זהות TLS בין-שרתית")
        return storage_nodes.ensure_identity(ctx.conn, data_dir)

    @router.post("/storage-nodes/enroll/preview")
    async def enroll_preview(request: Request, user=Depends(require_standalone)):
        """קורא את ה-SPKI של המשני שבכתובת, להשוואה ידנית מול תצוגת המשני."""
        body = await request.json()
        url = body.get("url", "")
        # #1997: השם נבדק כבר כאן (שלב 1 בחלון), לא אחרי שהמפעיל הקליד את הקוד.
        if "label" in body:
            try:
                storage_nodes.check_label(body["label"])
            except ValueError as exc:
                raise HTTPException(400, str(exc))
        try:
            host, port, _ = interserver_auth.parse_interserver_url(url)
        except interserver_auth.InterserverURLError as exc:
            raise HTTPException(400, str(exc))
        try:
            spki = await run_in_threadpool(storage_client.fetch_server_spki, host, port)
        except Exception as exc:                             # noqa: BLE001
            raise HTTPException(502, secondary_unreachable(exc, port))
        return {"secondary_spki": spki, "node_id": interserver_auth.node_id_from_spki(spki)}

    @router.post("/storage-nodes/enroll")
    async def enroll(request: Request, user=Depends(require_standalone)):
        """מבצע pairing מוקשח מול המשני, כותב את הטוקן לקובץ 0600, ורק אז
        רושם את המשני. הטוקן לעולם אינו חוזר בתשובה ואינו נכתב ל-DB/יומן."""
        body = await request.json()
        # #2750: ה-pairing הוא רשת סינכרונית (עד פסק הזמן) ורישום ב-sqlite — לא על הלולאה.
        return await run_in_threadpool(_enroll, user, body)

    def _enroll(user, body):
        url = body.get("url", "")
        version = str(body.get("protocol_version", ""))
        if version != interserver_auth.PROTOCOL_VERSION:
            raise HTTPException(426, f"גרסת פרוטוקול חייבת להיות {interserver_auth.PROTOCOL_VERSION}")
        expected_spki = str(body.get("expected_secondary_spki") or "")
        if not expected_spki:
            raise HTTPException(400, "חסר expected_secondary_spki (הצמד את ה-SPKI של שרת המשנה)")
        # #1997: שם שרת המשנה הוא שם מחשב — נבדק **לפני** ה-pairing. אחרי
        # ה-pairing המשני כבר קשור, ורשומה שנופלת על השם משאירה אותו קשור.
        try:
            storage_nodes.check_label(body.get("label"))
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        try:
            _host, enroll_port, _ = interserver_auth.parse_interserver_url(url)
        except interserver_auth.InterserverURLError as exc:
            raise HTTPException(400, str(exc))

        ident = _identity()
        try:
            result = storage_client.pair_secondary(
                url, code=str(body.get("code") or ""),
                expected_secondary_spki=expected_spki,
                cert_pem=ident["cert_pem"], key_pem=ident["key_pem"],
                primary_id=ident["node_id"])
        except storage_client.InterserverIdentityMismatch as exc:
            # #883: ההצהרה סותרת את המפתח — כשל בקול, לפני שהקוד נשלח.
            raise HTTPException(400, interserver_auth.redact_secrets(str(exc)))
        except storage_client.InterserverClientError as exc:
            # הודעת ה-detail עלולה לשאת חומר — מסתירים לפני שהיא עוזבת.
            raise HTTPException(502, interserver_auth.redact_secrets(str(exc)))
        except OSError as exc:
            # החיבור עצמו לא נפתח (סירוב, אין נתיב, זמן קצוב) — #1016.
            raise HTTPException(502, secondary_unreachable(exc, enroll_port))

        # #883: המזהה — וממנו שם קובץ הטוקן — נגזר מה-SPKI שהמפעיל הצמיד
        # וה-handshake אימת, לא מהצהרת ה-JSON של המשני. חגורה שנייה על
        # שם הקובץ: רק ``sn_<hex>`` נכנס ל-``secondaries/``.
        secondary_id = interserver_auth.node_id_from_spki(expected_spki)
        if not storage_nodes.valid_node_id(secondary_id):
            raise HTTPException(400, f"מזהה משני לא תקין: {secondary_id!r}")
        cred_dir = Path(data_dir) / "secondaries"
        cred_dir.mkdir(parents=True, exist_ok=True)
        # CodeQL #782-787/#791: חגורה שלישית, בצורה שהניתוח מזהה — הנתיב המנורמל
        # חייב להישאר בתוך `secondaries/`. אחרי `valid_node_id` זה תמיד נכון.
        cred_root = os.path.normpath(cred_dir)
        cred_file = os.path.normpath(os.path.join(cred_root, f"{secondary_id}.token"))
        if not cred_file.startswith(cred_root + os.sep):
            raise HTTPException(400, f"מזהה משני לא תקין: {secondary_id!r}")
        cred_path = Path(cred_file)
        # קודם הקובץ העמיד (0600), ורק אחרי שהצליח — רשומת ה-DB.
        interserver_auth.write_credential_0600(cred_path, result["token"])
        try:
            node_row = storage_nodes.enroll_node(
                ctx.conn, user, label=body.get("label", ""), base_url=url,
                node_id=secondary_id, pinned_spki=expected_spki,
                client_cert_ref=interserver_auth.certificate_ref(ident["cert_pem"]),
                credential_ref=str(cred_path),
                protocol_version=interserver_auth.PROTOCOL_VERSION,
                group_id=body.get("group_id"))
        except (ValueError, sqlite3.IntegrityError) as exc:
            # הרשומה נכשלה אבל המשני כבר קשור — לא re-enroll שקט: מנקים את
            # הקובץ היתום ומדווחים שהשחזור הוא ניתוק מקומי על המשני.
            cred_path.unlink(missing_ok=True)
            why = str(exc)
            if isinstance(exc, sqlite3.IntegrityError):      # #2543: טקסט sqlite ליומן השרת
                log.warning("secondary enroll row failed: %s", exc)
                why = "הרישום במסד נכשל — הפרטים ביומן השרת"
            raise HTTPException(
                409, f"רישום המשני נכשל ({why}). המשני כבר קשור — נתקו אותו "
                     f"מקומית (break-glass) לפני רישום מחדש.")
        return {"ok": True, "id": node_row, "node_id": secondary_id,
                "secondary_spki": expected_spki}

    return router
