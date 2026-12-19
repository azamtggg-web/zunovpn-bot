# -*- coding: utf-8 -*-
"""Проверка сервисной логики на временной БД (без Telegram и без панели):
промокод при выдаче ключа, двусторонняя рефералка, текст статус-поста."""
import asyncio
import os
import sys
from pathlib import Path
from datetime import timedelta

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["ZUNO_DB_PATH"] = "/tmp/svc_test.db"
os.environ["REMNAWAVE_API_TOKEN"] = ""      # панель выключена — ключи «выдаются» вручную
os.environ["REMNAWAVE_BASIC_SQUAD_UUID"] = ""
os.environ["REMNAWAVE_LTE_SQUAD_UUID"] = ""
os.environ["PROMO_ENABLED"] = "1"
os.environ["REFERRAL_INVITEE_BONUS_DAYS"] = "3"
os.environ["VPN_LOCATION"] = "Стокгольм"
if os.path.exists("/tmp/svc_test.db"):
    os.unlink("/tmp/svc_test.db")

import config  # noqa: E402
import db  # noqa: E402
import service  # noqa: E402
import channel  # noqa: E402
import screens  # noqa: E402
import texts  # noqa: E402
import keyboards as kb  # noqa: E402

assert config.REFERRAL_INVITEE_BONUS_DAYS == 3 and config.PROMO_ENABLED
assert config.REFERRAL_BONUS_DAYS == 5
assert config.DEVICE_ADDON_PRICE == 49 and config.DEVICES_MAX == 5
for plan_id in ("b30", "b60", "b90"):
    assert config.plan_devices(plan_id) == config.plan_device_limit(plan_id) == 1
for plan_id in ("p30", "p60", "p90"):
    assert config.plan_devices(plan_id) == config.plan_device_limit(plan_id) == 3
assert config.plan_device_limit("p30", 5) == 5
assert config.plan_device_limit("p30", 8) == 5
assert config.plan_device_limit("trial", 4) == 1
assert not config.plan_allows_device_addons("b30") and config.plan_allows_device_addons("p30")
basic_devices_kb = kb.devices("ru", "b30")
premium_devices_kb = kb.devices("ru", "p30")
assert all(button.callback_data != f"plan:{config.DEVICE_ADDON_ID}"
           for row in basic_devices_kb.inline_keyboard for button in row)
assert any(button.callback_data == f"plan:{config.DEVICE_ADDON_ID}"
           for row in premium_devices_kb.inline_keyboard for button in row)
assert "можно докупить" not in screens.tier_screen("ru", "basic").lower()
assert "до <b>5</b>" in screens.tier_screen("ru", "premium")
db.init()
sent: list[tuple[int, str]] = []
admins: list[str] = []


async def fake_send(bot, chat_id, text, **kw):
    sent.append((chat_id, text))
    return True


async def fake_admins(bot, text, reply_markup=None):
    admins.append(text)


async def fake_deliver(bot, uid, lang, sub):
    sent.append((uid, f"KEY until {sub['expires_at']}"))


service.safe_send = fake_send
service.notify_admins = fake_admins
service.deliver_key = fake_deliver


class FakeBot:
    async def send_message(self, *a, **k):
        return None


class U:
    def __init__(self, i, name):
        self.id, self.username, self.first_name = i, name, name


