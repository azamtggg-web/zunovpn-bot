# -*- coding: utf-8 -*-
"""Клиент панели Marzban (REST API): автоматическое создание/продление пользователей VPN.
Ключ клиента = ссылка подписки (subscription_url), которую понимают Hiddify, v2rayNG, v2Box, Streisand."""
import asyncio
import logging
import time

import aiohttp

from config import MARZBAN_ADMIN, MARZBAN_INBOUND, MARZBAN_PASS, MARZBAN_URL

log = logging.getLogger("marzban")


def enabled() -> bool:
    return bool(MARZBAN_URL and MARZBAN_ADMIN and MARZBAN_PASS)


def username_for(uid: int) -> str:
    return f"zuno-{uid}"


class MarzbanError(Exception):
    pass


class Marzban:
    def __init__(self, base_url: str = MARZBAN_URL, username: str = MARZBAN_ADMIN, password: str = MARZBAN_PASS):
        self.base = base_url.rstrip("/")
        self._auth = (username, password)
        self._token: str | None = None
        self._token_exp: float = 0
        self._lock = asyncio.Lock()

    async def _get_token(self, s: aiohttp.ClientSession) -> str:
        if self._token and time.time() < self._token_exp - 60:
            return self._token
        async with self._lock:
            if self._token and time.time() < self._token_exp - 60:
                return self._token
            async with s.post(f"{self.base}/api/admin/token", data={"username": self._auth[0],
                                                                     "password": self._auth[1]}) as r:
                if r.status != 200:
                    raise MarzbanError(f"login failed: HTTP {r.status} {(await r.text())[:200]}")
                self._token = (await r.json())["access_token"]
                self._token_exp = time.time() + 3600
                return self._token

    async def _req(self, s: aiohttp.ClientSession, method: str, path: str, *, json=None, params=None):
        for attempt in (1, 2):
            token = await self._get_token(s)
            async with s.request(method, f"{self.base}{path}", json=json, params=params,
                                 headers={"Authorization": f"Bearer {token}"}) as r:
                body = await r.text()
                if r.status in (200, 201):
                    return await r.json() if body else {}
                if r.status == 404:
                    return None
                if r.status == 401 and attempt == 1:  # токен протух/сброшен — перелогин один раз
                    self._token, self._token_exp = None, 0
                    continue
                raise MarzbanError(f"{method} {path}: HTTP {r.status} {body[:300]}")

    async def get_user(self, username: str) -> dict | None:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as s:
            return await self._req(s, "GET", f"/api/user/{username}")

    async def create_user(self, username: str, days: int, note: str = "",
                          data_limit_bytes: int = 0, reset_strategy: str = "no_reset") -> dict:
        expire = int(time.time()) + days * 86400
        payload = {
            "username": username,
            "status": "active",
            "expire": expire,
            "data_limit": int(data_limit_bytes),
            "data_limit_reset_strategy": reset_strategy,
            "note": note,
            "proxies": {"vless": {"flow": "xtls-rprx-vision"}},  # Vision — прячет TLS-in-TLS
            "inbounds": {"vless": [MARZBAN_INBOUND]},
        }
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as s:
            try:
                return await self._req(s, "POST", "/api/user", json=payload)
            except MarzbanError as e:
                if "422" in str(e) or "inbound" in str(e).lower():
                    # другой формат у некоторых версий панели: {tag: protocol}
                    payload["inbounds"] = {MARZBAN_INBOUND: "vless"}
                    return await self._req(s, "POST", "/api/user", json=payload)
                raise

    async def set_expire(self, username: str, expire_ts: int) -> dict | None:
        """Продлить/изменить срок пользователя (Marzban сам отключит его по истечении)."""
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as s:
            return await self._req(s, "PUT", f"/api/user/{username}", json={"expire": int(expire_ts)})

    async def set_limits(self, username: str, data_limit_bytes: int, reset_strategy: str,
                         activate: bool = False) -> dict | None:
        """Лимит трафика и период его сброса (day = каждые сутки). activate=True снимает блокировку «limited»."""
        payload = {"data_limit": int(data_limit_bytes), "data_limit_reset_strategy": reset_strategy}
        if activate:
            payload["status"] = "active"
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as s:
            return await self._req(s, "PUT", f"/api/user/{username}", json=payload)

    async def reset_usage(self, username: str) -> None:
        """Обнулить счётчик израсходованного трафика (нужно при продлении, если лимит не сбрасывается сам)."""
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as s:
            await self._req(s, "POST", f"/api/user/{username}/reset")

    async def update_user(self, username: str, data: dict) -> dict | None:
        """Частично обновить пользователя панели (например, {"proxies": {"vless": {"flow": "xtls-rprx-vision"}}})."""
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as s:
            return await self._req(s, "PUT", f"/api/user/{username}", json=data)

    async def remove_user(self, username: str) -> None:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as s:
            await self._req(s, "DELETE", f"/api/user/{username}")


_client: Marzban | None = None


def client() -> Marzban:
    global _client
    if _client is None:
        _client = Marzban()
    return _client


async def sync_expire(uid: int, expires_at_iso: str) -> bool:
    """Срок подписки в боте изменился (продление, бонус) — переносим его в панель, если пользователь там есть."""
    if not enabled():
        return False
    import db
    muser = await client().get_user(username_for(uid))
    if not muser:
        return False
    ts = int(db.parse(expires_at_iso).timestamp())
    await client().set_expire(username_for(uid), ts)
    return True
