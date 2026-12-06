# -*- coding: utf-8 -*-
"""Веб-сервер для вебхуков RollyPay (aiohttp). Работает в одном процессе с ботом."""
import json
import logging

from aiohttp import web
from aiogram import Bot

import legal
import payments
import service
from config import ROLLY_ENABLED, WEBHOOK_HOST, WEBHOOK_PATH, WEBHOOK_PORT

log = logging.getLogger("webhook")
_runner: web.AppRunner | None = None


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
        event = payload.get("event_type", "")
        order_id = _order_id_from(payload)
        log.info("event %s order=%s", event, order_id)
        # отвечаем быстро (RollyPay ждёт 2xx за 10 с), обработку — в фон
        if event == "payment.paid" and order_id is not None:
            service.schedule(service.on_payment_paid(bot, order_id, payments.payment_id_of(payload)))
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

    app = web.Application()
    app.router.add_post(WEBHOOK_PATH, rollypay)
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
