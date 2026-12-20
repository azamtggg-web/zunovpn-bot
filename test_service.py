# -*- coding: utf-8 -*-
"""Проверка сервисной логики на временной БД и fake Remnawave:
автовыдача и subscription-ссылка, лимиты HWID/слоты, промокоды и рефералка."""
import asyncio
import os
import sys
from pathlib import Path
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["ZUNO_DB_PATH"] = "/tmp/svc_test.db"
os.environ["REMNAWAVE_URL"] = "https://panel.test"
os.environ["REMNAWAVE_API_TOKEN"] = "test-only-token"
os.environ["REMNAWAVE_BASIC_SQUAD_UUID"] = "71da428d-5a19-420a-8741-95e9e8b5c2e4"
os.environ["REMNAWAVE_LTE_SQUAD_UUID"] = "ce7b2ba1-1b84-4fb5-ae11-5110279e111c"
os.environ["REQUIRED_CHANNEL_ID"] = "-1001234567890"
os.environ["REQUIRED_CHANNEL_URL"] = "https://t.me/test_trial_channel"
os.environ["PARTNERS_USERNAME"] = "@SupporrtZonaVpn"
os.environ["PROMO_ENABLED"] = "1"
os.environ["REFERRAL_INVITEE_BONUS_DAYS"] = "3"
os.environ["VPN_LOCATION"] = "Стокгольм"
if os.path.exists("/tmp/svc_test.db"):
    os.unlink("/tmp/svc_test.db")

import config  # noqa: E402
import db  # noqa: E402
import remnawave  # noqa: E402
import service  # noqa: E402
import channel  # noqa: E402
import screens  # noqa: E402
import texts  # noqa: E402
import keyboards as kb  # noqa: E402
from handlers import user as user_handlers  # noqa: E402

assert config.REFERRAL_INVITEE_BONUS_DAYS == 3 and config.PROMO_ENABLED
assert config.REFERRAL_BONUS_DAYS == 5
assert config.DEVICE_ADDON_PRICE == 49 and config.DEVICES_MAX == 5
for plan_id in ("b30", "b60", "b90"):
    assert config.plan_devices(plan_id) == config.plan_device_limit(plan_id) == 1
for plan_id in ("p30", "p60", "p90"):
    assert config.plan_devices(plan_id) == config.plan_device_limit(plan_id) == 3
assert config.plan_device_limit("b30", 5) == 5
assert config.plan_device_limit("b30", 8) == 5
assert config.plan_device_limit("p30", 5) == 5
assert config.plan_device_limit("p30", 8) == 5
assert config.plan_device_limit("trial", 4) == 1
assert config.plan_device_limit(config.TRIAL_PLAN_ID, 5) == config.TRIAL_DEVICE_LIMIT == 1
assert config.plan_data_limit_gb("trial") == 20  # referral Basic grant remains separate from the 48-hour trial
assert config.plan_data_limit_gb(config.TRIAL_PLAN_ID) == config.TRIAL_DATA_LIMIT_GB == 3
assert config.STARS_PRICE_BY_PLAN == {"b30": 59, "b60": 99, "b90": 129, "p30": 99, "p60": 179, "p90": 249}
assert config.STARS_DEVICE_ADDON_PRICE == 39
assert not config.plan_allows_device_addons("trial") and not config.plan_allows_device_addons(config.TRIAL_PLAN_ID)
assert remnawave.squad_uuid_for_plan(config.TRIAL_PLAN_ID) == remnawave.REMNAWAVE_LTE_SQUAD_UUID
assert config.plan_allows_device_addons("b30") and config.plan_allows_device_addons("p30")
basic_devices_kb = kb.devices("ru", "b30")
premium_devices_kb = kb.devices("ru", "p30")
for devices_kb in (basic_devices_kb, premium_devices_kb):
    assert any(button.callback_data == f"plan:{config.DEVICE_ADDON_ID}"
               for row in devices_kb.inline_keyboard for button in row)
assert "49" in screens.tier_screen("ru", "basic") and "до <b>5</b>" in screens.tier_screen("ru", "basic")
assert "49" in screens.tier_screen("ru", "premium") and "до <b>5</b>" in screens.tier_screen("ru", "premium")
assert "LTE" in screens.tier_screen("ru", "premium") and "глушилок" in screens.tier_screen("ru", "premium")
db.init()
sent: list[tuple[int, str]] = []
admins: list[str] = []


async def fake_send(bot, chat_id, text, **kw):
    sent.append((chat_id, text))
    return True


async def fake_admins(bot, text, reply_markup=None):
    admins.append(text)


async def fake_deliver(bot, uid, lang, sub):
    sent.append((uid, f"SUBSCRIPTION_URL {sub['key_text']} until {sub['expires_at']}"))


service.safe_send = fake_send
service.notify_admins = fake_admins
real_deliver_key = service.deliver_key
service.deliver_key = fake_deliver


class FakeBot:
    def __init__(self):
        self.messages = []
        self.invoices = []

    async def send_message(self, chat_id, text, **kwargs):
        self.messages.append((chat_id, text, kwargs))
        return None

    async def send_invoice(self, **kwargs):
        self.invoices.append(kwargs)
        return None


class U:
    def __init__(self, i, name):
        self.id, self.username, self.first_name = i, name, name


class MemoryPanel:
    """In-memory Remnawave fake used by subscription and referral tests."""
    def __init__(self):
        self.users = {}
        self.next_id = 100
        self.created = []
        self.patches = []
        self.extended = []
        self.resets = []

    async def get_user(self, username):
        user = self.users.get(username)
        return dict(user) if user else None

    async def create_user(self, **fields):
        self.created.append(dict(fields))
        self.next_id += 1
        user = {
            "id": self.next_id,
            "username": fields["username"],
            "status": "ACTIVE",
            "expireAt": fields["expire_at"],
            "trafficLimitBytes": fields["traffic_limit_bytes"],
            "hwidDeviceLimit": fields["hwid_device_limit"],
            "telegramId": fields["telegram_id"],
            "activeInternalSquads": list(fields["active_internal_squads"]),
            "subscriptionUrl": f"https://sub.test/{fields['username']}",
            "vlessUuid": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
        }
        self.users[user["username"]] = user
        return dict(user)

    async def update_user(self, user_id, fields):
        user = next((u for u in self.users.values() if u["id"] == user_id), None)
        assert user is not None, f"unknown test panel user id: {user_id}"
        self.patches.append(dict(fields))
        user.update(fields)
        return dict(user)

    async def extend_user(self, user_id, days):
        self.extended.append((user_id, days))
        return {}

    async def reset_traffic(self, user_id):
        self.resets.append(user_id)
        return {}

    async def remove_user(self, user_id):
        for username, user in list(self.users.items()):
            if user["id"] == user_id:
                del self.users[username]
                return {}
        return {}


