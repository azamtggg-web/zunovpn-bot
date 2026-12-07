# -*- coding: utf-8 -*-
"""Веб-сервер для вебхуков RollyPay (aiohttp). Работает в одном процессе с ботом."""
import hmac
import json
import logging
import time
from collections import defaultdict, deque

from aiohttp import web
from aiogram import Bot

import dashboard
import db
import legal
import payments
import service
from config import ADMIN_API_SECRET, ROLLY_ENABLED, ROLLY_TEST, WEBHOOK_HOST, WEBHOOK_PATH, WEBHOOK_PORT

log = logging.getLogger("webhook")
_runner: web.AppRunner | None = None


_web_hits: dict[str, deque] = defaultdict(deque)
_WEB_RPM = 240  # запросов в минуту на один IP (health-check Render делает ~12/мин)


@web.middleware
async def web_guard(request: web.Request, handler):
    """Защита веб-части: лимит запросов на IP и базовые security-заголовки."""
    xff = request.headers.get("X-Forwarded-For", "")
    ip = xff.split(",")[-1].strip() if xff else (request.remote or "?")
    now = time.monotonic()
    q = _web_hits[ip]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= _WEB_RPM:
        return web.Response(status=429, text="too many requests")
    q.append(now)
    resp = await handler(request)
    if isinstance(resp, web.StreamResponse) and not resp.prepared:
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.path.startswith("/legal"):
            resp.headers.setdefault("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'")
    return resp


def make_app(bot: Bot) -> web.Application:
    async def rollypay(request: web.Request) -> web.Response:
        if not ROLLY_ENABLED:
            return web.Response(status=404)
        raw = await request.read()
        ts = request.headers.get("X-Timestamp", "")
        sig = request.headers.get("X-Signature", "")
        if not payments.verify_signature(ts, raw, sig):
            log.warning("bad signature from %s", request.remote)
            return web.Response(status=401, text="bad signature")
        try:
            payload = json.loads(raw or b"{}")
        except ValueError:
            return web.Response(status=400, text="bad json")
        if not isinstance(payload, dict):
            return web.Response(status=400, text="bad json")
        event = payload.get("event_type", "")
        order_id = _order_id_from(payload)
        pay_id = payments.payment_id_of(payload)
        test = payments.is_test(payload, request.headers)
        log.info("event %s status=%s order=%s test=%s", event, payments.status_of(payload), order_id, test)
        # отвечаем быстро (RollyPay ждёт 2xx за 10 с), обработку — в фон.
        # Ориентируемся на status = последнее событие по payment_id (после paid может прийти refunded/chargeback,
        # после expired — поздний paid). Идемпотентность — в service.on_payment_* (по статусу заказа).
        if order_id is not None:
            if payments.is_paid(payload):
                if test and not (ROLLY_TEST or service.order_is_test(order_id)):
                    log.warning("sandbox payment for non-test order %s ignored", order_id)
                else:
                    service.schedule(service.on_payment_paid(bot, order_id, pay_id))
            elif payments.is_reversed(payload):
                service.schedule(service.on_payment_reversed(bot, order_id, pay_id, payments.status_of(payload)))
            elif payments.is_failed(payload):
                service.schedule(service.on_payment_failed(order_id, payments.status_of(payload)))
        return web.Response(status=200, text="ok")

    async def health(_: web.Request) -> web.Response:
        return web.Response(text="ok")

    async def legal_index(_: web.Request) -> web.Response:
        return web.Response(text=legal.index_page(), content_type="text/html", charset="utf-8")

    async def legal_doc(request: web.Request) -> web.Response:
        doc = request.match_info.get("doc", "")
        if doc not in legal.DOCS:
            return web.Response(status=404, text="not found")
        lang = request.query.get("lang", "ru")
        if lang not in ("ru", "en"):
            lang = "ru"
        html = legal.html_page(doc, lang)
        return web.Response(text=html, content_type="text/html", charset="utf-8",
                            headers={"Cache-Control": "no-cache"})

    async def admin_wipe(request: web.Request) -> web.Response:
        """Служебная операция владельца: удалить все выданные ключи и подписки (тестовые).
        Защита: заголовок X-Admin-Secret = ADMIN_API_SECRET (только если секрет задан)."""
        if not ADMIN_API_SECRET or not hmac.compare_digest(request.headers.get("X-Admin-Secret", ""), ADMIN_API_SECRET):
            return web.Response(status=404)
        res = await service.wipe_all_keys()
        return web.json_response(res)

    async def admin_order_delete(request: web.Request) -> web.Response:
        """Служебная операция владельца: удалить один заказ без выданного ключа.
        Тело: {"order_id": N}. Защита та же — X-Admin-Secret."""
        if not ADMIN_API_SECRET or not hmac.compare_digest(request.headers.get("X-Admin-Secret", ""), ADMIN_API_SECRET):
            return web.Response(status=404)
        try:
            oid = int((await request.json()).get("order_id"))
        except Exception:
            return web.json_response({"error": "order_id (int) required"}, status=400)
        try:
            row = db.delete_order(oid)
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=409)
        if not row:
            return web.json_response({"error": "order not found"}, status=404)
        return web.json_response({"deleted": oid, "user_id": row["user_id"], "plan_id": row["plan_id"],
                                  "amount": row["amount"], "status": row["status"]})

    app = web.Application(middlewares=[web_guard])
    app.router.add_post(WEBHOOK_PATH, rollypay)
    app.router.add_post("/admin/orders/delete", admin_order_delete)
    dashboard.register(app)   # живая панель владельца
    app.router.add_post("/admin/wipe", admin_wipe)
    app.router.add_get("/legal", legal_index)
    app.router.add_get("/legal/", legal_index)
    app.router.add_get("/legal/{doc}", legal_doc)
    app.router.add_get("/", health)
    app.router.add_get("/health", health)   # самопинг, чтобы контейнер в облаке не засыпал
    return app


def _order_id_from(payload: dict) -> int | None:
    """order_id мы передаём как '<brand>-<id>'; также пробуем metadata.order_id / metadata.order_ref."""
    ref = str(payload.get("order_id") or "")
    meta = payload.get("metadata") or {}
    for cand in (ref, str(meta.get("order_ref") or ""), str(meta.get("order_id") or "")):
        tail = cand.rsplit("-", 1)[-1]
        if tail.isdigit():
            return int(tail)
    return None


async def start(bot: Bot) -> None:
    global _runner
    _runner = web.AppRunner(make_app(bot))
    await _runner.setup()
    site = web.TCPSite(_runner, host=WEBHOOK_HOST, port=WEBHOOK_PORT)
    await site.start()
    log.info("webhook server on %s:%s%s", WEBHOOK_HOST, WEBHOOK_PORT, WEBHOOK_PATH)


async def stop() -> None:
    global _runner
    if _runner:
        await _runner.cleanup()
        _runner = None
