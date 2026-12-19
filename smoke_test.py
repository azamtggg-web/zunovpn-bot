# -*- coding: utf-8 -*-
"""Локальная проверка логики без Telegram: БД, экраны, клавиатуры, подпись вебхука."""
import hashlib
import hmac
import json
import os
from types import SimpleNamespace

os.environ.setdefault("BOT_TOKEN", "1:test")
os.environ.setdefault("ADMIN_IDS", "111,222")
# тестовая база во временном файле — реальная vpnbot.db не трогается
import tempfile  # noqa: E402
_tmpdb = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmpdb.close()
os.unlink(_tmpdb.name)
os.environ["ZUNO_DB_PATH"] = _tmpdb.name

import config  # noqa: E402
import db  # noqa: E402
import keyboards as kb  # noqa: E402
import payments  # noqa: E402
import screens  # noqa: E402
import texts  # noqa: E402
from handlers import admin, user  # noqa: E402,F401
from webhook import _order_id_from  # noqa: E402

db.init()
u = SimpleNamespace(id=1000000001, username="tester", first_name="Тест")
assert db.upsert_user(u, ref_by=None) is True
assert db.upsert_user(u, ref_by=None) is False

lang = db.get_lang(u.id)
print("=== главный экран (без подписки) ===")
print(screens.main_screen(u.id, lang))
print("\n=== экран оплаты ===")
print(screens.plans_screen(lang))
print("\n=== тарифы → inline JSON (style) ===")
print(json.dumps(kb.plans(lang).model_dump(mode="json", by_alias=True), ensure_ascii=False)[:260])
print("\n=== нижнее меню (reply) ===")
print(json.dumps(kb.main_inline(lang, u.id).model_dump(mode="json", by_alias=True), ensure_ascii=False)[:220])

oid = db.create_order(u.id, "b90", config.PLAN_BY_ID["b90"].price, via="rollypay")
db.set_payment_id(oid, "pay_abc")
db.set_order_status(oid, "paid")
order = db.get_order(oid)
print("\n=== экран платежа ===")
print(screens.pay_url_screen(lang, order))

sub = db.create_or_extend_sub(u.id, "b90", 90, config.plan_devices("b90"), oid,
                              "https://key.zunovpn.example/sub/AbC123", None)
db.set_order_status(oid, "issued", 111)
print("\n=== главный экран (с подпиской) + ключ ===")
print(screens.main_screen(u.id, lang))
print(screens.key_message(u.id))
print("\n=== моя подписка ===")
print(screens.my_screen(u.id, lang))
print("\n=== устройства ===")
print(screens.devices_screen(u.id, lang))
assert config.plan_allows_device_addons("b30") and config.plan_allows_device_addons("p30")
assert config.plan_device_limit("b30", 5) == config.plan_device_limit("p30", 8) == 5
print("Basic device limit:", config.plan_device_limit(sub["plan_id"], sub["devices"]), "; add-on allowed:",
      config.plan_allows_device_addons(sub["plan_id"]))
print("\n=== приглашение ===")
print(screens.invite_screen(u.id, "zunovpn_bot", lang))
print("\n=== продление: +30 дн. ===")
sub2 = db.create_or_extend_sub(u.id, "p30", 30, 3, None, None, None)
print("было", sub["expires_at"], "→ стало", sub2["expires_at"])

print("\n=== EN ===")
db.set_lang(u.id, "en")
print(screens.main_screen(u.id, "en"))
print(screens.plans_screen("en"))
db.set_lang(u.id, "ru")

print("\n=== статистика ===")
print(db.stats())

secret = "s3cret"
body = json.dumps({"event_type": "payment.paid", "order_id": "zunovpn-5"}).encode()
ts = "1700000000"
sig = hmac.new(secret.encode(), (ts + ".").encode() + body, hashlib.sha256).hexdigest()
backup = payments.ROLLY_SIGNING_SECRET
payments.ROLLY_SIGNING_SECRET = secret
print("\nподпись верна:", payments.verify_signature(ts, body, sig), "| ложная:", payments.verify_signature(ts, body, "00"))
payments.ROLLY_SIGNING_SECRET = backup
print("order_id из вебхука:", _order_id_from({"order_id": "zunovpn-5"}), "|",
      _order_id_from({"metadata": {"order_ref": "zunovpn-42"}}), "|", _order_id_from({}))

# все клиентские тексты форматируются без ошибок на обоих языках
for key in texts.T:
    for lng in ("ru", "en"):
        texts.t(lng, key, uid=1, plan="p", devices=1, dw="x", expires="01.01.2030", days=1, dd="d", url="u",
                host="h", oid=1, title="t", price="1", days_=1, dd_=1, status="s", n=1, n_paid=1, bonus="",
                max=5, note="", badge="", save="", ptitle="pt", pdetails="pd", SUPPORT_CONTACT="@s", SUPPORT_HOURS="24/7",
            gb=40, traffic="t", dev=1, rows="r", code="X", what="w", link="l", winners=3, end="02.01.2030")
print("тексты: OK")

print("\n=== промокоды ===")
from datetime import timedelta
assert db.create_promo("GIFT7", 7, 2, None, "тест") is True
assert db.create_promo("GIFT7", 7) is False, "дубль"
assert db.promo_error("gift 7", u.id) is None, "нормализация + валидность"
assert db.promo_error("NOPE", u.id) == "not_found"
db.promo_use("GIFT7", u.id, oid)
assert db.promo_error("GIFT7", u.id) == "used", "повторное применение"
assert db.get_promo("GIFT7")["uses"] == 1
assert db.promo_error("GIFT7", 1000000002) is None
db.promo_use("GIFT7", 1000000002, None)
assert db.promo_error("GIFT7", 1000000003) == "exhausted", "лимит активаций"
db.set_promo_active("GIFT7", False)
assert db.promo_error("GIFT7", 1000000003) == "inactive"
db.create_promo("OLD", 3, 0, db.iso(db.utcnow() - timedelta(days=1)))
assert db.promo_error("OLD", 1000000003) == "expired"
oid2 = db.create_order(u.id, "b30", 69)
db.set_order_promo(oid2, "GIFT7", 7)
o2 = db.get_order(oid2)
print("заказ с промо:", o2["promo_code"], o2["promo_days"], "| строка:", screens.promo_line(lang, o2).strip())
print(screens.manual_pay_screen(lang, o2))
db.kv_set("k", "v")
assert db.kv_get("k") == "v" and db.kv_get("nope", "d") == "d"
print("промокоды: OK")

# ── RollyPay: классификация событий вебхука (по status, как требует документация) ──
import payments  # noqa: E402

assert payments.status_of({"status": "PAID"}) == "paid"
assert payments.is_paid({"event_type": "payment.paid"}) and payments.is_paid({"status": "paid"})
assert payments.is_failed({"event_type": "payment.expired", "status": "expired"})
assert payments.is_failed({"status": "canceled"})
assert payments.is_reversed({"status": "chargeback"})
assert payments.is_reversed({"event_type": "payment.refunded", "status": "refunded"})
assert not payments.is_paid({"status": "refunded"}) and not payments.is_failed({"status": "processing"})
assert payments.is_test({"test": True}) and payments.is_test({}, {"X-Test-Mode": "true"})
assert not payments.is_test({"test": False}, {}) and not payments.is_test({})
assert _order_id_from({"order_id": "zunovpn-42", "status": "paid"}) == 42
print("rollypay: классификация событий OK")
