# -*- coding: utf-8 -*-
"""SQLite-хранилище: пользователи, заказы, подписки."""
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

DB_PATH = Path(os.getenv("ZUNO_DB_PATH") or Path(__file__).with_name("vpnbot.db"))  # тесты подменяют путь

_conn = sqlite3.connect(DB_PATH, check_same_thread=False)
_conn.row_factory = sqlite3.Row
_conn.execute("PRAGMA journal_mode=WAL")
_lock = threading.Lock()
_dirty = False   # есть несинхронизированные изменения (для hf_store)

DDL = """
CREATE TABLE IF NOT EXISTS users (
    id         INTEGER PRIMARY KEY,
    username   TEXT,
    first_name TEXT,
    ref_by     INTEGER,
    lang       TEXT NOT NULL DEFAULT 'ru',
    created_at TEXT NOT NULL,
    banned     INTEGER NOT NULL DEFAULT 0,
    trial_used INTEGER NOT NULL DEFAULT 0,
    trial_expires_at TEXT,
    paid_subscription_ever INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS orders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    plan_id     TEXT NOT NULL,
    amount      INTEGER NOT NULL,
    status      TEXT NOT NULL,   -- new | awaiting | paid | issued | rejected | canceled | expired
    via         TEXT NOT NULL DEFAULT 'manual',   -- rollypay | rollypay_test | manual | stars | gift
    payment_id  TEXT,
    created_at  TEXT NOT NULL,
    paid_at     TEXT,
    decided_by  INTEGER,
    order_type  TEXT NOT NULL DEFAULT 'plan',      -- plan | slot | (future product categories)
    provider    TEXT NOT NULL DEFAULT '',          -- rollypay | manual | stars
    currency    TEXT NOT NULL DEFAULT 'RUB',
    telegram_payment_charge_id TEXT
);
CREATE TABLE IF NOT EXISTS star_payments (
    telegram_payment_charge_id TEXT PRIMARY KEY,
    order_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    amount INTEGER NOT NULL,
    currency TEXT NOT NULL DEFAULT 'XTR',
    provider TEXT NOT NULL DEFAULT 'stars',
    order_type TEXT NOT NULL,
    created_at TEXT NOT NULL,
    applied INTEGER NOT NULL DEFAULT 1,
    refunded_at TEXT
);
CREATE TABLE IF NOT EXISTS admins (
    id INTEGER PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS subs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL,
    plan_id      TEXT NOT NULL,
    devices      INTEGER NOT NULL DEFAULT 3,
    order_id     INTEGER,
    key_text     TEXT,
    key_file_id  TEXT,
    hy2_text     TEXT,                       -- ссылка Hysteria2 (Premium, Нидерланды)
    hy2_text_de  TEXT,                       -- ссылка Hysteria2 (Premium, Германия)
    activated_at TEXT NOT NULL,
    expires_at   TEXT NOT NULL,
    active       INTEGER NOT NULL DEFAULT 1,
    reminded_at  TEXT
);
CREATE TABLE IF NOT EXISTS promos (
    code       TEXT PRIMARY KEY,
    days       INTEGER NOT NULL,
    max_uses   INTEGER NOT NULL DEFAULT 0,   -- 0 — без лимита активаций
    uses       INTEGER NOT NULL DEFAULT 0,
    expires_at TEXT,                         -- NULL — бессрочно
    active     INTEGER NOT NULL DEFAULT 1,
    note       TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS promo_redemptions (
    code       TEXT NOT NULL,
    user_id    INTEGER NOT NULL,
    order_id   INTEGER,
    created_at TEXT NOT NULL,
    PRIMARY KEY (code, user_id)              -- один промокод — один раз на пользователя
);
CREATE TABLE IF NOT EXISTS kv (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def parse(s: str) -> datetime:
    return datetime.fromisoformat(s)


def init() -> None:
    with _lock:
        _conn.executescript(DDL)
        # миграции для уже существующей базы
        for stmt in ("ALTER TABLE users ADD COLUMN lang TEXT NOT NULL DEFAULT 'ru'",
                      "ALTER TABLE users ADD COLUMN consent_at TEXT",
                      "ALTER TABLE users ADD COLUMN doc_version TEXT",
                      "ALTER TABLE users ADD COLUMN channel_ok INTEGER NOT NULL DEFAULT 0",
                      "ALTER TABLE users ADD COLUMN trial_used INTEGER NOT NULL DEFAULT 0",
                      "ALTER TABLE users ADD COLUMN trial_expires_at TEXT",
                      "ALTER TABLE users ADD COLUMN paid_subscription_ever INTEGER NOT NULL DEFAULT 0",
                      "ALTER TABLE orders ADD COLUMN promo_code TEXT",
                      "ALTER TABLE orders ADD COLUMN promo_days INTEGER NOT NULL DEFAULT 0",
                      "ALTER TABLE orders ADD COLUMN order_type TEXT NOT NULL DEFAULT 'plan'",
                      "ALTER TABLE orders ADD COLUMN provider TEXT NOT NULL DEFAULT ''",
                      "ALTER TABLE orders ADD COLUMN currency TEXT NOT NULL DEFAULT 'RUB'",
                      "ALTER TABLE orders ADD COLUMN telegram_payment_charge_id TEXT",
                      "ALTER TABLE subs ADD COLUMN hy2_text TEXT",
                      "ALTER TABLE subs ADD COLUMN hy2_text_de TEXT",):
            try:
                _conn.execute(stmt)
            except sqlite3.OperationalError:
                pass  # колонка уже есть
        _conn.execute("UPDATE orders SET order_type='slot' WHERE plan_id='dev1' AND order_type='plan'")
        _conn.execute("UPDATE orders SET provider=CASE WHEN via IN ('rollypay','rollypay_test') THEN 'rollypay' "
                       "WHEN via='stars' THEN 'stars' ELSE via END WHERE provider=''")
        _conn.execute("UPDATE users SET paid_subscription_ever=1 WHERE paid_subscription_ever=0 AND id IN ("
                       "SELECT user_id FROM orders WHERE order_type='plan' "
                       "AND plan_id NOT IN ('dev1','trial','trial48') AND paid_at IS NOT NULL "
                       "AND via<>'rollypay_test')")
        _conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_star_payment_charge "
                       "ON star_payments(telegram_payment_charge_id)")
        _conn.commit()


def _q(sql: str, *args):
    global _dirty
    with _lock:
        cur = _conn.execute(sql, args)
        _conn.commit()
        _dirty = True
        return cur


def take_dirty() -> bool:
    global _dirty
    with _lock:
        d, _dirty = _dirty, False
        return d


# ── админы (переживают перезапуск в любом окружении) ──
def add_admin(uid: int) -> None:
    _q("INSERT OR IGNORE INTO admins(id) VALUES(?)", uid)


def all_admins() -> list[int]:
    return [r["id"] for r in _all("SELECT id FROM admins")]


def _one(sql: str, *args):
    return _q(sql, *args).fetchone()


def _all(sql: str, *args):
    return _q(sql, *args).fetchall()


# ── пользователи ──
def get_channel_ok(uid: int) -> bool:
    r = _one("SELECT channel_ok FROM users WHERE id=?", uid)
    return bool(r and r["channel_ok"])


def set_channel_ok(uid: int, value: bool = True) -> None:
    _q("UPDATE users SET channel_ok=? WHERE id=?", 1 if value else 0, uid)


def get_consent(uid: int):
    """(consent_at, doc_version) — когда пользователь принял документы и в какой редакции; None, если ещё не принял."""
    row = _one("SELECT consent_at, doc_version FROM users WHERE id=?", uid)
    return row if row and row["consent_at"] else None


def set_consent(uid: int, version: str) -> None:
    """Зафиксировать принятие оферты/политики (дата первого принятия не перезаписывается, редакция — обновляется)."""
    _q("UPDATE users SET consent_at=COALESCE(consent_at, ?), doc_version=? WHERE id=?", iso(utcnow()), version, uid)


def upsert_user(u, ref_by: int | None = None) -> bool:
    """Atomically register/update a user; return True only for the first registration."""
    global _dirty
    uid = int(u.id)
    if ref_by is not None and int(ref_by) == uid:
        ref_by = None
    with _lock:
        cur = _conn.execute(
            "INSERT OR IGNORE INTO users(id, username, first_name, ref_by, created_at) VALUES(?,?,?,?,?)",
            (uid, u.username, u.first_name, ref_by, iso(utcnow())),
        )
        is_new = cur.rowcount == 1
        if not is_new:
            _conn.execute("UPDATE users SET username=?, first_name=? WHERE id=?",
                          (u.username, u.first_name, uid))
        _conn.commit()
        _dirty = True
        return is_new


def get_user(uid: int):
    return _one("SELECT * FROM users WHERE id=?", uid)


def is_banned(uid: int) -> bool:
    r = _one("SELECT banned FROM users WHERE id=?", uid)
    return bool(r and r["banned"])


def set_banned(uid: int, flag: bool) -> None:
    _q("UPDATE users SET banned=? WHERE id=?", int(flag), uid)


def all_user_ids() -> list[int]:
    return [r["id"] for r in _all("SELECT id FROM users WHERE banned=0")]


def count_users() -> int:
    return _one("SELECT COUNT(*) c FROM users WHERE banned=0")["c"]


def recent_users(limit: int = 15):
    return _all("SELECT * FROM users ORDER BY created_at DESC LIMIT ?", limit)


def count_referrals(uid: int) -> int:
    return _one("SELECT COUNT(*) c FROM users WHERE ref_by=?", uid)["c"]


def count_paid_referrals(uid: int) -> int:
    return _one("SELECT COUNT(DISTINCT o.user_id) c FROM orders o JOIN users u ON u.id=o.user_id "
                "WHERE u.ref_by=? AND o.status IN ('paid','issued')", uid)["c"]


def count_referrals_between(uid: int, start_at: str, end_at: str) -> int:
    return int(_one(
        "SELECT COUNT(*) AS c FROM users WHERE ref_by=? AND ref_by<>id AND created_at>=? AND created_at<?",
        int(uid), start_at, end_at,
    )["c"])


def referral_leaderboard(start_at: str, end_at: str, limit: int | None = 3) -> list:
    """Rank inviters by unique first-time registrations inside a campaign window."""
    sql = (
        "SELECT invited.ref_by AS user_id, COUNT(*) AS referral_count, "
        "MAX(invited.created_at) AS last_referral_at "
        "FROM users AS invited JOIN users AS inviter ON inviter.id=invited.ref_by "
        "WHERE invited.ref_by IS NOT NULL AND invited.ref_by<>invited.id "
        "AND invited.created_at>=? AND invited.created_at<? "
        "GROUP BY invited.ref_by "
        "ORDER BY referral_count DESC, last_referral_at ASC, user_id ASC"
    )
    if limit is None:
        return _all(sql, start_at, end_at)
    return _all(sql + " LIMIT ?", start_at, end_at, max(0, int(limit)))


def get_referral_contest() -> dict:
    return {
        "status": kv_get("ref_contest:status", "inactive"),
        "contest_id": kv_get("ref_contest:id"),
        "start_at": kv_get("ref_contest:start_at"),
        "end_at": kv_get("ref_contest:end_at"),
    }


def get_lang(uid: int, default: str = "ru") -> str:
    r = _one("SELECT lang FROM users WHERE id=?", uid)
    return (r and r["lang"]) or default


def set_lang(uid: int, lang: str) -> None:
    _q("UPDATE users SET lang=? WHERE id=?", lang, uid)


# ── заказы ──
def create_order(uid: int, plan_id: str, amount: int, via: str = "manual", *,
                 order_type: str | None = None, provider: str | None = None,
                 currency: str = "RUB") -> int:
    """Create a typed order; amount is denominated by currency (RUB or integer XTR Stars)."""
    global _dirty
    uid, plan_id, amount, via = int(uid), str(plan_id), int(amount), str(via)
    order_type = str(order_type or ("slot" if plan_id == "dev1" else "plan"))
    provider = str(provider or ({"rollypay_test": "rollypay"}.get(via, via)))
    currency = str(currency)
    with _lock:
        _conn.execute("BEGIN IMMEDIATE")
        try:
            # A newly issued Stars slot invoice replaces the user's older unpaid Stars slot invoice.
            # This prevents several live invoices from reserving the last device slot at once.
            if via == "stars" and order_type == "slot":
                _conn.execute("UPDATE orders SET status='expired' WHERE user_id=? AND order_type='slot' "
                              "AND provider='stars' AND status='new'", (uid,))
            cur = _conn.execute(
                "INSERT INTO orders(user_id, plan_id, amount, status, via, created_at, order_type, provider, currency) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (uid, plan_id, amount, "new", via, iso(utcnow()), order_type, provider, currency),
            )
            _conn.commit()
            _dirty = True
            return int(cur.lastrowid)
        except Exception:
            _conn.rollback()
            raise


def get_order(oid: int):
    return _one("SELECT * FROM orders WHERE id=?", oid)


def find_open_order(uid: int, plan_id: str, provider: str | None = None,
                    currency: str | None = None, via: str | None = None):
    clauses = ["user_id=?", "plan_id=?", "status='new'"]
    args: list[object] = [int(uid), str(plan_id)]
    if provider is not None:
        clauses.append("provider=?")
        args.append(str(provider))
    if currency is not None:
        clauses.append("currency=?")
        args.append(str(currency))
    if via is not None:
        clauses.append("via=?")
        args.append(str(via))
    return _one("SELECT * FROM orders WHERE " + " AND ".join(clauses)
                + " ORDER BY id DESC LIMIT 1", *args)


def set_order_status(oid: int, status: str, admin_id: int | None = None) -> None:
    global _dirty
    paid_at = iso(utcnow()) if status == "paid" else None
    with _lock:
        _conn.execute("UPDATE orders SET status=?, decided_by=?, paid_at=COALESCE(?, paid_at) WHERE id=?",
                      (status, admin_id, paid_at, int(oid)))
        if status == "paid":
            order = _conn.execute("SELECT user_id, plan_id, order_type, via FROM orders WHERE id=?",
                                  (int(oid),)).fetchone()
            if (order and order["order_type"] == "plan"
                    and order["plan_id"] not in ("dev1", "trial", "trial48")
                    and order["via"] != "rollypay_test"):
                _conn.execute("UPDATE users SET paid_subscription_ever=1 WHERE id=?", (int(order["user_id"]),))
        _conn.commit()
        _dirty = True


def set_payment_id(oid: int, payment_id: str) -> None:
    _q("UPDATE orders SET payment_id=? WHERE id=?", payment_id, oid)


def record_stars_payment(*, charge_id: str, order_id: int, user_id: int, amount: int,
                         order_type: str, currency: str = "XTR") -> str:
    """Persist every Stars charge and deduplicate by Telegram charge ID.

    Returns new/retry/duplicate/extra/invalid. Invalid or extra charges are recorded with applied=0
    for reconciliation, but never create access.
    """
    global _dirty
    charge_id = str(charge_id or "").strip()
    order_id, user_id, amount = int(order_id), int(user_id), int(amount)
    order_type, currency = str(order_type or "invalid")[:32], str(currency or "")[:16]
    if not charge_id:
        return "invalid"
    now = iso(utcnow())
    with _lock:
        _conn.execute("BEGIN IMMEDIATE")
        try:
            previous = _conn.execute(
                "SELECT order_id, user_id, amount, order_type, currency FROM star_payments "
                "WHERE telegram_payment_charge_id=?", (charge_id,),
            ).fetchone()
            if previous:
                same = (int(previous["order_id"]) == order_id and int(previous["user_id"]) == user_id
                        and int(previous["amount"]) == amount and str(previous["order_type"]) == order_type
                        and str(previous["currency"]) == currency)
                _conn.commit()
                return "duplicate" if same else "invalid"

            order = _conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone() if order_id > 0 else None
            valid = bool(
                charge_id and amount > 0 and currency == "XTR" and order
                and int(order["user_id"]) == user_id and int(order["amount"]) == amount
                and str(order["order_type"]) == order_type and str(order["provider"]) == "stars"
                and str(order["currency"]) == "XTR" and str(order["via"]) == "stars"
            )
            status = str(order["status"]) if valid else "invalid"
            extra = valid and (status not in ("new", "paid")
                               or (status == "paid" and bool(order["telegram_payment_charge_id"])))
            applied = int(bool(valid and status in ("new", "paid") and not extra))
            _conn.execute(
                "INSERT INTO star_payments(telegram_payment_charge_id, order_id, user_id, amount, currency, "
                "provider, order_type, created_at, applied) VALUES(?,?,?,?,?,?,?,?,?)",
                (charge_id, order_id, user_id, amount, currency, "stars", order_type, now, applied),
            )

            if not valid:
                _conn.commit()
                _dirty = True
                return "invalid"
            if extra:
                _conn.commit()
                _dirty = True
                return "extra"

            _conn.execute(
                "UPDATE orders SET status='paid', paid_at=COALESCE(paid_at, ?), payment_id=COALESCE(payment_id, ?), "
                "telegram_payment_charge_id=COALESCE(telegram_payment_charge_id, ?), provider='stars', via='stars', "
                "currency='XTR' WHERE id=?",
                (now, charge_id, charge_id, order_id),
            )
            if order_type == "plan" and str(order["plan_id"]) not in ("dev1", "trial", "trial48"):
                _conn.execute("UPDATE users SET paid_subscription_ever=1 WHERE id=?", (user_id,))
            _conn.commit()
            _dirty = True
            return "retry" if status == "paid" else "new"
        except sqlite3.IntegrityError:
            _conn.rollback()
            row = _conn.execute(
                "SELECT order_id, user_id, amount, order_type, currency FROM star_payments "
                "WHERE telegram_payment_charge_id=?", (charge_id,),
            ).fetchone()
            same = bool(row and int(row["order_id"]) == order_id and int(row["user_id"]) == user_id
                        and int(row["amount"]) == amount and str(row["order_type"]) == order_type
                        and str(row["currency"]) == currency)
            return "duplicate" if same else "invalid"
        except Exception:
            _conn.rollback()
            raise


def get_star_payment(charge_id: str):
    return _one("SELECT * FROM star_payments WHERE telegram_payment_charge_id=?", str(charge_id))


def set_order_promo(oid: int, code: str | None, days: int = 0) -> None:
    """Привязать промокод к заказу (code=None — снять). Бонусные дни начисляются при выдаче ключа."""
    _q("UPDATE orders SET promo_code=?, promo_days=? WHERE id=?", code, int(days or 0), oid)


def promo_redeemed(code: str, uid: int) -> bool:
    return _one("SELECT 1 FROM promo_redemptions WHERE code=? AND user_id=?", normalize_promo(code), uid) is not None


# ── ключ/значение (служебное состояние: дата последнего сбоя и т. п.) ──
def kv_get(key: str, default: str | None = None) -> str | None:
    r = _one("SELECT value FROM kv WHERE key=?", key)
    return r["value"] if r and r["value"] is not None else default


def kv_set(key: str, value: str) -> None:
    _q("INSERT INTO kv(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", key, value)


# ── промокоды (бонусные дни к подписке) ──
def normalize_promo(code: str) -> str:
    """Код храним в верхнем регистре без пробелов: пользователь может ввести «gift 7» или «Gift7»."""
    return (code or "").strip().upper().replace(" ", "")


def create_promo(code: str, days: int, max_uses: int = 0, expires_at: str | None = None,
                 note: str = "") -> bool:
    """Создать промокод. False — такой код уже существует."""
    cur = _q("INSERT OR IGNORE INTO promos(code, days, max_uses, expires_at, note, created_at) VALUES(?,?,?,?,?,?)",
             code, int(days), int(max_uses), expires_at, note, iso(utcnow()))
    return cur.rowcount > 0


def get_promo(code: str):
    return _one("SELECT * FROM promos WHERE code=?", normalize_promo(code))


def list_promos() -> list:
    return _all("SELECT * FROM promos ORDER BY created_at DESC, code")


def set_promo_active(code: str, active: bool) -> bool:
    cur = _q("UPDATE promos SET active=? WHERE code=?", 1 if active else 0, normalize_promo(code))
    return cur.rowcount > 0


def promo_error(code: str, uid: int) -> str | None:
    """None — промокод можно применить; иначе причина: not_found | inactive | expired | exhausted | used."""
    code = normalize_promo(code)
    if not code:
        return "not_found"
    p = get_promo(code)
    if not p:
        return "not_found"
    if not p["active"]:
        return "inactive"
    if p["expires_at"] and p["expires_at"] <= iso(utcnow()):
        return "expired"
    if p["max_uses"] and p["uses"] >= p["max_uses"]:
        return "exhausted"
    if promo_redeemed(code, uid):
        return "used"
    return None


def promo_use(code: str, uid: int, order_id: int | None) -> None:
    """Засчитать активацию: +1 к счётчику и запись в promo_redemptions (атомарно)."""
    code = normalize_promo(code)
    with _lock:
        _conn.execute("INSERT OR IGNORE INTO promo_redemptions(code, user_id, order_id, created_at) VALUES(?,?,?,?)",
                      (code, uid, order_id, iso(utcnow())))
        _conn.execute("UPDATE promos SET uses=uses+1 WHERE code=?", (code,))
        _conn.commit()
    global _dirty
    _dirty = True


def new_users_since(days: int) -> int:
    return _one("SELECT COUNT(*) c FROM users WHERE created_at>?", iso(utcnow() - timedelta(days=days)))["c"]


def open_orders(limit: int = 20):
    return _all("SELECT * FROM orders WHERE status IN ('awaiting','paid') ORDER BY id DESC LIMIT ?", limit)


def delete_order(oid: int) -> dict | None:
    """Удалить заказ, по которому ещё не выдан ключ. Возвращает удалённую строку или None.
    ValueError — если ключ уже выдан (такой заказ можно только отменить через админку, не теряя историю)."""
    row = get_order(oid)
    if not row:
        return None
    if row["status"] == "issued" and row["via"] != "rollypay_test":
        raise ValueError("по заказу уже выдан ключ — удаление запрещено")
    _q("DELETE FROM orders WHERE id=?", oid)
    return dict(row)


def stats() -> dict:
    out = {
        "users": count_users(),
        "orders": {},
        "revenue": 0,
        "stars_revenue": 0,
        "active_subs": _one("SELECT COUNT(*) c FROM subs WHERE active=1 AND expires_at>?", iso(utcnow()))["c"],
    }
    for r in _all("SELECT status, currency, COUNT(*) c, COALESCE(SUM(amount),0) s "
                  "FROM orders GROUP BY status, currency"):
        out["orders"][r["status"]] = out["orders"].get(r["status"], 0) + r["c"]
        if r["status"] in ("paid", "issued"):
            if r["currency"] == "XTR":
                out["stars_revenue"] += r["s"]
            else:
                out["revenue"] += r["s"]
    return out


# ── подписки ──
def all_subs_users() -> list:
    """user_id всех, у кого есть/была подписка (для очистки панели)."""
    return _all("SELECT DISTINCT user_id FROM subs")


def wipe_subs_and_orders(order_statuses: tuple = ("issued", "rejected")) -> dict:
    """Тестовые данные: удалить все подписки (и ключи в них) и заказы с указанными статусами.
    Пользователи (и админы) остаются. Возвращает счётчики."""
    with _lock:
        subs = _conn.execute("SELECT COUNT(*) FROM subs").fetchone()[0]
        _conn.execute("DELETE FROM subs")
        q = ",".join("?" for _ in order_statuses)
        orders = _conn.execute(f"DELETE FROM orders WHERE status IN ({q})", tuple(order_statuses)).rowcount
        _conn.commit()
    global _dirty
    _dirty = True
    return {"subs": int(subs), "orders": int(orders)}


def get_active_sub(uid: int):
    return _one("SELECT * FROM subs WHERE user_id=? AND active=1 AND expires_at>? ORDER BY expires_at DESC LIMIT 1",
                uid, iso(utcnow()))


def get_latest_sub(uid: int):
    return _one("SELECT * FROM subs WHERE user_id=? ORDER BY expires_at DESC LIMIT 1", uid)


def has_paid_subscription(uid: int) -> bool:
    """True if a paid plan has ever been confirmed (sandbox and device-only orders excluded)."""
    row = _one("SELECT paid_subscription_ever FROM users WHERE id=?", int(uid))
    if row and bool(row["paid_subscription_ever"]):
        return True
    row = _one(
        "SELECT 1 FROM orders WHERE user_id=? AND order_type='plan' "
        "AND plan_id NOT IN ('dev1','trial','trial48') AND paid_at IS NOT NULL "
        "AND via<>'rollypay_test' LIMIT 1", int(uid),
    )
    return bool(row)


def trial_available(uid: int) -> bool:
    """Trial is one-time, with no active subscription and no paid-plan history.

    A pending reservation remains retryable only with its original, unexpired expiry; trial_used is set
    when provisioning completes, while the pending marker blocks a fresh grant after an interrupted attempt.
    """
    uid = int(uid)
    row = _one("SELECT trial_used FROM users WHERE id=?", uid)
    if not row or bool(row["trial_used"]) or has_paid_subscription(uid):
        return False
    pending = kv_get(f"trial_pending:{uid}")
    if pending:
        sub = _one("SELECT 1 FROM subs WHERE user_id=? AND plan_id='trial48' AND active=1 AND expires_at>? "
                   "LIMIT 1", uid, iso(utcnow()))
        return bool(sub)
    return get_active_sub(uid) is None


def prepare_trial(uid: int, *, plan_id: str, devices: int, duration_hours: int):
    """Atomically reserve one trial and its fixed expiry; a retry reuses, never extends, the same grant."""
    global _dirty
    uid, devices, duration_hours = int(uid), int(devices), int(duration_hours)
    now_dt = utcnow()
    now = iso(now_dt)
    pending_key = f"trial_pending:{uid}"
    with _lock:
        _conn.execute("BEGIN IMMEDIATE")
        try:
            user = _conn.execute("SELECT trial_used, paid_subscription_ever FROM users WHERE id=?", (uid,)).fetchone()
            if not user:
                _conn.rollback()
                return None, "missing_user"
            if bool(user["paid_subscription_ever"]):
                _conn.rollback()
                return None, "paid_history"

            paid = _conn.execute(
                "SELECT 1 FROM orders WHERE user_id=? AND order_type='plan' "
                "AND plan_id NOT IN ('dev1','trial','trial48') AND paid_at IS NOT NULL "
                "AND via<>'rollypay_test' LIMIT 1", (uid,),
            ).fetchone()
            if paid:
                _conn.rollback()
                return None, "paid_history"
            if bool(user["trial_used"]):
                _conn.rollback()
                return None, "used"

            pending = _conn.execute("SELECT value FROM kv WHERE key=?", (pending_key,)).fetchone()
            if pending:
                sub = _conn.execute(
                    "SELECT * FROM subs WHERE user_id=? AND plan_id=? AND active=1 AND expires_at>? "
                    "ORDER BY id DESC LIMIT 1", (uid, plan_id, now),
                ).fetchone()
                if sub:
                    _conn.commit()
                    return sub, "pending"
                # Keep an expired/corrupt reservation: it must never become a fresh 48-hour grant.
                _conn.rollback()
                return None, "expired"

            active = _conn.execute(
                "SELECT 1 FROM subs WHERE user_id=? AND active=1 AND expires_at>? LIMIT 1", (uid, now)
            ).fetchone()
            if active:
                _conn.rollback()
                return None, "active_subscription"

            expires_at = iso(now_dt + timedelta(hours=duration_hours))
            cursor = _conn.execute(
                "INSERT INTO subs(user_id, plan_id, devices, order_id, key_text, key_file_id, activated_at, expires_at) "
                "VALUES(?,?,?,?,?,?,?,?)", (uid, plan_id, devices, None, None, None, now, expires_at),
            )
            sub = _conn.execute("SELECT * FROM subs WHERE id=?", (cursor.lastrowid,)).fetchone()
            _conn.execute("UPDATE users SET trial_expires_at=? WHERE id=?", (expires_at, uid))
            _conn.execute("INSERT INTO kv(key, value) VALUES(?,?) "
                           "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (pending_key, expires_at))
            _conn.commit()
            _dirty = True
            return sub, "created"
        except Exception:
            _conn.rollback()
            raise


def finalize_trial(uid: int) -> bool:
    """Mark a trial used only after successful panel provisioning, then remove its retry markers."""
    global _dirty
    uid = int(uid)
    with _lock:
        _conn.execute("BEGIN IMMEDIATE")
        try:
            pending_key = f"trial_pending:{uid}"
            pending = _conn.execute("SELECT 1 FROM kv WHERE key=?", (pending_key,)).fetchone()
            trial = _conn.execute(
                "SELECT 1 FROM subs WHERE user_id=? AND plan_id='trial48' AND active=1 AND expires_at>? LIMIT 1",
                (uid, iso(utcnow())),
            ).fetchone()
            user = _conn.execute("SELECT trial_used, paid_subscription_ever FROM users WHERE id=?", (uid,)).fetchone()
            if (not pending or not trial or not user or bool(user["trial_used"])
                    or bool(user["paid_subscription_ever"])):
                _conn.rollback()
                return False
            cur = _conn.execute("UPDATE users SET trial_used=1 WHERE id=? AND trial_used=0", (uid,))
            if cur.rowcount != 1:
                _conn.rollback()
                return False
            _conn.execute("DELETE FROM kv WHERE key=?", (pending_key,))
            _conn.execute("DELETE FROM kv WHERE key=?", (f"trial_panel_synced:{uid}",))
            _conn.commit()
            _dirty = True
            return True
        except Exception:
            _conn.rollback()
            raise


def trial_reminders_due(now_dt: datetime | None = None) -> list[dict]:
    """Return unsent 2h/6h/expired trial reminders; paid upgrades suppress old trial reminders."""
    from config import TRIAL_DURATION_HOURS, TRIAL_REMINDER_AFTER_HOURS, TRIAL_REMINDER_BEFORE_HOURS, TRIAL_PLAN_ID
    now_dt = now_dt or utcnow()
    now = iso(now_dt)
    due: list[dict] = []
    with _lock:
        users = _conn.execute(
            "SELECT u.id, u.trial_expires_at FROM users AS u WHERE u.trial_used=1 "
            "AND u.trial_expires_at IS NOT NULL AND u.paid_subscription_ever=0 AND NOT EXISTS ("
            "SELECT 1 FROM kv AS pending WHERE pending.key='trial_pending:' || u.id) AND NOT EXISTS ("
            "SELECT 1 FROM subs AS s WHERE s.user_id=u.id AND s.active=1 AND s.expires_at>? AND s.plan_id<>?)",
            (now, TRIAL_PLAN_ID),
        ).fetchall()
        for user in users:
            uid, expires_at = int(user["id"]), str(user["trial_expires_at"])
            original_expiry = parse(expires_at)
            # A separate referral +5-day reward may extend a trial row; reminders follow its actual access end.
            row = _conn.execute("SELECT MAX(expires_at) AS expires_at, MIN(activated_at) AS activated_at "
                                "FROM subs WHERE user_id=? AND plan_id=?", (uid, TRIAL_PLAN_ID)).fetchone()
            effective_expiry = max(original_expiry, parse(row["expires_at"])) if row and row["expires_at"] else original_expiry
            starts_at = (parse(row["activated_at"]) if row and row["activated_at"]
                         else original_expiry - timedelta(hours=TRIAL_DURATION_HOURS))
            schedule = (
                ("connected", starts_at + timedelta(hours=TRIAL_REMINDER_AFTER_HOURS)),
                ("before_end", effective_expiry - timedelta(hours=TRIAL_REMINDER_BEFORE_HOURS)),
                ("expired", effective_expiry),
            )
            for kind, send_after in schedule:
                marker = f"trial_reminder_sent:{uid}:{kind}"
                sent = _conn.execute("SELECT 1 FROM kv WHERE key=?", (marker,)).fetchone()
                if not sent and now_dt >= send_after:
                    due.append({"user_id": uid, "kind": kind, "trial_expires_at": iso(effective_expiry)})
    return due


def mark_trial_reminder(uid: int, kind: str) -> None:
    kv_set(f"trial_reminder_sent:{int(uid)}:{kind}", iso(utcnow()))


def get_user_referrer(uid: int) -> int | None:
    row = _one("SELECT ref_by FROM users WHERE id=?", int(uid))
    return int(row["ref_by"]) if row and row["ref_by"] is not None else None


def apply_referral_signup_bonus(invited_uid: int, referrer_uid: int, days: int,
                                fallback_plan_id: str = "trial", fallback_devices: int = 1):
    """Apply one immediate signup bonus atomically; return (subscription, awarded, created_new_sub)."""
    from config import TRIAL_PLAN_ID
    global _dirty
    invited_uid, referrer_uid, days = int(invited_uid), int(referrer_uid), int(days)
    if invited_uid == referrer_uid or days <= 0:
        return None, False, False
    now_dt = utcnow()
    now = iso(now_dt)
    marker_key = f"referral_signup_bonus:{invited_uid}"
    with _lock:
        _conn.execute("BEGIN IMMEDIATE")
        try:
            invited = _conn.execute("SELECT ref_by FROM users WHERE id=?", (invited_uid,)).fetchone()
            inviter = _conn.execute("SELECT 1 FROM users WHERE id=?", (referrer_uid,)).fetchone()
            if (not invited or not inviter or invited["ref_by"] is None
                    or int(invited["ref_by"]) != referrer_uid):
                _conn.rollback()
                return None, False, False

            claimed = _conn.execute("SELECT 1 FROM kv WHERE key=?", (marker_key,)).fetchone()
            if claimed:
                sub = _conn.execute(
                    "SELECT * FROM subs WHERE user_id=? AND active=1 AND expires_at>? "
                    "ORDER BY expires_at DESC LIMIT 1", (referrer_uid, now)
                ).fetchone()
                if sub is None:
                    sub = _conn.execute(
                        "SELECT * FROM subs WHERE user_id=? ORDER BY expires_at DESC LIMIT 1",
                        (referrer_uid,),
                    ).fetchone()
                _conn.commit()
                return sub, False, False

            _conn.execute("INSERT INTO kv(key, value) VALUES(?,?)", (marker_key, str(referrer_uid)))
            sub = _conn.execute(
                "SELECT * FROM subs WHERE user_id=? AND active=1 AND expires_at>? "
                "ORDER BY expires_at DESC LIMIT 1", (referrer_uid, now)
            ).fetchone()
            created_new_sub = sub is None
            if sub:
                new_expiry = iso(parse(sub["expires_at"]) + timedelta(days=days))
                _conn.execute("UPDATE subs SET expires_at=?, reminded_at=NULL WHERE id=?",
                              (new_expiry, sub["id"]))
                if str(sub["plan_id"]).lower() == TRIAL_PLAN_ID:
                    _conn.execute("UPDATE users SET trial_expires_at=? WHERE id=?", (new_expiry, referrer_uid))
                sub = _conn.execute("SELECT * FROM subs WHERE id=?", (sub["id"],)).fetchone()
            else:
                # Retain expired rows as history, but start a fresh active Basic grant.
                _conn.execute("UPDATE subs SET active=0 WHERE user_id=? AND active=1 AND expires_at<=?",
                              (referrer_uid, now))
                _conn.execute(
                    "INSERT INTO subs(user_id, plan_id, devices, order_id, key_text, key_file_id, "
                    "activated_at, expires_at) VALUES(?,?,?,?,?,?,?,?)",
                    (referrer_uid, fallback_plan_id, int(fallback_devices), None, None, None,
                     now, iso(now_dt + timedelta(days=days))),
                )
                sub_id = _conn.execute("SELECT last_insert_rowid()").fetchone()[0]
                sub = _conn.execute("SELECT * FROM subs WHERE id=?", (sub_id,)).fetchone()
            _conn.commit()
            _dirty = True
            return sub, True, created_new_sub
        except Exception:
            _conn.rollback()
            raise


def apply_referral_contest_prize(uid: int, contest_id: str, days: int = 90,
                                 prize_plan_id: str = "p90", prize_devices: int = 3):
    """Apply one Premium contest prize atomically; upgrade and extend active access or create Premium."""
    global _dirty
    uid, days = int(uid), int(days)
    contest_id = str(contest_id or "").strip()
    if not contest_id or days <= 0:
        return None, False, False
    now_dt = utcnow()
    now = iso(now_dt)
    marker_key = f"ref_contest_prize:{contest_id}:{uid}"
    with _lock:
        _conn.execute("BEGIN IMMEDIATE")
        try:
            if _conn.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone() is None:
                _conn.rollback()
                return None, False, False
            claimed = _conn.execute("SELECT 1 FROM kv WHERE key=?", (marker_key,)).fetchone()
            if claimed:
                sub = _conn.execute(
                    "SELECT * FROM subs WHERE user_id=? AND active=1 AND expires_at>? "
                    "ORDER BY expires_at DESC LIMIT 1", (uid, now)
                ).fetchone()
                if sub is None:
                    sub = _conn.execute(
                        "SELECT * FROM subs WHERE user_id=? ORDER BY expires_at DESC LIMIT 1", (uid,)
                    ).fetchone()
                _conn.commit()
                return sub, False, False

            _conn.execute("INSERT INTO kv(key, value) VALUES(?,?)", (marker_key, contest_id))
            sub = _conn.execute(
                "SELECT * FROM subs WHERE user_id=? AND active=1 AND expires_at>? "
                "ORDER BY expires_at DESC LIMIT 1", (uid, now)
            ).fetchone()
            created_new_sub = sub is None
            if sub:
                new_expiry = iso(parse(sub["expires_at"]) + timedelta(days=days))
                # Prize is Premium: upgrade Basic immediately, add 90 days, and retain purchased device slots.
                premium_devices = max(int(sub["devices"] or 0), int(prize_devices))
                _conn.execute("UPDATE subs SET plan_id=?, devices=?, expires_at=?, reminded_at=NULL WHERE id=?",
                              (prize_plan_id, premium_devices, new_expiry, sub["id"]))
                sub = _conn.execute("SELECT * FROM subs WHERE id=?", (sub["id"],)).fetchone()
            else:
                _conn.execute("UPDATE subs SET active=0 WHERE user_id=? AND active=1 AND expires_at<=?",
                              (uid, now))
                _conn.execute(
                    "INSERT INTO subs(user_id, plan_id, devices, order_id, key_text, key_file_id, "
                    "activated_at, expires_at) VALUES(?,?,?,?,?,?,?,?)",
                    (uid, prize_plan_id, int(prize_devices), None, None, None,
                     now, iso(now_dt + timedelta(days=days))),
                )
                sub_id = _conn.execute("SELECT last_insert_rowid()").fetchone()[0]
                sub = _conn.execute("SELECT * FROM subs WHERE id=?", (sub_id,)).fetchone()
            _conn.commit()
            _dirty = True
            return sub, True, created_new_sub
        except Exception:
            _conn.rollback()
            raise


def create_or_extend_sub(uid: int, plan_id: str, days: int, devices: int, order_id: int | None,
                         key_text: str | None, key_file_id: str | None):
    """Активная подписка есть — продлеваем её, иначе создаём новую."""
    now = utcnow()
    cur = get_active_sub(uid)
    if cur:
        new_exp = parse(cur["expires_at"]) + timedelta(days=days)
        _q("UPDATE subs SET plan_id=?, devices=?, expires_at=?, order_id=COALESCE(?, order_id), "
           "key_text=COALESCE(?, key_text), key_file_id=COALESCE(?, key_file_id), reminded_at=NULL WHERE id=?",
           plan_id, devices, iso(new_exp), order_id, key_text, key_file_id, cur["id"])
    else:
        _q("INSERT INTO subs(user_id, plan_id, devices, order_id, key_text, key_file_id, activated_at, expires_at) "
           "VALUES(?,?,?,?,?,?,?,?)",
           uid, plan_id, devices, order_id, key_text, key_file_id, iso(now), iso(now + timedelta(days=days)))
    return get_active_sub(uid)


def create_or_extend_sub_once(uid: int, plan_id: str, days: int, devices: int, order_id: int,
                              key_text: str | None, key_file_id: str | None):
    """Применить покупку к подписке строго один раз, атомарно с маркером заказа в kv."""
    global _dirty
    marker_key = f"paid_sub_order:{int(order_id)}"
    now_dt = utcnow()
    now = iso(now_dt)
    with _lock:
        marker = _conn.execute("SELECT 1 FROM kv WHERE key=?", (marker_key,)).fetchone()
        if marker:
            sub = _conn.execute(
                "SELECT * FROM subs WHERE user_id=? AND active=1 AND expires_at>? "
                "ORDER BY expires_at DESC LIMIT 1", (int(uid), now)
            ).fetchone()
            if sub is None:
                sub = _conn.execute(
                    "SELECT * FROM subs WHERE user_id=? ORDER BY expires_at DESC LIMIT 1", (int(uid),)
                ).fetchone()
            return sub, True

        cur = _conn.execute(
            "SELECT * FROM subs WHERE user_id=? AND active=1 AND expires_at>? "
            "ORDER BY expires_at DESC LIMIT 1", (int(uid), now)
        ).fetchone()
        if cur:
            new_exp = parse(cur["expires_at"]) + timedelta(days=int(days))
            _conn.execute(
                "UPDATE subs SET plan_id=?, devices=?, expires_at=?, order_id=COALESCE(?, order_id), "
                "key_text=COALESCE(?, key_text), key_file_id=COALESCE(?, key_file_id), reminded_at=NULL WHERE id=?",
                (plan_id, int(devices), iso(new_exp), int(order_id), key_text, key_file_id, cur["id"])
            )
            sub_id = cur["id"]
        else:
            cur = _conn.execute(
                "INSERT INTO subs(user_id, plan_id, devices, order_id, key_text, key_file_id, activated_at, expires_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (int(uid), plan_id, int(devices), int(order_id), key_text, key_file_id,
                 now, iso(now_dt + timedelta(days=int(days))))
            )
            sub_id = cur.lastrowid
        _conn.execute("INSERT INTO kv(key, value) VALUES(?,?)", (marker_key, now))
        if str(plan_id).lower() != "trial48":
            _conn.execute("DELETE FROM kv WHERE key=?", (f"trial_pending:{int(uid)}",))
        sub = _conn.execute("SELECT * FROM subs WHERE id=?", (sub_id,)).fetchone()
        _conn.commit()
        _dirty = True
        return sub, False


def set_sub_key(uid: int, key_text: str) -> None:
    """Запомнить ключ (ссылку подписки) для активной подписки пользователя."""
    cur = _one("SELECT id FROM subs WHERE user_id=? AND active=1 ORDER BY id DESC LIMIT 1", uid)
    if cur:
        _q("UPDATE subs SET key_text=?, key_file_id=NULL WHERE id=?", key_text, cur["id"])


def set_sub_hy2(uid: int, hy2_text: str | None) -> None:
    """Ссылка Hysteria2 для активной подписки Premium в Нидерландах; None — убрать."""
    cur = _one("SELECT id FROM subs WHERE user_id=? AND active=1 ORDER BY id DESC LIMIT 1", uid)
    if cur:
        _q("UPDATE subs SET hy2_text=? WHERE id=?", hy2_text, cur["id"])


def set_sub_hy2_de(uid: int, hy2_text: str | None) -> None:
    """Ссылка Hysteria2 для активной подписки Premium в Германии; None — убрать."""
    cur = _one("SELECT id FROM subs WHERE user_id=? AND active=1 ORDER BY id DESC LIMIT 1", uid)
    if cur:
        _q("UPDATE subs SET hy2_text_de=? WHERE id=?", hy2_text, cur["id"])


def row_get(row, key: str):
    """Значение колонки из sqlite3.Row или dict; нет колонки — None (старые строки/фейки в тестах)."""
    try:
        return row[key]
    except (KeyError, IndexError):
        return None


def deactivate_user_subs(uid: int) -> int:
    """Погасить все активные подписки пользователя (возврат/чарджбек, /revoke). Возвращает число строк."""
    cur = _q("UPDATE subs SET active=0 WHERE user_id=? AND active=1", uid)
    return cur.rowcount if cur is not None else 0


def add_days(uid: int, days: int) -> None:
    cur = get_active_sub(uid)
    if cur:
        _q("UPDATE subs SET expires_at=?, reminded_at=NULL WHERE id=?",
           iso(parse(cur["expires_at"]) + timedelta(days=days)), cur["id"])


def set_active_sub_devices(uid: int, devices: int) -> int | None:
    """Установить число устройств активной подписки; используется для приведения старых строк к лимитам тарифа."""
    cur = get_active_sub(uid)
    if not cur:
        return None
    devices = max(1, int(devices))
    if int(cur["devices"]) != devices:
        _q("UPDATE subs SET devices=? WHERE id=?", devices, cur["id"])
    return devices


def add_devices(uid: int, delta: int = 1, maximum: int | None = None) -> int | None:
    """Возвращает новое число устройств или None, если активной подписки нет."""
    cur = get_active_sub(uid)
    if not cur:
        return None
    devices = cur["devices"] + delta
    if maximum is not None:
        devices = min(devices, maximum)
    _q("UPDATE subs SET devices=? WHERE id=?", devices, cur["id"])
    return devices


def add_devices_once(uid: int, order_id: int, delta: int = 1,
                     maximum: int | None = None) -> int | None:
    """Начислить add-on заказа один раз; devices и маркер фиксируются одной SQLite-транзакцией."""
    global _dirty
    marker_key = f"device_addon_order:{int(order_id)}"
    now = iso(utcnow())
    with _lock:
        sub = _conn.execute(
            "SELECT id, devices FROM subs WHERE user_id=? AND active=1 AND expires_at>? "
            "ORDER BY expires_at DESC LIMIT 1", (int(uid), now)
        ).fetchone()
        if not sub:
            return None
        marker = _conn.execute("SELECT 1 FROM kv WHERE key=?", (marker_key,)).fetchone()
        if marker:
            return int(sub["devices"])
        devices = int(sub["devices"]) + int(delta)
        if maximum is not None:
            devices = min(devices, int(maximum))
        _conn.execute("UPDATE subs SET devices=? WHERE id=?", (devices, sub["id"]))
        _conn.execute("INSERT INTO kv(key, value) VALUES(?,?)", (marker_key, now))
        _conn.commit()
        _dirty = True
        return devices


def subs_expiring_within(days: int):
    now = utcnow()
    from config import TRIAL_PLAN_ID
    return _all("SELECT * FROM subs WHERE active=1 AND plan_id<>? AND expires_at>? AND expires_at<=? "
                "AND reminded_at IS NULL", TRIAL_PLAN_ID, iso(now), iso(now + timedelta(days=days)))


def mark_reminded(sid: int) -> None:
    _q("UPDATE subs SET reminded_at=? WHERE id=?", iso(utcnow()), sid)


def deactivate_expired():
    now = iso(utcnow())
    rows = _all("SELECT * FROM subs WHERE active=1 AND expires_at<=?", now)
    for r in rows:
        _q("UPDATE subs SET active=0 WHERE id=?", r["id"])
    return rows
