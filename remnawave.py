# -*- coding: utf-8 -*-
"""Асинхронный клиент Remnawave API v3 (проверено по контракту 3.4.11)."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from urllib.parse import quote

import aiohttp

from config import (
    PLAN_BY_ID,
    TRIAL_PLAN_ID,
    REMNAWAVE_API_TOKEN,
    REMNAWAVE_BASIC_SQUAD_UUID,
    REMNAWAVE_LTE_SQUAD_UUID,
    REMNAWAVE_URL,
)

log = logging.getLogger("remnawave")


class RemnawaveError(RuntimeError):
    """Ошибка запроса к Remnawave API."""


def _positive_hwid_limit(value) -> int:
    """Remnawave HWID limit must always be an explicit positive integer, never null/zero/unlimited."""
    try:
        limit = int(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise RemnawaveError("hwidDeviceLimit должен быть явно задан положительным целым числом") from exc
    if limit <= 0:
        raise RemnawaveError("hwidDeviceLimit должен быть больше 0; безлимитный HWID запрещён")
    return limit


def enabled() -> bool:
    """Автовыдача включена при наличии URL, API-токена и обоих UUID сквадов."""
    return bool(REMNAWAVE_URL and REMNAWAVE_API_TOKEN
                and REMNAWAVE_BASIC_SQUAD_UUID and REMNAWAVE_LTE_SQUAD_UUID)


def squad_uuid_for_plan(plan_id: str | None) -> str:
    """Paid Premium and 48h trial → LTE; referral Basic and legacy plans → Basic."""
    normalized = str(plan_id or "").strip().lower()
    if normalized == TRIAL_PLAN_ID:
        return REMNAWAVE_LTE_SQUAD_UUID
    if normalized == "trial":
        return REMNAWAVE_BASIC_SQUAD_UUID
    plan = PLAN_BY_ID.get(normalized)
    if plan and plan.tier == "premium":
        return REMNAWAVE_LTE_SQUAD_UUID
    return REMNAWAVE_BASIC_SQUAD_UUID


def username_for(uid: int) -> str:
    """Стабильный username магазина; API v3 использует числовой id в user-scoped запросах."""
    return f"tg_{int(uid)}"


def as_utc_iso(value: str | datetime) -> str:
    """Привести дату подписки к ISO-8601 UTC, который принимает Remnawave."""
    dt = datetime.fromisoformat(value) if isinstance(value, str) else value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class Remnawave:
    def __init__(self, base_url: str = REMNAWAVE_URL, token: str = REMNAWAVE_API_TOKEN):
        self.base = (base_url or "").rstrip("/")
        self.token = (token or "").strip()

    async def _request(self, method: str, path: str, *, json_body=None, params=None,
                       allow_404: bool = False):
        if not self.base:
            raise RemnawaveError("REMNAWAVE_URL не задан")
        if not self.token:
            raise RemnawaveError("REMNAWAVE_API_TOKEN не задан")
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
        }
        timeout = aiohttp.ClientTimeout(total=25)
        url = f"{self.base}{path}"
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.request(method, url, json=json_body, params=params, headers=headers) as response:
                    body = await response.text()
                    if allow_404 and response.status == 404:
                        return None
                    if not 200 <= response.status < 300:
                        detail = body[:300].replace("\n", " ")
                        raise RemnawaveError(f"{method} {path}: HTTP {response.status} {detail}")
                    if not body:
                        return {}
                    try:
                        data = json.loads(body)
                    except json.JSONDecodeError as exc:
                        raise RemnawaveError(f"{method} {path}: ответ API не является JSON") from exc
                    # В Remnawave v3 часть ответов возвращается как {"response": {...}}.
                    return data.get("response", data) if isinstance(data, dict) else data
        except RemnawaveError:
            raise
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise RemnawaveError(f"{method} {path}: {type(exc).__name__}") from exc

    async def get_user(self, username: str) -> dict | None:
        encoded = quote(str(username), safe="")
        return await self._request("GET", f"/api/users/by-username/{encoded}", allow_404=True)

    async def create_user(self, *, username: str, expire_at: str | datetime,
                          traffic_limit_bytes: int, hwid_device_limit: int,
                          telegram_id: int, active_internal_squads: list[str],
                          description: str | None = None) -> dict:
        hwid_device_limit = _positive_hwid_limit(hwid_device_limit)
        squad_ids = [str(value).strip() for value in active_internal_squads if str(value).strip()]
        if not squad_ids:
            raise RemnawaveError("active_internal_squads должен содержать UUID сквада")
        payload = {
            "username": str(username),
            "status": "ACTIVE",
            "expireAt": as_utc_iso(expire_at),
            "trafficLimitBytes": int(traffic_limit_bytes),
            "trafficLimitStrategy": "NO_RESET",
            "hwidDeviceLimit": int(hwid_device_limit),
            "telegramId": int(telegram_id),
            "activeInternalSquads": squad_ids,
        }
        if description:
            payload["description"] = str(description)
        return await self._request("POST", "/api/users", json_body=payload)

    async def update_user(self, user_id: int, fields: dict) -> dict:
        payload = dict(fields)
        if "hwidDeviceLimit" not in payload:
            raise RemnawaveError("Каждый Remnawave update должен явно передавать hwidDeviceLimit")
        payload["hwidDeviceLimit"] = _positive_hwid_limit(payload["hwidDeviceLimit"])
        payload["id"] = int(user_id)
        return await self._request("PATCH", "/api/users", json_body=payload)

    async def extend_user(self, user_id: int, days: int) -> dict:
        days = int(days)
        if days < 1:
            raise ValueError("days must be at least 1")
        return await self._request("POST", f"/api/users/{int(user_id)}/actions/extend",
                                   json_body={"days": days})

    async def reset_traffic(self, user_id: int) -> dict:
        return await self._request("POST", f"/api/users/{int(user_id)}/actions/reset-traffic")

    async def remove_user(self, user_id: int) -> dict:
        return await self._request("DELETE", f"/api/users/{int(user_id)}")

    async def system_stats(self) -> dict:
        return await self._request("GET", "/api/system/stats")

    async def metadata(self) -> dict:
        return await self._request("GET", "/api/system/metadata")

    async def system_nodes_metrics(self) -> dict:
        return await self._request("GET", "/api/system/nodes/metrics")

    async def all_users(self, page_size: int = 1000) -> list[dict]:
        """Получить пользователей панели через offset pagination, не более 1000 за запрос."""
        page_size = max(1, min(int(page_size), 1000))
        start = 0
        result: list[dict] = []
        while True:
            page = await self._request("GET", "/api/users", params={"start": start, "size": page_size})
            if not isinstance(page, dict):
                break
            users = page.get("users") or []
            result.extend(users)
            total = int(page.get("total") or 0)
            if not users or len(users) < page_size or (total and start + len(users) >= total):
                break
            start += len(users)
        return result


_client: Remnawave | None = None


def client() -> Remnawave:
    global _client
    if _client is None:
        _client = Remnawave()
    return _client