async def main() -> None:
    bot = FakeBot()
    inviter, friend = 5000000001, 5000000002
    db.upsert_user(U(inviter, "inviter"))
    db.upsert_user(U(friend, "friend"), ref_by=inviter)

    # ── 1) приглашающий покупает без промокода → 30 дней, никаких бонусов
    o1 = db.create_order(inviter, "b30", 69)
    db.set_order_status(o1, "paid")
    await service.issue_key(bot, uid=inviter, plan_id="b30", order_id=o1, key_text="vless://a", key_file_id=None, admin_id=1)
    s1 = db.get_active_sub(inviter)
    d1 = round((db.parse(s1["expires_at"]) - db.utcnow()).total_seconds() / 86400)
    assert d1 == 30, d1
    assert db.get_order(o1)["status"] == "issued"
    print("1) приглашающий: 30 дней ✅, уведомлений:", [t for _, t in sent])

    # ── 2) друг покупает с промокодом +7 → друг: 30+7+3 (промо + приглашённому), пригласившему: +5
    assert db.create_promo("GIFT7", 7, 2, None, "тест")
    sent.clear(); admins.clear()
    o2 = db.create_order(friend, "b30", 69)
    db.set_order_status(o2, "paid")
    db.set_order_promo(o2, "GIFT7", 7)
    await service.issue_key(bot, uid=friend, plan_id="b30", order_id=o2, key_text="vless://b", key_file_id=None, admin_id=1)
    s2 = db.get_active_sub(friend)
    d2 = round((db.parse(s2["expires_at"]) - db.utcnow()).total_seconds() / 86400)
    assert d2 == 40, d2     # 30 + 7 промо + 3 приглашённому
    s1b = db.get_active_sub(inviter)
    d1b = round((db.parse(s1b["expires_at"]) - db.utcnow()).total_seconds() / 86400)
    assert d1b == 35, d1b   # 30 + 5 реферальных
    assert db.promo_redeemed("GIFT7", friend) and db.get_promo("GIFT7")["uses"] == 1
    assert db.kv_get(f"ref_invitee:{friend}")
    print("2) друг с промо:", d2, "дней ✅ | пригласившему стало:", d1b, "✅")
    for c, t in sent:
        print("   →", c, ":", t.replace("\n", " | "))
    assert any("Промокод GIFT7 применён" in t and "+7 дней" in t for _, t in sent)
    assert any("Вам +3 дня в подарок" in t for _, t in sent)
    assert any("начислено 5 дн. за друга" in t for _, t in sent)
    assert not admins, admins

    # ── 3) повторная выдача по тому же заказу (дубль) — промокод не начислится второй раз
    sent.clear()
    await service.issue_key(bot, uid=friend, plan_id="b30", order_id=o2, key_text="vless://b", key_file_id=None, admin_id=1)
    assert db.get_promo("GIFT7")["uses"] == 1
    assert not any("Промокод" in t for _, t in sent)
    print("3) повтор по тому же заказу: промо повторно не начислен ✅ (uses =", db.get_promo("GIFT7")["uses"], ")")

    # ── 4) вторая покупка друга: приглашённому бонус — только один раз; пригласившему — ещё +5
    sent.clear()
    o3 = db.create_order(friend, "b30", 69)
    db.set_order_status(o3, "paid")
    await service.issue_key(bot, uid=friend, plan_id="b30", order_id=o3, key_text="vless://b", key_file_id=None, admin_id=1)
    assert not any("Вам +3 дня" in t for _, t in sent), "бонус приглашённому должен быть одноразовым"
    assert any("начислено 5 дн." in t for _, t in sent)
    print("4) вторая покупка друга: +3 только один раз ✅, пригласившему снова +5 ✅")

    # ── 4a) заказ без подтверждённой оплаты не начисляет бонусы, даже если помечен issued
    unpaid_friend = 5000000012
    db.upsert_user(U(unpaid_friend, "unpaid-friend"), ref_by=inviter)
    unpaid_order = db.create_order(unpaid_friend, "b30", 69)
    db.set_order_status(unpaid_order, "issued")  # paid_at остаётся пустым
    inviter_expiry = db.get_active_sub(inviter)["expires_at"]
    sent.clear(); admins.clear()
    await service._referral_bonus(bot, unpaid_friend, unpaid_order, "b30")
    assert db.get_active_sub(unpaid_friend) is None
    assert db.get_active_sub(inviter)["expires_at"] == inviter_expiry
    assert not db.kv_get(f"ref_invitee:{unpaid_friend}")
    assert not sent and not admins
    print("4a) issued без paid_at не считается реальной покупкой — +3/+5 не начислены ✅")

    # ── 5) исчерпанный промокод не привязывается к заказу на шаге оплаты (_attach_promo) → дней ровно по тарифу
    from handlers import user as huser
    assert db.create_promo("LATE", 7, 1, None, "")
    db.promo_use("LATE", 5000000009, None)       # лимит 1 → исчерпан
    third = 5000000003
    db.upsert_user(U(third, "third"))
    o4 = db.create_order(third, "p30", 119)
    huser._attach_promo(third, o4, "LATE")
    assert db.get_order(o4)["promo_code"] is None, "исчерпанный промокод не должен попасть в заказ"
    sent.clear()
    await service.issue_key(bot, uid=third, plan_id="p30", order_id=o4, key_text="vless://c", key_file_id=None, admin_id=1)
    assert round((db.parse(db.get_active_sub(third)["expires_at"]) - db.utcnow()).total_seconds() / 86400) == 30
    assert db.get_promo("LATE")["uses"] == 1 and not any("Промокод" in t for _, t in sent)
    # а действительный — привязывается, и кнопка/экран его показывают
    assert db.create_promo("OK5", 5)
    o5 = db.create_order(third, "b60", 119)
    huser._attach_promo(third, o5, " ok 5 ")
    assert db.get_order(o5)["promo_code"] == "OK5" and db.get_order(o5)["promo_days"] == 5
    stale_addon_order = db.create_order(third, config.DEVICE_ADDON_ID, 99)
    assert huser._find_open_order_at_price(third, config.DEVICE_ADDON_ID, 49) is None
    assert db.get_order(stale_addon_order)["status"] == "expired"
    current_addon_order = db.create_order(third, config.DEVICE_ADDON_ID, 49)
    assert huser._find_open_order_at_price(third, config.DEVICE_ADDON_ID, 49)["id"] == current_addon_order
    print("5) промокоды и устаревшая цена add-on обрабатываются корректно ✅")

    # ── 6) админ-карточка заказа показывает промокод
    print("6) order_brief:", service.order_brief(db.get_order(o2)).replace("\n", " | "))
    assert "Промокод" in service.order_brief(db.get_order(o2))

    # ── 7) текст статус-поста
    txt = channel.status_text(dict(ok=True, avail=(995, 1000), outages=0, days_without_outage=12, cpu=4.52,
                                   mem_used=329 * 1024 * 1024, mem_total=3.8 * 1024 ** 3, online=3))
    print("7) статус-пост:\n" + txt)
    assert "99,5 %" in txt and "12 дней" in txt and "329,0 МБ" in txt and "Стокгольм" in txt
    assert channel.status_text(dict(ok=False)) == ""
    few = channel.status_text(dict(ok=True, avail=(10, 10), outages=0, days_without_outage=1, cpu=None, mem_total=0, online=0))
    assert "сервер на связи" in few and "Загрузка" not in few and "1 день" in few
    print("   мало замеров/нет метрик: без процентов и CPU ✅")

    # ── 8) два параллельных одинаковых payment.paid выдают один раз
    import remnawave
    duplicate_user = 5000000004
    db.upsert_user(U(duplicate_user, "duplicate"))
    duplicate_order = db.create_order(duplicate_user, "b30", 69, via="rollypay")
    old_enabled = remnawave.enabled
    remnawave.enabled = lambda: False  # изолируем тест блокировки от панели
    admins.clear()
    results = await asyncio.gather(
        service.on_payment_paid(bot, duplicate_order, "payment-1"),
        service.on_payment_paid(bot, duplicate_order, "payment-1"),
    )
    remnawave.enabled = old_enabled
    assert sum(bool(result) for result in results) == 1, results
    assert db.get_order(duplicate_order)["status"] == "paid"
    assert len(admins) == 1, admins
    print("8) параллельный дубль RollyPay: оплата обработана ровно один раз ✅")

    # ── 9) Remnawave v3: Premium получает Hysteria2 NL + DE, Basic — ни одной

    class FakePanel:
        def __init__(self):
            self.user = {
                "id": 17, "username": "tg_5000000003", "status": "ACTIVE",
                "trafficLimitBytes": 0, "trafficLimitStrategy": "NO_RESET", "hwidDeviceLimit": 3,
                "telegramId": 5000000003, "subscriptionUrl": "https://sub.dhost.cfd/tg/abc",
                "activeInternalSquads": ["old-squad", "extra-squad"],
                "vlessUuid": "11111111-2222-3333-4444-555555555555",
            }
            self.extended = []
            self.patches = []
            self.resets = 0

        async def get_user(self, name):
            assert name == self.user["username"]
            return dict(self.user)

        async def extend_user(self, user_id, days):
            self.extended.append((user_id, days))
            return {}

        async def update_user(self, user_id, fields):
            assert user_id == self.user["id"]
            self.patches.append(dict(fields))
            self.user.update(fields)
            return dict(self.user)

        async def reset_traffic(self, user_id):
            self.resets += 1
            return {}

        async def remove_user(self, user_id):
            assert user_id == self.user["id"]
            return {}

    remnawave.REMNAWAVE_URL = "https://panel.test"
    remnawave.REMNAWAVE_API_TOKEN = "test-token"
    remnawave.REMNAWAVE_BASIC_SQUAD_UUID = "basic-squad-test"
    remnawave.REMNAWAVE_LTE_SQUAD_UUID = "lte-squad-test"

    # Автовыдача после частичного сбоя: подписка уже сохранена локально, повтор не продлевает её второй раз.
    class RetryPanel:
        def __init__(self, username, uid):
            self.username, self.uid = username, uid
            self.user = None
            self.created = 0
            self.create_fields = None
            self.extended = []
            self.patches = []
            self.resets = 0

        async def get_user(self, name):
            assert name == self.username
            return dict(self.user) if self.user else None

        async def create_user(self, **fields):
            self.created += 1
            self.create_fields = dict(fields)
            self.user = {
                "id": 31, "username": fields["username"], "status": "ACTIVE",
                "telegramId": self.uid, "activeInternalSquads": fields["active_internal_squads"],
                "subscriptionUrl": "https://sub.dhost.cfd/retry-client",
            }
            # API создал пользователя, но первый ответ потерял subscriptionUrl.
            return {**self.user, "subscriptionUrl": ""}

        async def update_user(self, user_id, fields):
            assert user_id == 31
            self.patches.append(dict(fields))
            self.user.update(fields)
            return dict(self.user)

        async def extend_user(self, user_id, days):
            self.extended.append((user_id, days))

        async def reset_traffic(self, user_id):
            self.resets += 1

    retry_uid = 5000000006
    db.upsert_user(U(retry_uid, "retry"))
    retry_order = db.create_order(retry_uid, "b30", 69, via="rollypay")
    retry_panel = RetryPanel(remnawave.username_for(retry_uid), retry_uid)
    remnawave.client = lambda: retry_panel
    assert await service.on_payment_paid(bot, retry_order, "retry-payment")
    first_sub = db.get_active_sub(retry_uid)
    first_expiry = first_sub["expires_at"]
    assert db.get_order(retry_order)["status"] == "paid"
    assert first_sub["order_id"] == retry_order
    assert retry_panel.create_fields["active_internal_squads"] == [remnawave.REMNAWAVE_BASIC_SQUAD_UUID]
    # Позже приходит следующая покупка: retry старого вебхука всё равно не должен начислить дни повторно.
    later_order = db.create_order(retry_uid, "b30", 69, via="rollypay")
    assert await service.on_payment_paid(bot, later_order, "later-payment")
    later_expiry = db.get_active_sub(retry_uid)["expires_at"]
    assert later_expiry != first_expiry and db.get_order(later_order)["status"] == "issued"
    assert await service.on_payment_paid(bot, retry_order, "retry-payment")
    assert db.get_order(retry_order)["status"] == "issued"
    assert db.get_active_sub(retry_uid)["expires_at"] == later_expiry
    assert retry_panel.created == 1 and retry_panel.extended == [(31, 30)] and retry_panel.resets == 1
    assert len(retry_panel.patches) == 2
    assert all(p["activeInternalSquads"] == [remnawave.REMNAWAVE_BASIC_SQUAD_UUID]
               for p in retry_panel.patches)
    print("9) retry после частичного сбоя и следующей покупки: срок не продлён повторно ✅")

    # Premium: докупка идёт с 3 до 5, повтор после сбоя панели не начисляет слот дважды.
    class DeviceRetryPanel:
        def __init__(self, username, uid):
            self.user = {
                "id": 41, "username": username, "status": "ACTIVE", "telegramId": uid,
                "trafficLimitBytes": 0, "trafficLimitStrategy": "NO_RESET",
                "hwidDeviceLimit": 3, "activeInternalSquads": ["old-squad"],
                "subscriptionUrl": "https://sub.dhost.cfd/device-client",
            }
            self.updates = 0

        async def get_user(self, name):
            return dict(self.user)

        async def update_user(self, user_id, fields):
            self.updates += 1
            if self.updates == 1:
                raise RuntimeError("temporary panel error")
            self.user.update(fields)
            return dict(self.user)

    device_uid = 5000000007
    db.upsert_user(U(device_uid, "device-retry"))
    await service.issue_key(bot, uid=device_uid, plan_id="p30", order_id=None,
                            key_text="manual://device", key_file_id=None, admin_id=1)
    assert db.get_active_sub(device_uid)["devices"] == 3
    device_panel = DeviceRetryPanel(remnawave.username_for(device_uid), device_uid)
    remnawave.client = lambda: device_panel
    device_order = db.create_order(device_uid, config.DEVICE_ADDON_ID, 49, via="rollypay")
    assert not await service.on_payment_paid(bot, device_order, "device-payment")
    assert db.get_active_sub(device_uid)["devices"] == 4
    assert db.get_order(device_order)["status"] == "paid"
    assert await service.on_payment_paid(bot, device_order, "device-payment")
    assert db.get_active_sub(device_uid)["devices"] == 4
    assert db.get_order(device_order)["status"] == "issued"
    assert device_panel.updates == 2
    assert device_panel.user["hwidDeviceLimit"] == 4
    assert device_panel.user["activeInternalSquads"] == [remnawave.REMNAWAVE_LTE_SQUAD_UUID]

    second_device_order = db.create_order(device_uid, config.DEVICE_ADDON_ID, 49, via="rollypay")
    assert await service.on_payment_paid(bot, second_device_order, "device-payment-2")
    assert db.get_active_sub(device_uid)["devices"] == 5
    assert device_panel.user["hwidDeviceLimit"] == 5
    assert device_panel.user["activeInternalSquads"] == [remnawave.REMNAWAVE_LTE_SQUAD_UUID]
    blocked_device_order = db.create_order(device_uid, config.DEVICE_ADDON_ID, 49, via="rollypay")
    assert not await service.on_payment_paid(bot, blocked_device_order, "device-payment-3")
    assert db.get_active_sub(device_uid)["devices"] == 5
    assert db.get_order(blocked_device_order)["status"] == "rejected"

    # Backend denies stale/forged Basic add-on callbacks and leaves Basic at exactly one device.
    basic_device_uid = 5000000013
    db.upsert_user(U(basic_device_uid, "basic-device"))
    await service.issue_key(bot, uid=basic_device_uid, plan_id="b30", order_id=None,
                            key_text="manual://basic-device", key_file_id=None, admin_id=1)
    basic_device_order = db.create_order(basic_device_uid, config.DEVICE_ADDON_ID, 49, via="rollypay")
    assert not await service.on_payment_paid(bot, basic_device_order, "basic-device-payment")
    assert db.get_active_sub(basic_device_uid)["devices"] == 1
    assert db.get_order(basic_device_order)["status"] == "rejected"

    # Migrate an old Basic row that still stored >1: both SQLite and panel are corrected to 1.
    basic_legacy_uid = 5000000014
    db.upsert_user(U(basic_legacy_uid, "basic-legacy-devices"))
    db.create_or_extend_sub(basic_legacy_uid, "b30", 30, 2, None, "manual://legacy-basic", None)

    class BasicMigrationPanel:
        def __init__(self):
            self.user = {
                "id": 42, "username": remnawave.username_for(basic_legacy_uid),
                "status": "ACTIVE", "telegramId": basic_legacy_uid,
                "subscriptionUrl": "https://sub.dhost.cfd/basic-legacy",
                "activeInternalSquads": ["old-squad"], "hwidDeviceLimit": 2,
            }
            self.patches = []

        async def get_user(self, name):
            return dict(self.user)

        async def update_user(self, user_id, fields):
            self.patches.append(dict(fields))
            self.user.update(fields)
            return dict(self.user)

    basic_migration_panel = BasicMigrationPanel()
    remnawave.client = lambda: basic_migration_panel
    assert not await service.grant_device(bot, basic_legacy_uid, order_id=None, admin_id=1)
    assert db.get_active_sub(basic_legacy_uid)["devices"] == 1
    assert basic_migration_panel.user["hwidDeviceLimit"] == 1
    assert basic_migration_panel.user["activeInternalSquads"] == [remnawave.REMNAWAVE_BASIC_SQUAD_UUID]
    print("10) Basic=1, Premium 3→5; LTE retained, retries/max-limit enforced, old Basic normalized ✅")

    fake_panel = FakePanel()
    remnawave.client = lambda: fake_panel
    config.HYSTERIA2_HOST, config.HYSTERIA2_PORT, config.HYSTERIA2_SNI = "138.124.79.69", "443", "panel.test"
    config.HYSTERIA2_DE_HOST, config.HYSTERIA2_DE_PORT, config.HYSTERIA2_DE_SNI = "147.45.39.188", "443", "de.test"
    prem = 5000000003
    db.upsert_user(U(prem, "prem"))
    await service.issue_key(bot, uid=prem, plan_id="p30", order_id=None, key_text=None, key_file_id=None, admin_id=1)
    s = db.get_active_sub(prem)
    assert s["hy2_text"] == ("hysteria2://tg_5000000003:11111111-2222-3333-4444-555555555555@138.124.79.69:443/"
                             "?sni=panel.test"), s["hy2_text"]
    assert s["hy2_text_de"] == ("hysteria2://tg_5000000003:11111111-2222-3333-4444-555555555555@147.45.39.188:443/"
                                "?sni=de.test"), s["hy2_text_de"]
    assert "Hysteria2" in texts.t("ru", "key_hy2", link="x") and "Германия" in texts.t("ru", "key_hy2_de", link="x")
    assert fake_panel.extended == [(17, 30)]
    assert fake_panel.patches[-1]["hwidDeviceLimit"] == 3
    assert fake_panel.patches[-1]["trafficLimitBytes"] == 0
    assert fake_panel.patches[-1]["activeInternalSquads"] == [remnawave.REMNAWAVE_LTE_SQUAD_UUID]
    assert fake_panel.user["activeInternalSquads"] == [remnawave.REMNAWAVE_LTE_SQUAD_UUID]
    # Уже существующий Premium получает DE-ссылку при нажатии «Мой ключ»/refresh_key.
    db.set_sub_hy2_de(prem, None)
    await service.refresh_key(prem)
    assert db.row_get(db.get_active_sub(prem), "hy2_text_de") == s["hy2_text_de"]
    await service.issue_key(bot, uid=prem, plan_id="b30", order_id=None, key_text=None, key_file_id=None, admin_id=1)
    assert db.row_get(db.get_active_sub(prem), "hy2_text") is None
    assert db.row_get(db.get_active_sub(prem), "hy2_text_de") is None
    assert fake_panel.patches[-1]["hwidDeviceLimit"] == 1
    assert fake_panel.patches[-1]["trafficLimitBytes"] == 20 * config.GB
    assert fake_panel.patches[-1]["activeInternalSquads"] == [remnawave.REMNAWAVE_BASIC_SQUAD_UUID]
    assert fake_panel.user["activeInternalSquads"] == [remnawave.REMNAWAVE_BASIC_SQUAD_UUID]
    assert fake_panel.resets == 1
    assert fake_panel.extended[-1] == (17, 30)
    config.HYSTERIA2_HOST = config.HYSTERIA2_DE_HOST = ""
    assert not await service.grant_device(bot, prem, order_id=None, admin_id=1)
    assert db.get_active_sub(prem)["devices"] == 1
    assert fake_panel.patches[-1]["hwidDeviceLimit"] == 1
    print("11) Remnawave: upgrade/downgrade нормализует лимит; Basic-докупка отклонена ✅")

    # ── 12) новый Basic-клиент создаётся с точными полями API v3
    class FakeNewPanel:
        def __init__(self):
            self.created = None

        async def get_user(self, username):
            assert username == remnawave.username_for(new_uid)
            return None

        async def create_user(self, **fields):
            self.created = dict(fields)
            return {
                "id": 18, "username": fields["username"],
                "subscriptionUrl": "https://sub.dhost.cfd/new-client",
                "vlessUuid": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
            }

    new_uid = 5000000005
    db.upsert_user(U(new_uid, "new-basic"))
    new_panel = FakeNewPanel()
    remnawave.client = lambda: new_panel
    await service.issue_key(bot, uid=new_uid, plan_id="b60", order_id=None,
                            key_text=None, key_file_id=None, admin_id=1)
    new_sub = db.get_active_sub(new_uid)
    assert new_sub["key_text"] == "https://sub.dhost.cfd/new-client"
    assert new_panel.created["username"] == f"tg_{new_uid}"
    assert new_panel.created["telegram_id"] == new_uid
    assert new_panel.created["traffic_limit_bytes"] == 40 * config.GB
    assert new_panel.created["hwid_device_limit"] == 1
    assert new_panel.created["active_internal_squads"] == [remnawave.REMNAWAVE_BASIC_SQUAD_UUID]
    assert new_panel.created["description"] == f"tg:{new_uid}"
    print("12) создание Basic-пользователя и сохранение subscriptionUrl ✅")

    # ── 13) referral credit requires a real paid order; inviter needs an active paid Basic/Premium sub ──
    class ReferralPanel:
        def __init__(self):
            self.users = {}
            self.created = []
            self.patches = []
            self.next_id = 200

        def add_user(self, uid, squads):
            self.next_id += 1
            username = remnawave.username_for(uid)
            user = {
                "id": self.next_id, "username": username, "status": "ACTIVE",
                "telegramId": uid, "activeInternalSquads": list(squads),
                "subscriptionUrl": f"https://sub.test/{username}",
                "vlessUuid": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
            }
            self.users[username] = user
            return user

        async def get_user(self, username):
            user = self.users.get(username)
            return dict(user) if user else None

        async def create_user(self, **fields):
            self.created.append(dict(fields))
            self.next_id += 1
            user = {
                "id": self.next_id, "username": fields["username"], "status": "ACTIVE",
                "telegramId": fields["telegram_id"],
                "activeInternalSquads": list(fields["active_internal_squads"]),
                "subscriptionUrl": f"https://sub.test/{fields['username']}",
                "vlessUuid": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
            }
            self.users[user["username"]] = user
            return dict(user)

        async def update_user(self, user_id, fields):
            for user in self.users.values():
                if user["id"] == user_id:
                    self.patches.append(dict(fields))
                    user.update(fields)
                    return dict(user)
            raise AssertionError(f"unknown test panel user id: {user_id}")

        async def extend_user(self, user_id, days):
            raise AssertionError("referral date sync must PATCH the SQLite expiry, not extend twice")

        async def reset_traffic(self, user_id):
            raise AssertionError("referral bonus must not reset traffic")

    referral_panel = ReferralPanel()
    remnawave.client = lambda: referral_panel
    config.HYSTERIA2_HOST = config.HYSTERIA2_DE_HOST = ""
    basic_squad = remnawave.REMNAWAVE_BASIC_SQUAD_UUID
    lte_squad = remnawave.REMNAWAVE_LTE_SQUAD_UUID

    def make_sub(uid, plan_id):
        """Free/trial/legacy local row, intentionally without a paid order."""
        return db.create_or_extend_sub(uid, plan_id, 30, config.plan_devices(plan_id),
                                       None, None, None)

    def make_paid_sub(uid, plan_id):
        """Create a real paid+issued order and the matching active subscription row."""
        plan = config.PLAN_BY_ID[plan_id]
        order_id = db.create_order(uid, plan_id, plan.price)
        db.set_order_status(order_id, "paid")
        sub, already_applied = db.create_or_extend_sub_once(
            uid, plan_id, plan.days, config.plan_device_limit(plan_id), order_id, None, None
        )
        assert not already_applied and sub
        db.set_order_status(order_id, "issued")
        return sub, order_id

    async def check_referrer_bonus(referrer_uid, plan_id, existing_squads, expected_squad):
        buyer_uid = referrer_uid + 100000
        db.upsert_user(U(referrer_uid, f"referrer-{referrer_uid}"))
        db.upsert_user(U(buyer_uid, f"buyer-{buyer_uid}"), ref_by=referrer_uid)
        ref_sub, _ = make_paid_sub(referrer_uid, plan_id)
        _, buyer_order = make_paid_sub(buyer_uid, "b30")
        db.kv_set(f"ref_invitee:{buyer_uid}", "already-awarded")  # isolate inviter +5 from invitee +3
        if existing_squads is not None:
            referral_panel.add_user(referrer_uid, existing_squads)
        before = db.parse(ref_sub["expires_at"])
        creates_before, patches_before = len(referral_panel.created), len(referral_panel.patches)

        await service._referral_bonus(bot, buyer_uid, buyer_order, "b30")

        updated_sub = db.get_active_sub(referrer_uid)
        assert db.parse(updated_sub["expires_at"]) == before + timedelta(days=5)
        if existing_squads is None:
            assert len(referral_panel.created) == creates_before + 1
            assert referral_panel.created[-1]["active_internal_squads"] == [expected_squad]
        else:
            assert len(referral_panel.patches) == patches_before + 1
            assert referral_panel.patches[-1]["activeInternalSquads"] == [expected_squad]
        assert referral_panel.users[remnawave.username_for(referrer_uid)]["activeInternalSquads"] == [expected_squad]

    # A paid Basic referrer stays Basic; Premium referrers (including a missing panel user) stay LTE.
    await check_referrer_bonus(5010000101, "b30", ["old-default-squad"], basic_squad)
    await check_referrer_bonus(5010000111, "p60", ["old-default-squad"], lte_squad)
    await check_referrer_bonus(5010000141, "p30", None, lte_squad)

    # Trial provisioning remains explicitly Basic on both POST (new panel user) and PATCH (legacy user).
    trial_uid = 5010000301
    db.upsert_user(U(trial_uid, "trial-new"))
    trial_sub = make_sub(trial_uid, "trial")
    await service._panel_provision(trial_uid, trial_sub)
    assert referral_panel.created[-1]["active_internal_squads"] == [basic_squad]
    trial_patch_uid = 5010000311
    db.upsert_user(U(trial_patch_uid, "trial-existing"))
    trial_patch_sub = make_sub(trial_patch_uid, "trial")
    referral_panel.add_user(trial_patch_uid, ["old-default-squad"])
    await service._panel_provision(trial_patch_uid, trial_patch_sub)
    assert referral_panel.patches[-1]["activeInternalSquads"] == [basic_squad]
    assert referral_panel.patches[-1]["hwidDeviceLimit"] == 1

    async def check_invitee_bonus(invitee_uid, plan_id, existing_squads, expected_squad):
        inviter_uid = invitee_uid + 200000
        db.upsert_user(U(inviter_uid, f"inviter-{inviter_uid}"))  # ineligible inviter: tests invitee +3 path
        db.upsert_user(U(invitee_uid, f"invitee-{invitee_uid}"), ref_by=inviter_uid)
        sub, order_id = make_paid_sub(invitee_uid, plan_id)
        if existing_squads is not None:
            referral_panel.add_user(invitee_uid, existing_squads)
        before = db.parse(sub["expires_at"])
        creates_before, patches_before = len(referral_panel.created), len(referral_panel.patches)

        await service._referral_bonus(bot, invitee_uid, order_id, plan_id)

        updated_sub = db.get_active_sub(invitee_uid)
        assert db.parse(updated_sub["expires_at"]) == before + timedelta(days=3)
        if existing_squads is None:
            assert len(referral_panel.created) == creates_before + 1
            assert referral_panel.created[-1]["active_internal_squads"] == [expected_squad]
        else:
            assert len(referral_panel.patches) == patches_before + 1
            assert referral_panel.patches[-1]["activeInternalSquads"] == [expected_squad]
        assert referral_panel.users[remnawave.username_for(invitee_uid)]["activeInternalSquads"] == [expected_squad]

    # +3 to the invitee follows the tariff actually purchased, on create and on update.
    await check_invitee_bonus(5010000201, "b60", None, basic_squad)
    await check_invitee_bonus(5010000211, "p90", ["old-default-squad"], lte_squad)

    # Pending/unpaid purchase is not a referral event, even for a fully paid inviter.
    unpaid_referrer, unpaid_buyer = 5010000391, 5010100391
    db.upsert_user(U(unpaid_referrer, "unpaid-referrer"))
    db.upsert_user(U(unpaid_buyer, "unpaid-buyer"), ref_by=unpaid_referrer)
    paid_ref_sub, _ = make_paid_sub(unpaid_referrer, "p30")
    unpaid_order = db.create_order(unpaid_buyer, "b30", config.PLAN_BY_ID["b30"].price)
    ref_expiry_before = paid_ref_sub["expires_at"]
    creates_before, patches_before, admins_before = (
        len(referral_panel.created), len(referral_panel.patches), len(admins)
    )
    await service._referral_bonus(bot, unpaid_buyer, unpaid_order, "b30")
    assert db.get_active_sub(unpaid_referrer)["expires_at"] == ref_expiry_before
    assert db.get_active_sub(unpaid_buyer) is None
    assert not db.kv_get(f"ref_invitee:{unpaid_buyer}")
    assert len(referral_panel.created) == creates_before and len(referral_panel.patches) == patches_before
    assert len(admins) == admins_before

    # No sub, trial, legacy and free Basic rows are not active paid subscriptions: no +5, extension or panel sync.
    ineligible_cases = [(5010000401, "none"), (5010000411, "trial"),
                        (5010000421, "legacy-plan"), (5010000431, "b30")]
    for referrer_uid, state in ineligible_cases:
        buyer_uid = referrer_uid + 100000
        db.upsert_user(U(referrer_uid, f"ineligible-{state}-{referrer_uid}"))
        db.upsert_user(U(buyer_uid, f"paid-buyer-{buyer_uid}"), ref_by=referrer_uid)
        ref_sub = make_sub(referrer_uid, state) if state != "none" else None
        _, buyer_order = make_paid_sub(buyer_uid, "b30")
        db.kv_set(f"ref_invitee:{buyer_uid}", "already-awarded")
        if ref_sub:
            referral_panel.add_user(referrer_uid, ["old-default-squad"])
        before_expiry = ref_sub["expires_at"] if ref_sub else None
        creates_before, patches_before, admins_before = (
            len(referral_panel.created), len(referral_panel.patches), len(admins)
        )

        await service._referral_bonus(bot, buyer_uid, buyer_order, "b30")

        assert (db.get_active_sub(referrer_uid)["expires_at"] if ref_sub else
                db.get_active_sub(referrer_uid)) == before_expiry
        assert len(referral_panel.created) == creates_before and len(referral_panel.patches) == patches_before
        assert len(admins) == admins_before + 1  # keep the admin fallback; never create/extend the referrer
    print("13) рефералы: +5 только после paid order и активной платной подписки; trial/legacy/free — без продления ✅")

    config.HYSTERIA2_HOST, config.HYSTERIA2_DE_HOST = "138.124.79.69", "147.45.39.188"
    print("\nВСЕ ПРОВЕРКИ ПРОЙДЕНЫ")


asyncio.run(main())
