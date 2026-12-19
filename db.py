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
    banned     INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS orders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    plan_id     TEXT NOT NULL,
    amount      INTEGER NOT NULL,
    status      TEXT NOT NULL,   -- new | awaiting | paid | issued | rejected | canceled | expired
    via         TEXT NOT NULL DEFAULT 'manual',   -- rollypay | rollypay_test | manual | gift
    payment_id  TEXT,
    created_at  TEXT NOT NULL,
    paid_at     TEXT,
    decided_by  INTEGER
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
                      "ALTER TABLE orders ADD COLUMN promo_code TEXT",
                      "ALTER TABLE orders ADD COLUMN promo_days INTEGER NOT NULL DEFAULT 0",
                      "ALTER TABLE subs ADD COLUMN hy2_text TEXT",
                      "ALTER TABLE subs ADD COLUMN hy2_text_de TEXT",):
            try:
                _conn.execute(stmt)
            except sqlite3.OperationalError:
                pass  # колонка уже есть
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
def create_order(uid: int, plan_id: str, amount: int, via: str = "manual") -> int:
    cur = _q("INSERT INTO orders(user_id, plan_id, amount, status, via, created_at) VALUES(?,?,?,?,?,?)",
             uid, plan_id, amount, "new", via, iso(utcnow()))
    return cur.lastrowid


def get_order(oid: int):
    return _one("SELECT * FROM orders WHERE id=?", oid)


def find_open_order(uid: int, plan_id: str):
    return _one("SELECT * FROM orders WHERE user_id=? AND plan_id=? AND status='new' ORDER BY id DESC LIMIT 1",
                uid, plan_id)


def set_order_status(oid: int, status: str, admin_id: int | None = None) -> None:
    paid_at = iso(utcnow()) if status == "paid" else None
    _q("UPDATE orders SET status=?, decided_by=?, paid_at=COALESCE(?, paid_at) WHERE id=?",
       status, admin_id, paid_at, oid)


def set_payment_id(oid: int, payment_id: str) -> None:
    _q("UPDATE orders SET payment_id=? WHERE id=?", payment_id, oid)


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
        "active_subs": _one("SELECT COUNT(*) c FROM subs WHERE active=1 AND expires_at>?", iso(utcnow()))["c"],
    }
    for r in _all("SELECT status, COUNT(*) c, COALESCE(SUM(amount),0) s FROM orders GROUP BY status"):
        out["orders"][r["status"]] = r["c"]
        if r["status"] in ("paid", "issued"):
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


def get_user_referrer(uid: int) -> int | None:
    row = _one("SELECT ref_by FROM users WHERE id=?", int(uid))
    return int(row["ref_by"]) if row and row["ref_by"] is not None else None


def apply_referral_signup_bonus(invited_uid: int, referrer_uid: int, days: int,
                                fallback_plan_id: str = "trial", fallback_devices: int = 1):
    """Apply one immediate signup bonus atomically; return (subscription, awarded, created_new_sub)."""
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
                                 fallback_plan_id: str = "b90", fallback_devices: int = 1):
    """Apply one contest prize atomically; keep an active plan/devices or create a Basic grant."""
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
                _conn.execute("UPDATE subs SET expires_at=?, reminded_at=NULL WHERE id=?",
                              (new_expiry, sub["id"]))
                sub = _conn.execute("SELECT * FROM subs WHERE id=?", (sub["id"],)).fetchone()
            else:
                _conn.execute("UPDATE subs SET active=0 WHERE user_id=? AND active=1 AND expires_at<=?",
                              (uid, now))
                _conn.execute(
                    "INSERT INTO subs(user_id, plan_id, devices, order_id, key_text, key_file_id, "
                    "activated_at, expires_at) VALUES(?,?,?,?,?,?,?,?)",
                    (uid, fallback_plan_id, int(fallback_devices), None, None, None,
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
    return _all("SELECT * FROM subs WHERE active=1 AND expires_at>? AND expires_at<=? AND reminded_at IS NULL",
                iso(now), iso(now + timedelta(days=days)))


def mark_reminded(sid: int) -> None:
    _q("UPDATE subs SET reminded_at=? WHERE id=?", iso(utcnow()), sid)


def deactivate_expired():
    now = iso(utcnow())
    rows = _all("SELECT * FROM subs WHERE active=1 AND expires_at<=?", now)
    for r in rows:
        _q("UPDATE subs SET active=0 WHERE id=?", r["id"])
    return rows
