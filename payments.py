# -*- coding: utf-8 -*-
"""Клиент RollyPay: создание платежа, проверка статуса, проверка подписи вебхука.
Документация: https://docs.rollypay.io"""
import hashlib
import hmac
import json
import logging
import uuid

import aiohttp

from config import ROLLY_API_KEY, ROLLY_API_URL, ROLLY_SIGNING_SECRET, ROLLY_SUCCESS_URL, ROLLY_TEST

log = logging.getLogger("rolly")


def _headers() -> dict:
    return {"X-API-Key": ROLLY_API_KEY, "X-Nonce": str(uuid.uuid4()),
            "Content-Type": "application/json"}


async def create_payment(*, amount: int, order_id: str, description: str, chat_id: int,
                         test: bool = False) -> dict | None:
    """Возвращает словарь ответа RollyPay (как минимум pay_url, payment_id) или None при ошибке.
    test=True — sandbox-платёж на той же кассе, без денег (см. /paytest)."""
    body = {
        "amount": f"{amount:.2f}",
        "payment_currency": "RUB",
        "order_id": order_id,
        "description": description,
        "customer_id": f"tg:{chat_id}",
        "metadata": {"chat_id": chat_id, "order_ref": order_id},
    }
    if ROLLY_SUCCESS_URL:   # после оплаты вернуть клиента в бота
        body["success_redirect_url"] = ROLLY_SUCCESS_URL
        body["fail_redirect_url"] = ROLLY_SUCCESS_URL
    if ROLLY_TEST or test:
        body["test"] = True
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(f"{ROLLY_API_URL}/api/v1/payments", headers=_headers(),
                              json=body, timeout=aiohttp.ClientTimeout(total=20)) as r:
                data = await r.json(content_type=None)
                if r.status >= 400:
                    log.error("create_payment HTTP %s: %s", r.status, data)
                    return None
                return data
    except Exception as e:  # noqa: BLE001
        log.exception("create_payment failed: %s", e)
        return None


async def get_payment(payment_id: str) -> dict | None:
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(f"{ROLLY_API_URL}/api/v1/payments/{payment_id}", headers=_headers(),
                             timeout=aiohttp.ClientTimeout(total=20)) as r:
                data = await r.json(content_type=None)
                if r.status >= 400:
                    log.error("get_payment HTTP %s: %s", r.status, data)
                    return None
                return data
    except Exception as e:  # noqa: BLE001
        log.exception("get_payment failed: %s", e)
        return None


def verify_signature(timestamp: str, raw_body: bytes, signature: str) -> bool:
    """X-Signature = HMAC-SHA256 hex от строки "X-Timestamp" + "." + сырое тело, ключ = signing_secret."""
    if not (ROLLY_SIGNING_SECRET and timestamp and signature):
        return False
    expected = hmac.new(ROLLY_SIGNING_SECRET.encode(), (timestamp + ".").encode() + raw_body,
                        hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip().lower())


def is_paid(payload: dict) -> bool:
    return payload.get("event_type") == "payment.paid" or payload.get("status") == "paid"


FAILED_STATUSES = ("canceled", "expired")          # деньги не получены, платёж завершён
REVERSED_STATUSES = ("refunded", "chargeback")     # деньги вернули ПОСЛЕ оплаты (поздний исход банка)


def status_of(payload: dict) -> str:
    return str(payload.get("status") or "").lower()


def is_failed(payload: dict) -> bool:
    return status_of(payload) in FAILED_STATUSES


def is_reversed(payload: dict) -> bool:
    return status_of(payload) in REVERSED_STATUSES


def is_test(payload: dict, headers=None) -> bool:
    """Sandbox-событие: поле test=true в теле или заголовок X-Test-Mode."""
    if payload.get("test"):
        return True
    return str((headers or {}).get("X-Test-Mode", "")).lower() == "true"


def payment_id_of(payload: dict) -> str | None:
    for k in ("payment_id", "id", "paymentId"):
        if payload.get(k):
            return str(payload[k])
    return None


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)
