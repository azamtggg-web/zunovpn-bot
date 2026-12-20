# -*- coding: utf-8 -*-
"""Contract tests for the Remnawave v3 HTTP client; no real panel or credentials used."""
import asyncio
import json
import unittest
from unittest.mock import patch

import remnawave


class FakeResponse:
    def __init__(self, status, body):
        self.status = status
        self._body = body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def text(self):
        return self._body


class FakeSession:
    responses = []
    requests = []

    def __init__(self, *_, **__):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    def request(self, method, url, **kwargs):
        self.requests.append((method, url, kwargs))
        status, body = self.responses.pop(0)
        return FakeResponse(status, body)


class RemnawaveClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        FakeSession.requests = []
        FakeSession.responses = []
        self.client = remnawave.Remnawave(
            "https://panel.dhost.cfd", "test-only-token"
        )
        self.patch_client = patch("remnawave.aiohttp.ClientSession", FakeSession)
        self.patch_client.start()
        self.addCleanup(self.patch_client.stop)

    async def test_get_user_uses_v3_username_lookup_and_unwraps_response(self):
        expected = {"id": 9, "username": "tg_123", "subscriptionUrl": "https://sub.dhost.cfd/x"}
        FakeSession.responses = [(200, json.dumps({"response": expected}))]

        user = await self.client.get_user("tg_123")

        self.assertEqual(user, expected)
        method, url, kwargs = FakeSession.requests[0]
        self.assertEqual(method, "GET")
        self.assertEqual(url, "https://panel.dhost.cfd/api/users/by-username/tg_123")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-only-token")

    async def test_create_user_sends_required_v3_fields(self):
        expected = {"id": 10, "username": "tg_123", "subscriptionUrl": "https://sub.dhost.cfd/a"}
        FakeSession.responses = [(201, json.dumps({"response": expected}))]

        user = await self.client.create_user(
            username="tg_123",
            expire_at="2026-12-31T12:00:00+00:00",
            traffic_limit_bytes=20 * 1024**3,
            hwid_device_limit=1,
            telegram_id=123,
            active_internal_squads=["squad-uuid-test"],
            description="tg:123",
        )

        self.assertEqual(user, expected)
        method, url, kwargs = FakeSession.requests[0]
        self.assertEqual((method, url), ("POST", "https://panel.dhost.cfd/api/users"))
        self.assertEqual(kwargs["json"], {
            "username": "tg_123",
            "status": "ACTIVE",
            "expireAt": "2026-12-31T12:00:00Z",
            "trafficLimitBytes": 20 * 1024**3,
            "trafficLimitStrategy": "NO_RESET",
            "hwidDeviceLimit": 1,
            "telegramId": 123,
            "activeInternalSquads": ["squad-uuid-test"],
            "description": "tg:123",
        })

    async def test_hwid_limit_is_required_and_never_null_zero_or_unlimited(self):
        for invalid in (None, 0, -1):
            with self.subTest(create_limit=invalid):
                with self.assertRaises(remnawave.RemnawaveError):
                    await self.client.create_user(
                        username="tg_invalid", expire_at="2026-12-31T12:00:00Z",
                        traffic_limit_bytes=0, hwid_device_limit=invalid, telegram_id=123,
                        active_internal_squads=["squad-uuid-test"],
                    )
            with self.subTest(update_limit=invalid):
                with self.assertRaises(remnawave.RemnawaveError):
                    await self.client.update_user(9, {"hwidDeviceLimit": invalid})

        with self.assertRaises(remnawave.RemnawaveError):
            await self.client.update_user(9, {"trafficLimitBytes": 0})
        self.assertEqual(FakeSession.requests, [])

    def test_plan_to_squad_mapping(self):
        for plan_id in ("b30", "b60", "b90"):
            self.assertEqual(
                remnawave.squad_uuid_for_plan(plan_id),
                remnawave.REMNAWAVE_BASIC_SQUAD_UUID,
            )
        for plan_id in ("p30", "p60", "p90"):
            self.assertEqual(
                remnawave.squad_uuid_for_plan(plan_id),
                remnawave.REMNAWAVE_LTE_SQUAD_UUID,
            )
        self.assertEqual(remnawave.squad_uuid_for_plan("trial48"), remnawave.REMNAWAVE_LTE_SQUAD_UUID)
        for plan_id in ("trial", "legacy-plan", "", None):
            self.assertEqual(
                remnawave.squad_uuid_for_plan(plan_id),
                remnawave.REMNAWAVE_BASIC_SQUAD_UUID,
            )

    async def test_extend_patch_delete_paths_and_204(self):
        FakeSession.responses = [
            (200, json.dumps({"response": {"id": 9}})),
            (200, json.dumps({"response": {"id": 9, "hwidDeviceLimit": 3}})),
            (204, ""),
        ]

        await self.client.extend_user(9, 30)
        updated = await self.client.update_user(9, {"trafficLimitBytes": 0, "hwidDeviceLimit": 3})
        result = await self.client.remove_user(9)

        self.assertEqual(updated["hwidDeviceLimit"], 3)
        self.assertEqual(result, {})
        self.assertEqual(FakeSession.requests[0][0:2], (
            "POST", "https://panel.dhost.cfd/api/users/9/actions/extend"
        ))
        self.assertEqual(FakeSession.requests[0][2]["json"], {"days": 30})
        self.assertEqual(FakeSession.requests[1][0:2], ("PATCH", "https://panel.dhost.cfd/api/users"))
        self.assertEqual(FakeSession.requests[1][2]["json"], {
            "trafficLimitBytes": 0, "hwidDeviceLimit": 3, "id": 9
        })
        self.assertEqual(FakeSession.requests[2][0:2], ("DELETE", "https://panel.dhost.cfd/api/users/9"))

    async def test_user_lookup_404_is_a_miss(self):
        FakeSession.responses = [(404, "not found")]
        self.assertIsNone(await self.client.get_user("tg_404"))


if __name__ == "__main__":
    unittest.main()
