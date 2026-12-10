# -*- coding: utf-8 -*-
"""Проверка сервисной логики на временной БД (без Telegram и без панели):
промокод при выдаче ключа, двусторонняя рефералка, текст статус-поста."""
import asyncio
import sys
sys.path.insert(0, "/home/user/vpn_bot")
import os
from datetime import timedelta

os.environ["ZUNO_DB_PATH"] = "/tmp/svc_test.db"
os.environ["MARZBAN_URL"] = ""            # панель выключена — ключи «выдаются» вручную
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

    # ── 8) Hysteria2: Premium получает ссылку, Basic — нет (панель — фейк)
    import marzban
    class FakePanel:
        async def get_user(self, name):
            return {"username": name, "status": "active", "data_limit": 0, "data_limit_reset_strategy": "no_reset",
                    "subscription_url": "https://panel.test/sub/abc",
                    "proxies": {"vless": {"id": "11111111-2222-3333-4444-555555555555"}}}
        async def set_limits(self, *a, **k): return {}
        async def reset_usage(self, *a, **k): return None
        async def set_expire(self, *a, **k): return {}
    marzban.MARZBAN_URL, marzban.MARZBAN_ADMIN, marzban.MARZBAN_PASS = "https://panel.test", "a", "b"
    marzban.client = lambda: FakePanel()
    config.HYSTERIA2_HOST, config.HYSTERIA2_PORT, config.HYSTERIA2_SNI = "138.124.79.69", "443", "panel.test"
    config.HYSTERIA2_DE_HOST, config.HYSTERIA2_DE_PORT, config.HYSTERIA2_DE_SNI = "147.45.39.188", "443", "de.test"
    prem = 5000000003
    db.upsert_user(U(prem, "prem"))
    await service.issue_key(bot, uid=prem, plan_id="p30", order_id=None, key_text=None, key_file_id=None, admin_id=1)
    s = db.get_active_sub(prem)
    assert s["hy2_text"] == ("hysteria2://zuno-5000000003:11111111-2222-3333-4444-555555555555@138.124.79.69:443/"
                             "?sni=panel.test"), s["hy2_text"]
    assert s["hy2_text_de"] == ("hysteria2://zuno-5000000003:11111111-2222-3333-4444-555555555555@147.45.39.188:443/"
                                "?sni=de.test"), s["hy2_text_de"]
    assert "Hysteria2" in texts.t("ru", "key_hy2", link="x") and "Германия" in texts.t("ru", "key_hy2_de", link="x")
    key_card = screens.key_message(prem)
    assert key_card and "Hysteria2 — Нидерланды" in key_card and "Hysteria2 — Германия" in key_card
    # Уже существующий Premium получает DE-ссылку при нажатии «Мой ключ»/refresh_key.
    db.set_sub_hy2_de(prem, None)
    await service.refresh_key(prem)
    assert db.row_get(db.get_active_sub(prem), "hy2_text_de") == s["hy2_text_de"]
    await service.issue_key(bot, uid=prem, plan_id="b30", order_id=None, key_text=None, key_file_id=None, admin_id=1)
    assert db.row_get(db.get_active_sub(prem), "hy2_text") is None
    assert db.row_get(db.get_active_sub(prem), "hy2_text_de") is None
    config.HYSTERIA2_HOST = config.HYSTERIA2_DE_HOST = ""
    print("8) Premium → ссылки Hysteria2 NL + DE; при переходе на Basic обе убраны ✅")
    config.HYSTERIA2_HOST, config.HYSTERIA2_DE_HOST = "138.124.79.69", "147.45.39.188"
    print("\nВСЕ ПРОВЕРКИ ПРОЙДЕНЫ")


asyncio.run(main())