test_panel = MemoryPanel()
remnawave.client = lambda: test_panel
assert remnawave.enabled()


async def main() -> None:
    bot = FakeBot()

    # Channel membership is a trial-only gate; member/admin/creator and restricted+is_member are accepted.
    assert config.PARTNERS_USERNAME == "SupporrtZonaVpn"
    class MembershipProbe:
        def __init__(self, result=None, error=None):
            self.result, self.error, self.calls = result, error, []
        async def get_chat_member(self, chat_id, uid):
            self.calls.append((chat_id, uid))
            if self.error:
                raise self.error
            return self.result
    for status, is_member, expected in (("member", False, True), ("administrator", False, True),
                                        ("creator", False, True), ("restricted", True, True),
                                        ("restricted", False, False), ("left", False, False)):
        probe = MembershipProbe(SimpleNamespace(status=status, is_member=is_member))
        assert await channel.trial_membership(probe, 123) is expected
        assert probe.calls == [(config.REQUIRED_CHANNEL_ID, 123)]
    assert await channel.trial_membership(MembershipProbe(error=RuntimeError("API down")), 123) is None
    saved_channel_id = config.REQUIRED_CHANNEL_ID
    config.REQUIRED_CHANNEL_ID = ""
    assert await channel.trial_membership(MembershipProbe(), 123) is None
    config.REQUIRED_CHANNEL_ID = saved_channel_id
    plan_pay_kb = kb.plan_confirm("ru", "b30")
    plan_callbacks = {button.callback_data for row in plan_pay_kb.inline_keyboard for button in row}
    assert {"buy:b30:rub", "buy:b30:stars"}.issubset(plan_callbacks)
    slot_pay_kb = kb.plan_confirm("ru", config.DEVICE_ADDON_ID)
    slot_callbacks = {button.callback_data for row in slot_pay_kb.inline_keyboard for button in row}
    assert {f"buy:{config.DEVICE_ADDON_ID}:rub", f"buy:{config.DEVICE_ADDON_ID}:stars"}.issubset(slot_callbacks)
    partner_url = kb.partners("ru").inline_keyboard[0][0].url
    partner_parsed = urlparse(partner_url)
    partner_text = parse_qs(partner_parsed.query).get("text", [""])[0]
    assert partner_parsed.netloc == "t.me" and partner_parsed.path == "/SupporrtZonaVpn"
    assert all(field in partner_text for field in ("Ссылка на площадку", "Охваты", "Формат и условия"))
    assert "LTE" in screens.tier_screen("ru", "premium") and "глушилок" in screens.tier_screen("ru", "premium")

    # Подтверждённая оплата автоматически создаёт пользователя и отправляет именно subscriptionUrl.
    auto_uid = 5000000000
    db.upsert_user(U(auto_uid, "auto-paid"))
    auto_order = db.create_order(auto_uid, "b30", config.PLAN_BY_ID["b30"].price, via="rollypay")
    service.deliver_key = real_deliver_key
    assert await service.on_payment_paid(bot, auto_order, "auto-payment")
    auto_sub = db.get_active_sub(auto_uid)
    auto_url = f"https://sub.test/{remnawave.username_for(auto_uid)}"
    assert db.get_order(auto_order)["status"] == "issued"
    assert auto_sub["key_text"] == auto_url
    assert any(chat_id == auto_uid and auto_url in text for chat_id, text, _ in bot.messages)
    assert test_panel.created[-1]["hwid_device_limit"] == 1
    assert test_panel.created[-1]["active_internal_squads"] == [remnawave.REMNAWAVE_BASIC_SQUAD_UUID]
    service.deliver_key = fake_deliver

    # При отсутствующей конфигурации не выдаём ручной ключ; подтверждённый заказ можно автоматически повторить.
    deferred_uid = 5000000015
    db.upsert_user(U(deferred_uid, "deferred"))
    deferred_order = db.create_order(deferred_uid, "b30", config.PLAN_BY_ID["b30"].price, via="rollypay")
    old_enabled = remnawave.enabled
    remnawave.enabled = lambda: False
    assert await service.on_payment_paid(bot, deferred_order, "deferred-payment")
    assert db.get_order(deferred_order)["status"] == "paid"
    assert db.get_active_sub(deferred_uid) is None
    remnawave.enabled = old_enabled
    assert await service.on_payment_paid(bot, deferred_order, "deferred-payment")
    assert db.get_order(deferred_order)["status"] == "issued"
    assert db.get_active_sub(deferred_uid)["key_text"] == f"https://sub.test/{remnawave.username_for(deferred_uid)}"

    # Выдача Premium также автоматическая: входящий ручной key_text игнорируется, ссылка панели отправляется.
    grant_uid = 5000000008
    db.upsert_user(U(grant_uid, "admin-grant"))
    await service.issue_key(bot, uid=grant_uid, plan_id="p30", order_id=None,
                            key_text="vless://must-not-be-used", key_file_id=None, admin_id=1)
    grant_sub = db.get_active_sub(grant_uid)
    assert grant_sub["key_text"] == f"https://sub.test/{remnawave.username_for(grant_uid)}"
    assert any(uid == grant_uid and grant_sub["key_text"] in text for uid, text in sent)
    assert test_panel.created[-1]["hwid_device_limit"] == 3
    assert test_panel.created[-1]["active_internal_squads"] == [remnawave.REMNAWAVE_LTE_SQUAD_UUID]
    sent.clear(); admins.clear()

    # ── 48-hour trial: one-time LTE squad, exact 3 GiB, and one HWID; reminders use fixed expiry
    trial_uid = 5000000040
    db.upsert_user(U(trial_uid, "trial-user"))
    trial_result = await service.grant_trial(bot, trial_uid)
    trial_sub = db.get_active_sub(trial_uid)
    trial_user = db.get_user(trial_uid)
    trial_fields = test_panel.created[-1]
    assert trial_result == "issued"
    assert trial_sub["plan_id"] == config.TRIAL_PLAN_ID and trial_sub["devices"] == 1
    assert db.parse(trial_sub["expires_at"]) - db.parse(trial_sub["activated_at"]) == timedelta(hours=48)
    assert trial_user["trial_used"] == 1 and trial_user["trial_expires_at"] == trial_sub["expires_at"]
    assert not db.trial_available(trial_uid)
    assert trial_fields["traffic_limit_bytes"] == 3221225472
    assert trial_fields["hwid_device_limit"] == 1
    assert trial_fields["active_internal_squads"] == [remnawave.REMNAWAVE_LTE_SQUAD_UUID]
    assert db.prepare_trial(trial_uid, plan_id=config.TRIAL_PLAN_ID, devices=1, duration_hours=48)[1] == "used"
    trial_notice = next(text for chat_id, text, _ in reversed(bot.messages) if chat_id == trial_uid)
    assert all(part in trial_notice for part in ("2 дня", "3 ГБ", "1", "Happ", trial_sub["key_text"]))
    trial_start = db.parse(trial_sub["activated_at"])
    assert any(row["kind"] == "connected" for row in db.trial_reminders_due(trial_start + timedelta(hours=2)))
    db.mark_trial_reminder(trial_uid, "connected")
    assert any(row["kind"] == "before_end" for row in db.trial_reminders_due(trial_start + timedelta(hours=42)))
    db.mark_trial_reminder(trial_uid, "before_end")
    assert any(row["kind"] == "expired" for row in db.trial_reminders_due(trial_start + timedelta(hours=48)))
    trial_race_uid = 5000000045
    db.upsert_user(U(trial_race_uid, "trial-race"))
    race_results = await asyncio.gather(service.grant_trial(bot, trial_race_uid),
                                        service.grant_trial(bot, trial_race_uid))
    assert sorted(race_results) == ["issued", "used"]
    assert len([s for s in db._all("SELECT * FROM subs WHERE user_id=? AND plan_id=?",
                                    trial_race_uid, config.TRIAL_PLAN_ID)]) == 1

    # ── Telegram Stars: charge metadata and access application are idempotent, duplicate charges do not reissue
    stars_uid = 5000000041
    db.upsert_user(U(stars_uid, "stars-user"))
    stars_oid = db.create_order(stars_uid, "b30", config.STARS_PRICE_BY_PLAN["b30"], via="stars",
                                provider="stars", currency="XTR", order_type="plan")
    assert db.record_stars_payment(charge_id="stars-charge-1", order_id=stars_oid, user_id=stars_uid,
                                   amount=config.STARS_PRICE_BY_PLAN["b30"], order_type="plan") == "new"
    assert db.get_order(stars_oid)["provider"] == "stars"
    assert db.get_order(stars_oid)["order_type"] == "plan"
    assert db.get_order(stars_oid)["currency"] == "XTR"
    assert db.get_order(stars_oid)["telegram_payment_charge_id"] == "stars-charge-1"
    assert db.get_star_payment("stars-charge-1")["applied"] == 1
    assert await service.on_payment_paid(bot, stars_oid, "stars-charge-1")
    assert db.get_order(stars_oid)["status"] == "issued"
    assert db.has_paid_subscription(stars_uid) and not db.trial_available(stars_uid)
    assert db.record_stars_payment(charge_id="stars-charge-1", order_id=stars_oid, user_id=stars_uid,
                                   amount=config.STARS_PRICE_BY_PLAN["b30"], order_type="plan") == "duplicate"
    assert db.record_stars_payment(charge_id="stars-charge-extra", order_id=stars_oid, user_id=stars_uid,
                                   amount=config.STARS_PRICE_BY_PLAN["b30"], order_type="plan") == "extra"
    assert db.get_star_payment("stars-charge-extra")["applied"] == 0

    # Invoice shape and pre-checkout validate payload ownership, amount, type, and trial slot eligibility.
    class CallbackProbe:
        def __init__(self, uid, data):
            self.from_user = SimpleNamespace(id=uid)
            self.data = data
            self.answers = []
        async def answer(self, *args, **kwargs):
            self.answers.append((args, kwargs))

    class CheckoutProbe:
        def __init__(self, uid, payload, amount, currency="XTR"):
            self.from_user = SimpleNamespace(id=uid)
            self.invoice_payload, self.total_amount, self.currency = payload, amount, currency
            self.answers = []
        async def answer(self, **kwargs):
            self.answers.append(kwargs)

    invoice_uid = 5000000042
    db.upsert_user(U(invoice_uid, "invoice-user"))
    await user_handlers.cb_buy(CallbackProbe(invoice_uid, "buy:b30:stars"), bot)
    invoice = bot.invoices[-1]
    invoice_payload = user_handlers._parse_stars_payload(invoice["payload"])
    assert invoice["provider_token"] == "" and invoice["currency"] == "XTR"
    assert invoice["prices"][0].amount == config.STARS_PRICE_BY_PLAN["b30"]
    assert invoice_payload["user_id"] == invoice_uid and invoice_payload["order_type"] == "plan"
    checkout = CheckoutProbe(invoice_uid, invoice["payload"], config.STARS_PRICE_BY_PLAN["b30"])
    await user_handlers.pre_checkout_stars(checkout)
    assert checkout.answers == [{"ok": True}]
    wrong_amount = CheckoutProbe(invoice_uid, invoice["payload"], config.STARS_PRICE_BY_PLAN["b30"] + 1)
    await user_handlers.pre_checkout_stars(wrong_amount)
    assert wrong_amount.answers and wrong_amount.answers[0]["ok"] is False

    trial_slot_oid = db.create_order(trial_uid, config.DEVICE_ADDON_ID, config.STARS_DEVICE_ADDON_PRICE,
                                     via="stars", provider="stars", currency="XTR", order_type="slot")
    trial_slot_payload = user_handlers._make_stars_payload("slot", config.DEVICE_ADDON_ID, trial_uid,
                                                            trial_slot_oid, quantity=1)
    blocked_trial_slot = CheckoutProbe(trial_uid, trial_slot_payload, config.STARS_DEVICE_ADDON_PRICE)
    await user_handlers.pre_checkout_stars(blocked_trial_slot)
    assert blocked_trial_slot.answers and blocked_trial_slot.answers[0]["ok"] is False

    success_uid = 5000000043
    db.upsert_user(U(success_uid, "stars-success"))
    success_oid = db.create_order(success_uid, "p30", config.STARS_PRICE_BY_PLAN["p30"], via="stars",
                                  provider="stars", currency="XTR", order_type="plan")
    success_payload = user_handlers._make_stars_payload("plan", "p30", success_uid, success_oid)
    class SuccessfulMessageProbe:
        def __init__(self):
            self.from_user = SimpleNamespace(id=success_uid)
            self.successful_payment = SimpleNamespace(
                invoice_payload=success_payload, total_amount=config.STARS_PRICE_BY_PLAN["p30"],
                currency="XTR", telegram_payment_charge_id="stars-handler-charge",
            )
            self.replies = []
        async def answer(self, text, **kwargs):
            self.replies.append(text)
    successful_message = SuccessfulMessageProbe()
    await user_handlers.successful_payment_stars(successful_message, bot)
    await asyncio.sleep(0.05)  # let the shared issuance task complete
    assert successful_message.replies
    assert db.get_order(success_oid)["status"] == "issued"
    assert db.get_order(success_oid)["provider"] == "stars"
    assert db.get_order(success_oid)["telegram_payment_charge_id"] == "stars-handler-charge"

    deleted_history_uid = 5000000044
    db.upsert_user(U(deleted_history_uid, "paid-history"))
    history_oid = db.create_order(deleted_history_uid, "b30", 59, via="rollypay", provider="rollypay")
    db.set_order_status(history_oid, "paid")
    assert db.delete_order(history_oid)
    assert db.has_paid_subscription(deleted_history_uid) and not db.trial_available(deleted_history_uid)

    inviter, friend = 5000000001, 5000000002
    db.upsert_user(U(inviter, "inviter"))
    db.upsert_user(U(friend, "friend"), ref_by=inviter)  # purchase path; signup bonus is tested separately below

    # ── 1) приглашающий покупает без промокода → 30 дней, никаких бонусов
    o1 = db.create_order(inviter, "b30", 69)
    db.set_order_status(o1, "paid")
    await service.issue_key(bot, uid=inviter, plan_id="b30", order_id=o1, key_text="vless://a", key_file_id=None, admin_id=1)
    s1 = db.get_active_sub(inviter)
    d1 = round((db.parse(s1["expires_at"]) - db.utcnow()).total_seconds() / 86400)
    assert d1 == 30, d1
    assert db.get_order(o1)["status"] == "issued"
    print("1) приглашающий: 30 дней ✅, уведомлений:", [t for _, t in sent])

    # ── 2) друг покупает с промокодом +7 → другу: 30+7+3 (промо + бонус к первой покупке)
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
    assert d1b == 30, d1b   # покупка друга больше не начисляет пригласившему повторные +5
    assert db.promo_redeemed("GIFT7", friend) and db.get_promo("GIFT7")["uses"] == 1
    assert db.kv_get(f"ref_invitee:{friend}")
    print("2) друг с промо и +3 к первой покупке:", d2, "дней ✅ | у пригласившего без изменений:", d1b, "✅")
    for c, t in sent:
        print("   →", c, ":", t.replace("\n", " | "))
    assert any("Промокод GIFT7 применён" in t and "+7 дней" in t for _, t in sent)
    assert any("Вам +3 дня в подарок" in t for _, t in sent)
    assert not any("начислено 5 дн. за друга" in t for _, t in sent)
    assert not admins, admins

    # ── 3) повторная выдача по тому же заказу (дубль) — промокод не начислится второй раз
    sent.clear()
    await service.issue_key(bot, uid=friend, plan_id="b30", order_id=o2, key_text="vless://b", key_file_id=None, admin_id=1)
    assert db.get_promo("GIFT7")["uses"] == 1
    assert not any("Промокод" in t for _, t in sent)
    print("3) повтор по тому же заказу: промо повторно не начислен ✅ (uses =", db.get_promo("GIFT7")["uses"], ")")

    # ── 4) вторая покупка друга: +3 только один раз; пригласившему покупка бонуса не начисляет
    sent.clear()
    o3 = db.create_order(friend, "b30", 69)
    db.set_order_status(o3, "paid")
    await service.issue_key(bot, uid=friend, plan_id="b30", order_id=o3, key_text="vless://b", key_file_id=None, admin_id=1)
    assert not any("Вам +3 дня" in t for _, t in sent), "бонус приглашённому должен быть одноразовым"
    assert not any("начислено 5 дн." in t for _, t in sent)
    assert db.get_active_sub(inviter)["expires_at"] == s1b["expires_at"]
    print("4) вторая покупка друга: +3 только один раз ✅, повторных +5 нет ✅")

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
    print("4a) issued без paid_at не считается реальной покупкой — +3 не начислены ✅")

    # ── 5) исчерпанный промокод не привязывается к заказу на шаге оплаты (_attach_promo) → дней ровно по тарифу
    from handlers import user as huser

    # Support copies must carry the inline action so an admin can start the existing reply FSM.
    support_admin, support_uid = 5010000981, 5010000982
    old_admin_ids = set(config.ADMIN_IDS)
    config.ADMIN_IDS.clear()
    config.ADMIN_IDS.add(support_admin)
    db.upsert_user(U(support_uid, "support-client"))

    class IdleState:
        async def get_state(self):
            return None

    class SupportMessage:
        def __init__(self):
            self.from_user = U(support_uid, "support-client")
            self.text = "Проверьте, пожалуйста, подключение"
            self.copy_options = None

        async def answer(self, *args, **kwargs):
            return None

        async def copy_to(self, chat_id, **kwargs):
            self.copy_options = (chat_id, kwargs)

    try:
        support_msg = SupportMessage()
        await huser.msg_any(support_msg, bot, IdleState())
        assert support_msg.copy_options and support_msg.copy_options[0] == support_admin
        support_markup = support_msg.copy_options[1].get("reply_markup")
        assert support_markup.inline_keyboard[0][0].callback_data == f"sup:{support_uid}"
    finally:
        config.ADMIN_IDS.clear()
        config.ADMIN_IDS.update(old_admin_ids)
    print("4b) сообщение в поддержку админам копируется с inline-кнопкой «Ответить» ✅")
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

    # ── 8) два параллельных одинаковых payment.paid запускают автовыдачу ровно один раз
    duplicate_user = 5000000004
    db.upsert_user(U(duplicate_user, "duplicate"))
    duplicate_order = db.create_order(duplicate_user, "b30", 69, via="rollypay")
    admins.clear(); sent.clear()
    results = await asyncio.gather(
        service.on_payment_paid(bot, duplicate_order, "payment-1"),
        service.on_payment_paid(bot, duplicate_order, "payment-1"),
    )
    assert sum(bool(result) for result in results) == 1, results
    assert db.get_order(duplicate_order)["status"] == "issued"
    assert any(uid == duplicate_user and f"https://sub.test/tg_{duplicate_user}" in text for uid, text in sent)
    assert len(admins) == 1, admins
    print("8) параллельный дубль RollyPay: панель и ссылка выданы ровно один раз ✅")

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
    assert retry_panel.create_fields["hwid_device_limit"] == 1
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
    assert all(p["hwidDeviceLimit"] == 1 for p in retry_panel.patches)
    assert all(p["activeInternalSquads"] == [remnawave.REMNAWAVE_BASIC_SQUAD_UUID]
               for p in retry_panel.patches)
    print("9) retry после частичного сбоя и следующей покупки: срок не продлён повторно ✅")

    # Premium: add-ons move 3→5; a panel failure keeps the paid order retryable without double-crediting a slot.
    class DeviceRetryPanel:
        def __init__(self, username, uid):
            self.user = {
                "id": 41, "username": username, "status": "ACTIVE", "telegramId": uid,
                "trafficLimitBytes": 0, "trafficLimitStrategy": "NO_RESET",
                "hwidDeviceLimit": 3, "activeInternalSquads": ["old-squad"],
                "subscriptionUrl": "https://sub.dhost.cfd/device-client",
            }
            self.updates = []

        async def get_user(self, name):
            return dict(self.user)

        async def update_user(self, user_id, fields):
            self.updates.append(dict(fields))
            if len(self.updates) == 1:
                raise RuntimeError("temporary panel error")
            self.user.update(fields)
            return dict(self.user)

    device_uid = 5000000007
    db.upsert_user(U(device_uid, "device-retry"))
    remnawave.client = lambda: test_panel
    await service.issue_key(bot, uid=device_uid, plan_id="p30", order_id=None,
                            key_text="manual://device", key_file_id=None, admin_id=1)
    assert db.get_active_sub(device_uid)["devices"] == 3
    device_panel = DeviceRetryPanel(remnawave.username_for(device_uid), device_uid)
    remnawave.client = lambda: device_panel
    device_order = db.create_order(device_uid, config.DEVICE_ADDON_ID, 49, via="rollypay")
    assert not await service.on_payment_paid(bot, device_order, "device-payment")
    assert db.get_active_sub(device_uid)["devices"] == 4
    assert db.get_order(device_order)["status"] == "paid"
    assert device_panel.updates[0]["hwidDeviceLimit"] == 4
    assert await service.on_payment_paid(bot, device_order, "device-payment")
    assert db.get_active_sub(device_uid)["devices"] == 4
    assert db.get_order(device_order)["status"] == "issued"
    assert len(device_panel.updates) == 2
    assert device_panel.updates[-1]["hwidDeviceLimit"] == 4
    assert device_panel.user["hwidDeviceLimit"] == 4
    assert device_panel.user["activeInternalSquads"] == [remnawave.REMNAWAVE_LTE_SQUAD_UUID]

    second_device_order = db.create_order(device_uid, config.DEVICE_ADDON_ID, 49, via="rollypay")
    assert await service.on_payment_paid(bot, second_device_order, "device-payment-2")
    assert db.get_active_sub(device_uid)["devices"] == 5
    assert device_panel.updates[-1]["hwidDeviceLimit"] == 5
    assert device_panel.user["hwidDeviceLimit"] == 5
    assert device_panel.user["activeInternalSquads"] == [remnawave.REMNAWAVE_LTE_SQUAD_UUID]
    blocked_device_order = db.create_order(device_uid, config.DEVICE_ADDON_ID, 49, via="rollypay")
    assert not await service.on_payment_paid(bot, blocked_device_order, "device-payment-3")
    assert db.get_active_sub(device_uid)["devices"] == 5
    assert db.get_order(blocked_device_order)["status"] == "rejected"

    # Basic also supports +1 purchases up to five, and every update retains the Basic squad.
    basic_device_uid = 5000000013
    db.upsert_user(U(basic_device_uid, "basic-device"))
    remnawave.client = lambda: test_panel
    await service.issue_key(bot, uid=basic_device_uid, plan_id="b30", order_id=None,
                            key_text=None, key_file_id=None, admin_id=1)

    class BasicDevicePanel:
        def __init__(self, uid):
            self.user = {
                "id": 43, "username": remnawave.username_for(uid), "status": "ACTIVE", "telegramId": uid,
                "trafficLimitBytes": 20 * config.GB, "trafficLimitStrategy": "NO_RESET",
                "hwidDeviceLimit": 1, "activeInternalSquads": [remnawave.REMNAWAVE_BASIC_SQUAD_UUID],
                "subscriptionUrl": f"https://sub.dhost.cfd/{remnawave.username_for(uid)}",
            }
            self.updates = []

        async def get_user(self, name):
            return dict(self.user)

        async def update_user(self, user_id, fields):
            self.updates.append(dict(fields))
            self.user.update(fields)
            return dict(self.user)

    basic_panel = BasicDevicePanel(basic_device_uid)
    remnawave.client = lambda: basic_panel
    for expected_limit in range(2, config.DEVICES_MAX + 1):
        addon_order = db.create_order(basic_device_uid, config.DEVICE_ADDON_ID, 49, via="rollypay")
        if expected_limit == 2:
            # Without panel config the paid slot is pending, then the retry syncs it once configured.
            old_enabled = remnawave.enabled
            remnawave.enabled = lambda: False
            assert not await service.on_payment_paid(bot, addon_order, "basic-device-pending")
            assert db.get_active_sub(basic_device_uid)["devices"] == expected_limit
            assert db.get_order(addon_order)["status"] == "paid"
            remnawave.enabled = old_enabled
        assert await service.on_payment_paid(bot, addon_order, f"basic-device-payment-{expected_limit}")
        assert db.get_active_sub(basic_device_uid)["devices"] == expected_limit
        assert db.get_order(addon_order)["status"] == "issued"
        assert basic_panel.updates[-1]["hwidDeviceLimit"] == expected_limit
        assert basic_panel.user["hwidDeviceLimit"] == expected_limit
        assert basic_panel.user["activeInternalSquads"] == [remnawave.REMNAWAVE_BASIC_SQUAD_UUID]
    blocked_basic_order = db.create_order(basic_device_uid, config.DEVICE_ADDON_ID, 49, via="rollypay")
    assert not await service.on_payment_paid(bot, blocked_basic_order, "basic-device-max")
    assert db.get_active_sub(basic_device_uid)["devices"] == config.DEVICES_MAX
    assert db.get_order(blocked_basic_order)["status"] == "rejected"

    # Basic→Premium upgrade carries the existing slot count forward (capped at five) and switches to LTE.
    upgrade_uid = 5000000016
    db.upsert_user(U(upgrade_uid, "upgrade-basic-premium"))
    remnawave.client = lambda: test_panel
    await service.issue_key(bot, uid=upgrade_uid, plan_id="b30", order_id=None,
                            key_text=None, key_file_id=None, admin_id=1)
    db.set_active_sub_devices(upgrade_uid, 2)  # one paid Basic add-on slot
    upgrade_order = db.create_order(upgrade_uid, "p30", config.PLAN_BY_ID["p30"].price)
    db.set_order_status(upgrade_order, "paid")
    await service.issue_key(bot, uid=upgrade_uid, plan_id="p30", order_id=upgrade_order,
                            key_text=None, key_file_id=None, admin_id=1)
    upgrade_sub = db.get_active_sub(upgrade_uid)
    upgrade_panel_user = test_panel.users[remnawave.username_for(upgrade_uid)]
    assert upgrade_sub["devices"] == 4
    assert db.get_order(upgrade_order)["status"] == "issued"
    assert upgrade_panel_user["hwidDeviceLimit"] == 4
    assert test_panel.patches[-1]["hwidDeviceLimit"] == 4
    assert upgrade_panel_user["activeInternalSquads"] == [remnawave.REMNAWAVE_LTE_SQUAD_UUID]
    assert test_panel.patches[-1]["activeInternalSquads"] == [remnawave.REMNAWAVE_LTE_SQUAD_UUID]

    # A truly unknown legacy plan normalizes safely to Basic=1; a Basic row with paid slots is preserved.
    basic_legacy_uid = 5000000014
    db.upsert_user(U(basic_legacy_uid, "unknown-legacy-devices"))
    db.create_or_extend_sub(basic_legacy_uid, "legacy-plan", 30, 2, None, "manual://legacy-basic", None)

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
    print("10) Basic=1→5, Premium=3→5; оба сквада сохранены, повтор/max-limit и legacy проходят ✅")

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
    basic_addon_order = db.create_order(prem, config.DEVICE_ADDON_ID, 49, via="rollypay")
    assert await service.on_payment_paid(bot, basic_addon_order, "basic-after-downgrade")
    assert db.get_active_sub(prem)["devices"] == 2
    assert db.get_order(basic_addon_order)["status"] == "issued"
    assert fake_panel.patches[-1]["hwidDeviceLimit"] == 2
    assert fake_panel.patches[-1]["activeInternalSquads"] == [remnawave.REMNAWAVE_BASIC_SQUAD_UUID]
    assert fake_panel.user["hwidDeviceLimit"] == 2
    assert fake_panel.user["activeInternalSquads"] == [remnawave.REMNAWAVE_BASIC_SQUAD_UUID]
    assert all(int(p["hwidDeviceLimit"]) > 0 for p in fake_panel.patches)
    print("11) Remnawave: extension/upgrade/downgrade + Basic add-on передают HWID и сохраняют сквад ✅")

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
    assert any(uid == new_uid and new_sub["key_text"] in text for uid, text in sent)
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
                "hwidDeviceLimit": fields["hwid_device_limit"],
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

    # Contest ranking counts only unique new registrations in the inclusive-start/exclusive-end window.
    contest_start_dt = db.utcnow() + timedelta(days=100)
    contest_start = db.iso(contest_start_dt)
    contest_end = db.iso(contest_start_dt + timedelta(days=1))
    contest_referrers = [5020000001, 5020000002, 5020000003]
    for uid in contest_referrers:
        db.upsert_user(U(uid, f"contest-{uid}"))
    registration_index = 1
    for referrer_uid, number in zip(contest_referrers, (3, 2, 1)):
        for index in range(number):
            invited_uid = referrer_uid * 10 + index
            db.upsert_user(U(invited_uid, f"contest-invite-{referrer_uid}-{index}"), ref_by=referrer_uid)
            db._q("UPDATE users SET created_at=? WHERE id=?",
                  db.iso(contest_start_dt + timedelta(seconds=registration_index)), invited_uid)
            registration_index += 1
    contest_board = db.referral_leaderboard(contest_start, contest_end, 3)
    assert [int(row["user_id"]) for row in contest_board] == contest_referrers, [dict(row) for row in contest_board]
    assert [int(row["referral_count"]) for row in contest_board] == [3, 2, 1]
    assert db.count_referrals_between(contest_referrers[0], contest_start, contest_end) == 3

    # Contest prizes upgrade active users to Premium, add 90 days, and retain any paid extra device slots.
    async def check_contest_prize(uid, plan_id, existing_squads, expected_squad, stored_devices):
        db.upsert_user(U(uid, f"contest-winner-{uid}"))
        sub, _ = make_paid_sub(uid, plan_id)
        db.set_active_sub_devices(uid, stored_devices)
        before = db.parse(sub["expires_at"])
        expected_hwid = config.plan_device_limit(
            config.REFERRAL_CONTEST_PRIZE_PLAN_ID,
            max(stored_devices, config.REFERRAL_CONTEST_PRIZE_DEVICES),
        )
        if existing_squads is not None:
            referral_panel.add_user(uid, existing_squads)
        creates_before, patches_before = len(referral_panel.created), len(referral_panel.patches)
        assert await service.award_referral_contest_prize(bot, uid, "contest-test-2026")
        updated = db.get_active_sub(uid)
        assert db.parse(updated["expires_at"]) == before + timedelta(days=90)
        assert updated["plan_id"] == config.REFERRAL_CONTEST_PRIZE_PLAN_ID
        assert updated["devices"] == expected_hwid
        if existing_squads is None:
            assert len(referral_panel.created) == creates_before + 1
            assert referral_panel.created[-1]["active_internal_squads"] == [expected_squad]
            assert referral_panel.created[-1]["hwid_device_limit"] == expected_hwid
        else:
            assert len(referral_panel.patches) == patches_before + 1
            assert referral_panel.patches[-1]["activeInternalSquads"] == [expected_squad]
            assert referral_panel.patches[-1]["hwidDeviceLimit"] == expected_hwid
        assert not await service.award_referral_contest_prize(bot, uid, "contest-test-2026")
        assert db.get_active_sub(uid)["expires_at"] == updated["expires_at"]

    await check_contest_prize(5020000101, "b30", ["old-squad"], lte_squad, 4)
    await check_contest_prize(5020000102, "b60", None, lte_squad, 1)
    await check_contest_prize(5020000104, "p60", None, lte_squad, 5)

    no_sub_winner = 5020000103
    db.upsert_user(U(no_sub_winner, "contest-winner-no-sub"))
    contest_created_before = len(referral_panel.created)
    assert await service.award_referral_contest_prize(bot, no_sub_winner, "contest-test-no-sub")
    contest_premium = db.get_active_sub(no_sub_winner)
    assert contest_premium["plan_id"] == config.REFERRAL_CONTEST_PRIZE_PLAN_ID
    assert contest_premium["devices"] == config.REFERRAL_CONTEST_PRIZE_DEVICES
    assert contest_premium["key_text"] == f"https://sub.test/{remnawave.username_for(no_sub_winner)}"
    assert len(referral_panel.created) == contest_created_before + 1
    assert referral_panel.created[-1]["active_internal_squads"] == [lte_squad]
    assert referral_panel.created[-1]["hwid_device_limit"] == 3
    assert not await service.award_referral_contest_prize(bot, no_sub_winner, "contest-test-no-sub")

    # Admin launch/status/finish flow runs for the configured contest period and grants top-3 prizes once.
    from handlers import admin as hadmin

    class AdminCommandMessage:
        def __init__(self, text):
            self.text = text
            self.answers = []

        async def answer(self, text, **kwargs):
            self.answers.append(text)
            return None

    start_message = AdminCommandMessage("/refcontest start")
    await hadmin.cmd_refcontest(start_message, bot)
    contest_state = db.get_referral_contest()
    assert contest_state["status"] == "active"
    assert db.parse(contest_state["end_at"]) - db.parse(contest_state["start_at"]) == timedelta(days=config.REFERRAL_CONTEST_DAYS)
    admin_winner_1, admin_winner_2 = 5020000201, 5020000202
    db.upsert_user(U(admin_winner_1, "admin-contest-winner-1"))
    db.upsert_user(U(admin_winner_2, "admin-contest-winner-2"))
    registration_index = 1
    for index in range(2):
        invited_uid = admin_winner_1 * 10 + index
        db.upsert_user(U(invited_uid, f"admin-contest-invite-1-{index}"), ref_by=admin_winner_1)
        db._q("UPDATE users SET created_at=? WHERE id=?",
              db.iso(db.parse(contest_state["start_at"]) + timedelta(seconds=registration_index)), invited_uid)
        registration_index += 1
    invited_uid = admin_winner_2 * 10
    db.upsert_user(U(invited_uid, "admin-contest-invite-2"), ref_by=admin_winner_2)
    db._q("UPDATE users SET created_at=? WHERE id=?",
          db.iso(db.parse(contest_state["start_at"]) + timedelta(seconds=registration_index)), invited_uid)
    status_message = AdminCommandMessage("/refcontest status")
    real_utcnow = db.utcnow
    db.utcnow = lambda: db.parse(contest_state["start_at"]) + timedelta(seconds=10)
    try:
        await hadmin.cmd_refcontest(status_message, bot)
    finally:
        db.utcnow = real_utcnow
    assert "Текущий топ" in status_message.answers[-1], status_message.answers[-1]
    db.utcnow = lambda: db.parse(contest_state["end_at"]) + timedelta(seconds=1)
    try:
        finish_message = AdminCommandMessage("/refcontest finish")
        await hadmin.cmd_refcontest(finish_message, bot)
    finally:
        db.utcnow = real_utcnow
    assert db.get_referral_contest()["status"] == "finished"
    assert db.get_active_sub(admin_winner_1) is not None, finish_message.answers[-1]
    assert db.get_active_sub(admin_winner_2) is not None, finish_message.answers[-1]
    assert db.get_active_sub(admin_winner_1)["plan_id"] == "p90"
    assert db.get_active_sub(admin_winner_2)["plan_id"] == "p90"
    assert db.get_active_sub(admin_winner_1)["devices"] == 3
    assert db.get_active_sub(admin_winner_2)["devices"] == 3
    repeat_finish = AdminCommandMessage("/refcontest finish")
    await hadmin.cmd_refcontest(repeat_finish, bot)
    assert "уже завершён" in repeat_finish.answers[-1]
    print("12a) конкурс: рейтинг, 11 дней, топ-3 получили Premium на 90 дней однократно ✅")

    async def check_signup_bonus_existing(referrer_uid, plan_id, existing_squads, expected_squad, stored_devices):
        invited_uid = referrer_uid + 100000
        assert db.upsert_user(U(referrer_uid, f"referrer-{referrer_uid}"))
        assert db.upsert_user(U(invited_uid, f"new-invitee-{invited_uid}"), ref_by=referrer_uid)
        ref_sub, _ = make_paid_sub(referrer_uid, plan_id)
        db.set_active_sub_devices(referrer_uid, stored_devices)
        before = db.parse(ref_sub["expires_at"])
        expected_hwid = config.plan_device_limit(plan_id, stored_devices)
        if existing_squads is not None:
            referral_panel.add_user(referrer_uid, existing_squads)
        creates_before, patches_before, sent_before = (
            len(referral_panel.created), len(referral_panel.patches), len(sent)
        )

        assert await service.award_referral_signup_bonus(bot, invited_uid, referrer_uid)

        updated_sub = db.get_active_sub(referrer_uid)
        assert db.parse(updated_sub["expires_at"]) == before + timedelta(days=5)
        assert updated_sub["plan_id"] == plan_id and updated_sub["devices"] == expected_hwid
        if existing_squads is None:
            assert len(referral_panel.created) == creates_before + 1
            assert referral_panel.created[-1]["active_internal_squads"] == [expected_squad]
            assert referral_panel.created[-1]["hwid_device_limit"] == expected_hwid > 0
        else:
            assert len(referral_panel.patches) == patches_before + 1
            assert referral_panel.patches[-1]["activeInternalSquads"] == [expected_squad]
            assert referral_panel.patches[-1]["hwidDeviceLimit"] == expected_hwid > 0
        panel_user = referral_panel.users[remnawave.username_for(referrer_uid)]
        assert panel_user["activeInternalSquads"] == [expected_squad]
        assert panel_user["hwidDeviceLimit"] == expected_hwid
        messages = [text for chat_id, text in sent[sent_before:] if chat_id == referrer_uid]
        assert messages and f"https://sub.test/{remnawave.username_for(referrer_uid)}" in messages[-1]

        # The same invitee cannot award another five days, even if the handler is retried.
        assert not await service.award_referral_signup_bonus(bot, invited_uid, referrer_uid)
        assert db.get_active_sub(referrer_uid)["expires_at"] == updated_sub["expires_at"]
        assert len(referral_panel.created) == creates_before + (existing_squads is None)
        assert len(referral_panel.patches) == patches_before + (existing_squads is not None)

    # Signup-time bonus preserves Basic/Premium and paid HWID add-ons; if the panel user is missing,
    # provisioning creates it in the correct squad with the current expiry/device count.
    await check_signup_bonus_existing(5010000101, "b30", ["old-default-squad"], basic_squad, stored_devices=4)
    await check_signup_bonus_existing(5010000111, "p60", None, lte_squad, stored_devices=5)

    # No active subscription: create a five-day Basic row (even if only an expired row existed),
    # set the Basic squad + HWID=1, and send the ready subscription URL.
    no_sub_inviter, no_sub_invitee = 5010000141, 5010100141
    assert db.upsert_user(U(no_sub_inviter, "signup-no-active"))
    assert db.upsert_user(U(no_sub_invitee, "signup-new-friend"), ref_by=no_sub_inviter)
    assert db.create_or_extend_sub(no_sub_inviter, "legacy-plan", -2, 1, None, None, None) is None
    creates_before, patches_before, sent_before = len(referral_panel.created), len(referral_panel.patches), len(sent)
    assert await service.award_referral_signup_bonus(bot, no_sub_invitee, no_sub_inviter)
    new_basic = db.get_active_sub(no_sub_inviter)
    assert new_basic and new_basic["plan_id"] == "trial" and new_basic["devices"] == 1
    remaining = db.parse(new_basic["expires_at"]) - db.utcnow()
    assert timedelta(days=4, hours=23) < remaining <= timedelta(days=5)
    assert new_basic["order_id"] is None and new_basic["key_text"] == f"https://sub.test/{remnawave.username_for(no_sub_inviter)}"
    assert len(referral_panel.created) == creates_before + 1 and len(referral_panel.patches) == patches_before
    assert referral_panel.created[-1]["active_internal_squads"] == [basic_squad]
    assert referral_panel.created[-1]["hwid_device_limit"] == 1
    assert referral_panel.created[-1]["traffic_limit_bytes"] == 20 * config.GB
    assert referral_panel.users[remnawave.username_for(no_sub_inviter)]["activeInternalSquads"] == [basic_squad]
    assert referral_panel.users[remnawave.username_for(no_sub_inviter)]["hwidDeviceLimit"] == 1
    assert db.get_latest_sub(no_sub_inviter)["active"] == 1
    messages = [text for chat_id, text in sent[sent_before:] if chat_id == no_sub_inviter]
    assert messages and "https://sub.test/tg_5010000141" in messages[-1]
    assert "Basic" in messages[-1]
    assert not await service.award_referral_signup_bonus(bot, no_sub_invitee, no_sub_inviter)
    assert db.get_active_sub(no_sub_inviter)["expires_at"] == new_basic["expires_at"]
    assert len(referral_panel.created) == creates_before + 1

    # Registration must be first-time, reject self-referral, and never replace the original inviter.
    self_uid, first_inviter, later_inviter, first_invitee = 5010000151, 5010000152, 5010000153, 5010000154
    assert db.upsert_user(U(self_uid, "self-referrer"), ref_by=self_uid)
    assert db.get_user(self_uid)["ref_by"] is None
    assert not await service.award_referral_signup_bonus(bot, self_uid, self_uid)
    assert db.upsert_user(U(first_inviter, "first-inviter"))
    assert db.upsert_user(U(later_inviter, "later-inviter"))
    assert db.upsert_user(U(first_invitee, "first-invitee"), ref_by=first_inviter)
    assert not db.upsert_user(U(first_invitee, "first-invitee-again"), ref_by=later_inviter)
    assert db.get_user_referrer(first_invitee) == first_inviter

    # Exercise the actual /start handler: only the first registration runs the reward path.
    start_inviter, start_invitee = 5010000155, 5010000156
    db.upsert_user(U(start_inviter, "handler-inviter"))
    old_bootstrap, old_admin_ids = config.BOOTSTRAP_ADMIN, set(config.ADMIN_IDS)
    config.BOOTSTRAP_ADMIN = False
    config.ADMIN_IDS.discard(start_invitee)

    class StartMessage:
        def __init__(self):
            self.from_user = U(start_invitee, "handler-invitee")
            self.text = f"/start ref_{start_inviter}"

        async def answer(self, *args, **kwargs):
            return None

    try:
        await huser.cmd_start(StartMessage(), bot)
        start_sub = db.get_active_sub(start_inviter)
        assert start_sub and start_sub["plan_id"] == "trial" and start_sub["devices"] == 1
        starts_created = len(referral_panel.created)
        starts_sent = len(sent)
        await huser.cmd_start(StartMessage(), bot)
        assert db.get_active_sub(start_inviter)["expires_at"] == start_sub["expires_at"]
        assert len(referral_panel.created) == starts_created and len(sent) == starts_sent
    finally:
        config.BOOTSTRAP_ADMIN = old_bootstrap
        config.ADMIN_IDS.clear()
        config.ADMIN_IDS.update(old_admin_ids)
    print("13) /start ref_: только первая регистрация начисляет +5; повторный /start ничего не дублирует ✅")
    print("13a) рефералка регистрации: тариф/HWID сохраняются; без подписки создаётся Basic и ссылка ✅")

    # Trial provisioning remains explicitly Basic on both POST (new panel user) and PATCH (legacy user).
    trial_uid = 5010000301
    db.upsert_user(U(trial_uid, "trial-new"))
    trial_sub = make_sub(trial_uid, "trial")
    await service._panel_provision(trial_uid, trial_sub)
    assert referral_panel.created[-1]["active_internal_squads"] == [basic_squad]
    assert referral_panel.created[-1]["hwid_device_limit"] == 1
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
        expected_hwid = config.plan_device_limit(plan_id)
        creates_before, patches_before = len(referral_panel.created), len(referral_panel.patches)

        await service._referral_bonus(bot, invitee_uid, order_id, plan_id)

        updated_sub = db.get_active_sub(invitee_uid)
        assert db.parse(updated_sub["expires_at"]) == before + timedelta(days=3)
        if existing_squads is None:
            assert len(referral_panel.created) == creates_before + 1
            assert referral_panel.created[-1]["active_internal_squads"] == [expected_squad]
            assert referral_panel.created[-1]["hwid_device_limit"] == expected_hwid > 0
        else:
            assert len(referral_panel.patches) == patches_before + 1
            assert referral_panel.patches[-1]["activeInternalSquads"] == [expected_squad]
            assert referral_panel.patches[-1]["hwidDeviceLimit"] == expected_hwid > 0
        panel_user = referral_panel.users[remnawave.username_for(invitee_uid)]
        assert panel_user["activeInternalSquads"] == [expected_squad]
        assert panel_user["hwidDeviceLimit"] == expected_hwid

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

    # A later purchase by the invited friend must not award a second +5 to the inviter.
    purchase_referrer, purchase_invitee = 5010000401, 5010100401
    db.upsert_user(U(purchase_referrer, "purchase-referrer"))
    db.upsert_user(U(purchase_invitee, "purchase-invitee"), ref_by=purchase_referrer)
    paid_ref_sub, _ = make_paid_sub(purchase_referrer, "p30")
    _, buyer_order = make_paid_sub(purchase_invitee, "b30")
    db.kv_set(f"ref_invitee:{purchase_invitee}", "already-awarded")  # isolate old inviter from the +3 invitee bonus
    before_expiry = paid_ref_sub["expires_at"]
    creates_before, patches_before, admins_before = (
        len(referral_panel.created), len(referral_panel.patches), len(admins)
    )
    await service._referral_bonus(bot, purchase_invitee, buyer_order, "b30")
    assert db.get_active_sub(purchase_referrer)["expires_at"] == before_expiry
    assert len(referral_panel.created) == creates_before and len(referral_panel.patches) == patches_before
    assert len(admins) == admins_before
    print("14) друг получает +3 к первой покупке по фактическому скваду; покупка не начисляет пригласившему ещё +5 ✅")

    config.HYSTERIA2_HOST, config.HYSTERIA2_DE_HOST = "138.124.79.69", "147.45.39.188"
    print("\nВСЕ ПРОВЕРКИ ПРОЙДЕНЫ")


asyncio.run(main())
