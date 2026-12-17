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
os.environ["REMNAWAVE_SQUAD_UUID"] = ""
os.environ["PROMO_ENABLED"] = "1"
os.environ["REFERRAL_BONUS_DAYS"] = "5"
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

assert config.REFERRAL_INVITEE_BONUS_DAYS == 3 and config.PROMO_ENABLED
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
    await service.issue_key(bot, uid=friend, plan_id="b30", order_id=o3, key_text="vless://b", key_file_id=None, admin_id=1)
    assert not any("Вам +3 дня" in t for _, t in sent), "бонус приглашённому должен быть одноразовым"
    assert any("начислено 5 дн." in t for _, t in sent)
    print("4) вторая покупка друга: +3 только один раз ✅, пригласившему снова +5 ✅")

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
    print("5) исчерпанный промокод отклонён на шаге оплаты, действительный — привязан ✅")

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
                "activeInternalSquads": [], "vlessUuid": "11111111-2222-3333-4444-555555555555",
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
    remnawave.REMNAWAVE_SQUAD_UUID = "11111111-2222-3333-4444-555555555555"

    # Автовыдача после частичного сбоя: подписка уже сохранена локально, повтор не продлевает её второй раз.
    class RetryPanel:
        def __init__(self, username, uid):
            self.username, self.uid = username, uid
            self.user = None
            self.created = 0
            self.extended = []
            self.patches = []
            self.resets = 0

        async def get_user(self, name):
            assert name == self.username
            return dict(self.user) if self.user else None

        async def create_user(self, **fields):
            self.created += 1
            self.user = {
                "id": 31, "username": fields["username"], "status": "ACTIVE",
                "telegramId": self.uid, "activeInternalSquads": [],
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
    print("9) retry после частичного сбоя и следующей покупки: срок не продлён повторно ✅")

    # Доп. устройство тоже не начисляется повторно, если первый запрос панели завершился ошибкой.
    class DeviceRetryPanel:
        def __init__(self, username, uid):
            self.user = {
                "id": 41, "username": username, "status": "ACTIVE", "telegramId": uid,
                "trafficLimitBytes": 20 * config.GB, "trafficLimitStrategy": "NO_RESET",
                "hwidDeviceLimit": 1, "activeInternalSquads": [remnawave.REMNAWAVE_SQUAD_UUID],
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
    await service.issue_key(bot, uid=device_uid, plan_id="b30", order_id=None,
                            key_text="manual://device", key_file_id=None, admin_id=1)
    device_order = db.create_order(device_uid, config.DEVICE_ADDON_ID, 99, via="rollypay")
    device_panel = DeviceRetryPanel(remnawave.username_for(device_uid), device_uid)
    remnawave.client = lambda: device_panel
    assert await service.on_payment_paid(bot, device_order, "device-payment")
    assert db.get_active_sub(device_uid)["devices"] == 2
    assert db.get_order(device_order)["status"] == "paid"
    assert await service.on_payment_paid(bot, device_order, "device-payment")
    assert db.get_active_sub(device_uid)["devices"] == 2
    assert db.get_order(device_order)["status"] == "issued"
    assert device_panel.updates == 2
    print("10) повтор синхронизации доп. устройства: начисление ровно один раз ✅")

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
    assert fake_panel.patches[-1]["activeInternalSquads"] == [remnawave.REMNAWAVE_SQUAD_UUID]
    # Уже существующий Premium получает DE-ссылку при нажатии «Мой ключ»/refresh_key.
    db.set_sub_hy2_de(prem, None)
    await service.refresh_key(prem)
    assert db.row_get(db.get_active_sub(prem), "hy2_text_de") == s["hy2_text_de"]
    await service.issue_key(bot, uid=prem, plan_id="b30", order_id=None, key_text=None, key_file_id=None, admin_id=1)
    assert db.row_get(db.get_active_sub(prem), "hy2_text") is None
    assert db.row_get(db.get_active_sub(prem), "hy2_text_de") is None
    assert fake_panel.patches[-1]["hwidDeviceLimit"] == 1
    assert fake_panel.patches[-1]["trafficLimitBytes"] == 20 * config.GB
    assert fake_panel.resets == 1
    assert fake_panel.extended[-1] == (17, 30)
    config.HYSTERIA2_HOST = config.HYSTERIA2_DE_HOST = ""
    await service.grant_device(bot, prem, order_id=None, admin_id=1)
    assert fake_panel.patches[-1]["hwidDeviceLimit"] == 2
    print("11) Remnawave: продление, лимиты/устройства, add-on и Hysteria2 Premium ✅")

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
    assert new_panel.created["description"] == f"tg:{new_uid}"
    print("12) создание Basic-пользователя и сохранение subscriptionUrl ✅")

    config.HYSTERIA2_HOST, config.HYSTERIA2_DE_HOST = "138.124.79.69", "147.45.39.188"
    print("\nВСЕ ПРОВЕРКИ ПРОЙДЕНЫ")


asyncio.run(main())
