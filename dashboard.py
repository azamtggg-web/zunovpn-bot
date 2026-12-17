# -*- coding: utf-8 -*-
"""Живая панель владельца: статистика бота (рабочая БД) и VPN-панели Remnawave API v3.
Маршруты: GET /dashboard, POST /dashboard/login, POST /dashboard/logout,
          GET /dashboard/data[?tab=&q=&days=], GET /dashboard/export?type=
Защита: пароль DASHBOARD_PASSWORD + подписанная HMAC сессия в HttpOnly-cookie; перебор блокируется по IP.
start_sampler() — фоновый сбор метрик сервера раз в минуту (кольцевой буфер в памяти, ~24 ч)."""
import asyncio
import csv
import hashlib
import hmac
import html
import io
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from aiohttp import web

import db
import remnawave
from config import (ADMIN_API_SECRET, BRAND, DASHBOARD_PASSWORD, DISPLAY_TZ, REMNAWAVE_URL,
                    PLAN_BY_ID, PLANS, TIERS)

COOKIE = "zuno_dash"
_TTL = 7 * 86400
_fail: dict[str, deque] = defaultdict(deque)
_MAX_FAILS = 5
_FAIL_WINDOW = 900
_tz = ZoneInfo(DISPLAY_TZ)

# ── кольцевой буфер метрик сервера (1 точка/мин, ~24 ч) ──────────────────────
_HIST = 1440
hist_ts: deque = deque(maxlen=_HIST)
hist_mem: deque = deque(maxlen=_HIST)
hist_online: deque = deque(maxlen=_HIST)
_server_ok: bool | None = None     # последнее известное состояние VPN-сервера


def last_server_ok() -> bool | None:
    """True/False — сервер доступен/недоступен, None — ещё не проверяли. Использует channel.watch_loop."""
    return _server_ok


def enabled() -> bool:
    return bool(DASHBOARD_PASSWORD and ADMIN_API_SECRET)


# ── сессия ───────────────────────────────────────────────────────────────────
def _key() -> bytes:
    return hmac.new(ADMIN_API_SECRET.encode(), b"zuno-dashboard-session", hashlib.sha256).digest()


def _sign(exp: int) -> str:
    return hmac.new(_key(), str(exp).encode(), hashlib.sha256).hexdigest()


def make_token() -> str:
    exp = int(time.time()) + _TTL
    return f"{exp}.{_sign(exp)}"


def check_token(tok: str) -> bool:
    try:
        exp, sig = tok.split(".", 1)
        if int(exp) < int(time.time()):
            return False
        return hmac.compare_digest(sig, _sign(int(exp)))
    except Exception:
        return False


def _ip(request: web.Request) -> str:
    xff = request.headers.get("X-Forwarded-For", "")
    return xff.split(",")[-1].strip() if xff else (request.remote or "?")


def _blocked(ip: str) -> bool:
    now = time.monotonic()
    q = _fail[ip]
    while q and now - q[0] > _FAIL_WINDOW:
        q.popleft()
    return len(q) >= _MAX_FAILS


# ── утилиты ──────────────────────────────────────────────────────────────────
def _pct(cur, total):
    return round(cur * 100 / total, 1) if total else 0


def _hum(b) -> str:
    b = float(b or 0)
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if abs(b) < 1024:
            return f"{int(b)} {unit}" if unit == "Б" else f"{b:.1f} {unit}"
        b /= 1024
    return f"{b:.1f} ПБ"


def _plan_name(pid: str, short: bool = False) -> str:
    if pid in PLAN_BY_ID:
        p = PLAN_BY_ID[pid]
        tier = TIERS.get(p.tier)
        mark = tier.emoji if tier else ""
        return f"{p.days} дн." if short else f"{mark} {p.title}".strip()
    return pid


async def _latency() -> tuple[bool, int | None]:
    from urllib.parse import urlparse
    if not REMNAWAVE_URL:
        return False, None
    u = urlparse(REMNAWAVE_URL)
    host, port = u.hostname, u.port or (443 if u.scheme == "https" else 80)
    t0 = time.monotonic()
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=6)
        writer.close()
        return True, int((time.monotonic() - t0) * 1000)
    except Exception:
        return False, None


# ── VPN: снимок панели ───────────────────────────────────────────────────────
async def _vpn(full: bool = True) -> dict:
    out: dict = {"ok": False, "users": [], "history": [], "rx": None, "tx": None,
                 "rx_speed": None, "tx_speed": None, "cpu": None}
    reachable, latency_ms = await _latency()
    out["latency_ms"] = latency_ms
    if hist_ts:
        out["history"] = [{
            "ts": datetime.fromtimestamp(t, _tz).strftime("%H:%M"),
            "mem": m, "online": o,
        } for t, m, o in zip(hist_ts, hist_mem, hist_online)][-120:]
    if not reachable or not remnawave.enabled():
        return out
    try:
        panel = remnawave.client()
        stats = await panel.system_stats()
        if not isinstance(stats, dict):
            raise RuntimeError("Remnawave /api/system/stats вернул неожиданный ответ")
        try:
            metadata = await panel.metadata()
        except Exception:
            metadata = {}

        cpu = stats.get("cpu") or {}
        memory = stats.get("memory") or {}
        users_stats = stats.get("users") or {}
        status_counts = users_stats.get("statusCounts") or {}
        online_stats = stats.get("onlineStats") or {}
        node_stats = stats.get("nodes") or {}
        total = int(users_stats.get("totalUsers") or 0)
        online = online_stats.get("onlineNow")
        if online is None:
            online = node_stats.get("totalOnline") or 0
        mem_used = int(memory.get("used") or 0)
        mem_total = int(memory.get("total") or 0)
        out.update(
            ok=True,
            version=metadata.get("version") if isinstance(metadata, dict) else None,
            cores=cpu.get("cores"),
            mem_used=mem_used,
            mem_total=mem_total,
            mem_pct=_pct(mem_used, mem_total),
            total=total,
            online=int(online or 0),
            active=int(status_counts.get("ACTIVE") or status_counts.get("active") or 0),
            limited=int(status_counts.get("LIMITED") or status_counts.get("limited") or 0),
            expired=int(status_counts.get("EXPIRED") or status_counts.get("expired") or 0),
            disabled=int(status_counts.get("DISABLED") or status_counts.get("disabled") or 0),
            on_hold=0,
        )
        if full:
            us = await panel.all_users()
            us.sort(key=lambda u: int(((u.get("userTraffic") or {}).get("usedTrafficBytes")) or 0), reverse=True)
            out["users"] = [{
                "name": u.get("username"), "status": u.get("status"),
                "used": int(((u.get("userTraffic") or {}).get("usedTrafficBytes")) or 0),
                "limit": int(u.get("trafficLimitBytes") or 0),
                "online": bool(((u.get("userTraffic") or {}).get("onlineAt"))),
                "expire": u.get("expireAt"),
            } for u in us]
    except Exception as e:
        out["ok"] = False
        out["error"] = str(e)[:140]
    return out


async def sampler_loop(interval: int = 60) -> None:
    """Фоновый сбор доступных метрик Remnawave: память и онлайн."""
    while True:
        try:
            global _server_ok
            v = await _vpn(full=False)
            _server_ok = bool(v.get("ok"))
            if v.get("ok"):
                hist_ts.append(int(time.time()))
                hist_mem.append(round(float(v.get("mem_pct") or 0), 1))
                hist_online.append(int(v.get("online") or 0))
        except Exception:
            pass
        await asyncio.sleep(interval)


# ── бот: аналитика из БД ────────────────────────────────────────────────────
def _bot(days: int, q: str) -> dict:
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    d1 = (now - timedelta(days=1)).isoformat()
    d7 = (now - timedelta(days=7)).isoformat()
    dN = (now - timedelta(days=days)).isoformat()
    today = datetime.now(_tz).date()

    def one(sql, *a):
        return db._one(sql, *a)

    def all_(sql, *a):
        return db._all(sql, *a)

    # ── воронка и деньги ──
    users_total = one("SELECT COUNT(*) c FROM users")["c"]
    banned = one("SELECT COUNT(*) c FROM users WHERE banned=1")["c"]
    users_24 = one("SELECT COUNT(*) c FROM users WHERE created_at>?", d1)["c"]
    users_7 = one("SELECT COUNT(*) c FROM users WHERE created_at>?", d7)["c"]
    active = one("SELECT COUNT(*) c FROM subs WHERE active=1 AND expires_at>?", now_iso)["c"]
    sub_users = one("SELECT COUNT(DISTINCT user_id) c FROM subs")["c"]
    ordered_users = one("SELECT COUNT(DISTINCT user_id) c FROM orders")["c"]

    paid_where = "status IN ('paid','issued')"
    revenue_total = one(f"SELECT COALESCE(SUM(amount),0) s FROM orders WHERE {paid_where}")["s"]
    revenue_7 = one(f"SELECT COALESCE(SUM(amount),0) s FROM orders WHERE {paid_where} AND COALESCE(paid_at,created_at)>?", d7)["s"]
    revenue_N = one(f"SELECT COALESCE(SUM(amount),0) s FROM orders WHERE {paid_where} AND COALESCE(paid_at,created_at)>?", dN)["s"]
    paid_cnt = one(f"SELECT COUNT(*) c FROM orders WHERE {paid_where}")["c"]
    paying_users = one(f"SELECT COUNT(DISTINCT user_id) c FROM orders WHERE {paid_where}")["c"]
    repeat_users = one(f"SELECT COUNT(*) c FROM (SELECT user_id FROM orders WHERE {paid_where} "
                       "GROUP BY user_id HAVING COUNT(*)>1)")["c"]
    addons = one(f"SELECT COUNT(*) c FROM orders WHERE plan_id='dev1' AND {paid_where}")["c"]
    addon_rev = one(f"SELECT COALESCE(SUM(amount),0) s FROM orders WHERE plan_id='dev1' AND {paid_where}")["s"]
    await_money = one("SELECT COUNT(*) c, COALESCE(SUM(amount),0) s FROM orders WHERE status IN ('awaiting','new')")
    orders = {r["status"]: r["c"] for r in all_("SELECT status, COUNT(*) c FROM orders GROUP BY status")}

    # ── рефералы ──
    referred = one("SELECT COUNT(*) c FROM users WHERE ref_by IS NOT NULL")["c"]
    top_refs = [{"who": r["username"] or str(r["id"]), "n": r["n"]}
                for r in all_("SELECT u.id, u.username, COUNT(*) n FROM users r "
                              "JOIN users u ON u.id=r.ref_by WHERE r.ref_by IS NOT NULL "
                              "GROUP BY r.ref_by ORDER BY n DESC LIMIT 5")]

    # ── языки ──
    langs = {r["lang"]: r["c"] for r in all_("SELECT lang, COUNT(*) c FROM users GROUP BY lang")}

    # ── тарифы ──
    plans = {"basic": 0, "premium": 0}
    plan_rows = []
    for r in all_("SELECT plan_id, COUNT(*) c, COALESCE(SUM(amount),0) s FROM orders "
                  f"WHERE {paid_where} GROUP BY plan_id ORDER BY s DESC"):
        plan_rows.append({"plan": r["plan_id"], "title": _plan_name(r["plan_id"]),
                          "n": r["c"], "sum": r["s"]})
    for r in all_("SELECT plan_id, COUNT(*) c FROM subs WHERE active=1 AND expires_at>? GROUP BY plan_id", now_iso):
        p = PLAN_BY_ID.get(r["plan_id"])
        if p and p.tier in plans:
            plans[p.tier] += r["c"]

    # ── почасовая активность сегодня ──
    hour_counts = [0] * 24
    start_local = datetime.combine(today, datetime.min.time(), tzinfo=_tz)
    start_iso = start_local.astimezone(timezone.utc).isoformat()
    for r in all_("SELECT created_at FROM users WHERE created_at>=?", start_iso):
        try:
            h = datetime.fromisoformat(r["created_at"]).astimezone(_tz).hour
            hour_counts[h] += 1
        except Exception:
            pass

    # ── ряды по дням ──
    by_day = {i: {"users": 0, "revenue": 0, "orders": 0} for i in range(days)}

    def idx(iso: str):
        try:
            k = (today - datetime.fromisoformat(iso).astimezone(_tz).date()).days
        except Exception:
            return None
        return k if 0 <= k < days else None

    for r in all_("SELECT created_at FROM users WHERE created_at>?", dN):
        i = idx(r["created_at"])
        if i is not None:
            by_day[i]["users"] += 1
    for r in all_(f"SELECT amount, COALESCE(paid_at,created_at) ts FROM orders WHERE {paid_where} "
                  "AND COALESCE(paid_at,created_at)>?", dN):
        i = idx(r["ts"])
        if i is not None:
            by_day[i]["revenue"] += r["amount"]
            by_day[i]["orders"] += 1
    series = [{"d": (today - timedelta(days=i)).strftime("%d.%m"), **by_day[i]} for i in range(days - 1, -1, -1)]

    # ── таблицы ──
    q = (q or "").strip()
    cond, args = "", []
    if q:
        cond = "AND (u.username LIKE ? OR CAST(u.id AS TEXT) LIKE ? OR u.first_name LIKE ?)"
        like = f"%{q}%"
        args += [like, like, like]
    users = [{
        "id": r["id"], "username": r["username"], "name": r["first_name"],
        "created": r["created_at"], "lang": r["lang"], "banned": bool(r["banned"]),
        "ref_by": r["ref_by"], "paid": r["paid"], "spent": r["spent"],
        "sub": _plan_name(r["plan_id"], short=True) if r["plan_id"] else None,
        "until": (r["expires_at"] or "")[:10] if r["plan_id"] else None,
        "active": bool(r["plan_id"]),
    } for r in all_(
        "SELECT u.*, (SELECT COUNT(*) FROM orders o WHERE o.user_id=u.id AND o.status IN ('paid','issued')) paid, "
        "(SELECT COALESCE(SUM(amount),0) FROM orders o WHERE o.user_id=u.id AND o.status IN ('paid','issued')) spent, "
        "(SELECT s.plan_id FROM subs s WHERE s.user_id=u.id AND s.active=1 AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1) plan_id, "
        "(SELECT s.expires_at FROM subs s WHERE s.user_id=u.id AND s.active=1 AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1) expires_at "
        "FROM users u WHERE 1=1 " + cond + " ORDER BY u.created_at DESC LIMIT 300", now_iso, now_iso, *args)]

    orders_rows = [{
        "id": r["id"], "who": r["username"] or str(r["user_id"]), "uid": r["user_id"],
        "plan": _plan_name(r["plan_id"]), "amount": r["amount"], "status": r["status"],
        "via": r["via"], "created": r["created_at"], "paid_at": r["paid_at"],
    } for r in all_("SELECT o.*, u.username FROM orders o LEFT JOIN users u ON u.id=o.user_id "
                    "ORDER BY o.id DESC LIMIT 300")]

    subs_rows = [{
        "who": r["username"] or str(r["user_id"]), "uid": r["user_id"],
        "plan": _plan_name(r["plan_id"]), "devices": r["devices"],
        "activated": r["activated_at"][:16].replace("T", " "), "until": r["expires_at"][:10],
        "days_left": max(0, (datetime.fromisoformat(r["expires_at"]).astimezone(_tz).date() - today).days),
        "active": bool(r["active"]) and r["expires_at"] > now_iso, "has_key": bool(r["key_text"]),
    } for r in all_("SELECT s.*, u.username FROM subs s LEFT JOIN users u ON u.id=s.user_id "
                    "ORDER BY s.id DESC LIMIT 300")]

    # ── события ──
    events = [{"t": r["created_at"], "kind": "order", "id": r["id"], "who": r["username"] or str(r["user_id"]),
               "plan": _plan_name(r["plan_id"]), "amount": r["amount"], "status": r["status"]}
              for r in all_("SELECT o.id, o.user_id, o.plan_id, o.amount, o.status, o.created_at, u.username "
                            "FROM orders o LEFT JOIN users u ON u.id=o.user_id ORDER BY o.id DESC LIMIT 15")]
    events += [{"t": r["created_at"], "kind": "user", "id": r["id"],
                "who": r["username"] or (r["first_name"] or str(r["id"]))}
               for r in all_("SELECT id, username, first_name, created_at FROM users ORDER BY created_at DESC LIMIT 10")]
    events.sort(key=lambda e: e["t"] or "", reverse=True)

    # ── истекающие ──
    soon = (now + timedelta(days=7)).isoformat()
    expiring = [{"who": r["username"] or str(r["user_id"]), "plan": _plan_name(r["plan_id"]),
                 "until": r["expires_at"][:10],
                 "days": max(0, (datetime.fromisoformat(r["expires_at"]).astimezone(_tz).date() - today).days)}
                for r in all_("SELECT s.plan_id, s.expires_at, u.username FROM subs s LEFT JOIN users u ON u.id=s.user_id "
                              "WHERE s.active=1 AND s.expires_at>? AND s.expires_at<=? ORDER BY s.expires_at",
                              now_iso, soon)]

    return {
        "days": days, "q": q,
        "users_total": users_total, "users_24h": users_24, "users_7d": users_7, "banned": banned,
        "active_subs": active, "sub_users": sub_users, "ordered_users": ordered_users,
        "revenue_total": revenue_total, "revenue_7d": revenue_7, "revenue_N": revenue_N,
        "paid_cnt": paid_cnt, "paying_users": paying_users, "repeat_users": repeat_users,
        "addons": addons, "addon_rev": addon_rev,
        "await_cnt": await_money["c"], "await_sum": await_money["s"],
        "avg_check": round(revenue_total / paid_cnt) if paid_cnt else 0,
        "arpu": round(revenue_total / paying_users) if paying_users else 0,
        "conv_order": _pct(ordered_users, users_total), "conv_pay": _pct(paying_users, users_total),
        "conv_active": _pct(active, users_total),
        "orders": orders, "plans": plans, "plan_rows": plan_rows, "langs": langs,
        "referred": referred, "top_refs": top_refs, "hours": hour_counts, "series": series,
        "users": users, "orders_rows": orders_rows, "subs": subs_rows,
        "events": events, "expiring": expiring,
    }


async def collect(days: int = 14, q: str = "") -> dict:
    vpn, bot = await asyncio.gather(_vpn(full=True), asyncio.to_thread(_bot, days, q))
    return {"ts": datetime.now(_tz).strftime("%d.%m.%Y %H:%M:%S"), "brand": BRAND,
            "bot": bot, "vpn": vpn}


# ── HTML ─────────────────────────────────────────────────────────────────────
_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{background:#0b0e14;color:#e6e9ef;font:14px/1.45 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;padding:16px}
a{color:#6ea8ff}
h1{font-size:18px;font-weight:650;letter-spacing:.2px}
.top{display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:10px;margin-bottom:14px}
.sub{color:#7d8597;font-size:12px;margin-top:3px}
.live{display:inline-flex;align-items:center;gap:7px;font-size:12px;color:#8b949e;margin-right:10px}
.dot{width:8px;height:8px;border-radius:50%;background:#3fb950;animation:p 2s infinite}
.dot.off{background:#f85149;animation:none}
@keyframes p{0%{box-shadow:0 0 0 0 rgba(63,185,80,.55)}70%{box-shadow:0 0 0 7px rgba(63,185,80,0)}100%{box-shadow:0 0 0 0 rgba(63,185,80,0)}}
.nav{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:14px;border-bottom:1px solid #1c2129;padding-bottom:12px}
.nav button{width:auto;background:transparent;border:1px solid transparent;color:#8b949e;font-size:13px;
font-weight:500;padding:7px 13px;border-radius:7px;cursor:pointer}
.nav button:hover{background:#151a23;color:#c9d1d9}
.nav button.on{background:#1c2740;color:#8ab4ff;border-color:#2b3a5c}
.btn{width:auto;background:#21262d;border:1px solid #2b323c;color:#c9d1d9;padding:6px 12px;border-radius:7px;
font-size:12px;cursor:pointer;text-decoration:none;display:inline-block}
.btn:hover{background:#2b323c}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:14px}
.card{background:#151a23;border:1px solid #21262d;border-radius:11px;padding:12px 13px}
.card .k{color:#7d8597;font-size:11px;margin-bottom:5px}
.card .v{font-size:20px;font-weight:650;letter-spacing:.3px}
.card .n{color:#7d8597;font-size:11px;margin-top:4px}
.card.acc{background:linear-gradient(160deg,#16233d,#151a23);border-color:#24344f}
.sect{background:#151a23;border:1px solid #21262d;border-radius:11px;padding:14px;margin-bottom:14px}
.sect h2{font-size:12px;font-weight:600;color:#9aa4b2;text-transform:uppercase;letter-spacing:.6px;margin-bottom:12px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.three{display:grid;grid-template-columns:1fr 1fr 1fr;gap:14px}
@media(max-width:900px){.three{grid-template-columns:1fr}}
@media(max-width:720px){.two{grid-template-columns:1fr}.grid{grid-template-columns:repeat(2,1fr)}}
.bars{display:flex;align-items:flex-end;gap:3px;height:96px}
.bar{flex:1;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;gap:3px;min-width:0}
.bar i{width:100%;background:linear-gradient(180deg,#4c8dff,#2f6fe0);border-radius:3px 3px 0 0;min-height:2px}
.bar.g i{background:linear-gradient(180deg,#3fb950,#2c9240)}
.bar b{font-size:9.5px;color:#6e7681;font-weight:400;white-space:nowrap;overflow:hidden}
.row{display:flex;justify-content:space-between;gap:12px;padding:6px 0;border-bottom:1px solid #1c2129;font-size:12.6px}
.row:last-child{border-bottom:none}
.row .r{color:#8b949e;text-align:right;flex-shrink:0}
.mh{height:5px;background:#21262d;border-radius:3px;overflow:hidden;margin-top:5px}
.mh i{display:block;height:100%;background:#4c8dff;border-radius:3px}
.mh.g i{background:#3fb950}.mh.y i{background:#d29922}.mh.r i{background:#f85149}
table{width:100%;border-collapse:collapse;font-size:12.4px}
th{text-align:left;color:#7d8597;font-weight:500;font-size:11px;padding:6px;border-bottom:1px solid #21262d;
position:sticky;top:0;background:#151a23;cursor:pointer;white-space:nowrap}
th:hover{color:#c9d1d9}
td{padding:6px;border-bottom:1px solid #1c2129;vertical-align:top}
tr:last-child td{border-bottom:none}
tbody tr:hover{background:#1a2029}
code{background:#0b0e14;padding:1px 5px;border-radius:4px;font-size:11.6px;color:#a8d0ff}
.pill{display:inline-block;padding:1px 7px;border-radius:20px;font-size:10.6px;background:#21262d;color:#9aa4b2;white-space:nowrap}
.pill.g{background:rgba(63,185,80,.14);color:#3fb950}.pill.y{background:rgba(210,153,34,.14);color:#d29922}
.pill.r{background:rgba(248,81,73,.14);color:#f85149}.pill.b{background:rgba(76,141,255,.14);color:#6ea8ff}
.wrap{overflow-x:auto;max-height:420px;overflow-y:auto}
.form{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:12px}
input,select{background:#0b0e14;border:1px solid #2b323c;border-radius:7px;color:#e6e9ef;
font-size:13px;padding:7px 10px;outline:none}
input:focus,select:focus{border-color:#4c8dff}
input.srch{flex:1;min-width:160px}
.muted{color:#6e7681;font-size:12px}
.funnel{display:flex;flex-direction:column;gap:8px}
.fstep{display:flex;align-items:center;gap:10px;font-size:12.4px}
.fbar{height:22px;background:linear-gradient(90deg,#2f6fe0,#4c8dff);border-radius:4px;min-width:3px}
.fstep span{flex:0 0 168px;color:#9aa4b2}
.empty{color:#6e7681;font-size:12.4px;padding:8px 0}
.tab{display:none}.tab.on{display:block}
form.login{max-width:330px;margin:12vh auto;background:#151a23;border:1px solid #21262d;border-radius:13px;padding:26px}
form.login h1{margin-bottom:6px}form.login p{color:#7d8597;font-size:12.5px;margin-bottom:18px}
form.login input{width:100%;padding:11px 12px;font-size:14px;margin-bottom:12px}
form.login button{width:100%;padding:11px;background:#2f6fe0;border:none;border-radius:8px;color:#fff;
font-size:14px;font-weight:600;cursor:pointer}
form.login button:hover{background:#3a7cf0}
.err{color:#f85149;font-size:12.5px;margin-bottom:12px}
.out{font-size:12px;color:#7d8597;text-decoration:none;border:1px solid #21262d;padding:6px 11px;border-radius:7px}
svg{display:block;width:100%;height:150px}
.legend{display:flex;gap:14px;font-size:11.5px;color:#8b949e;margin-top:8px;flex-wrap:wrap}
.legend i{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:5px}
"""


def _page(body: str, title: str) -> str:
    return (f"<!doctype html><html lang=ru><head><meta charset=utf-8>"
            f"<meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<meta name=robots content='noindex,nofollow,noarchive'>"
            f"<title>{html.escape(title)}</title><style>{_CSS}</style></head><body>{body}</body></html>")


def login_page(err: str = "") -> str:
    e = f"<div class=err>{html.escape(err)}</div>" if err else ""
    return _page(
        f"<form class=login method=post action=/dashboard/login autocomplete=off>"
        f"<h1>{html.escape(BRAND)} · панель</h1>"
        f"<p>Введите пароль для доступа к живой статистике.</p>{e}"
        f"<input type=password name=password placeholder='Пароль' autofocus required>"
        f"<button type=submit>Войти</button></form>", "Вход")


HTML = _page("""
<div class=top>
  <div><h1 id=brand></h1><div class=sub id=sub>Живая статистика · обновление каждые 10 секунд</div></div>
  <div style='display:flex;align-items:center;gap:8px;flex-wrap:wrap'>
    <span class=live><span class=dot id=dot></span><span id=state>подключение…</span></span>
    <select id=days class=btn onchange=reload()>
      <option value=7>7 дней</option><option value=14 selected>14 дней</option>
      <option value=30>30 дней</option><option value=90>90 дней</option>
    </select>
    <a class=btn href='/dashboard/export?type=orders'>CSV: заказы</a>
    <a class=btn href='/dashboard/export?type=users'>CSV: пользователи</a>
    <a class=out href=/dashboard/logout>Выйти</a>
  </div>
</div>

<div class=nav>
  <button class=on data-t=ov onclick="tab('ov',this)">Обзор</button>
  <button data-t=users onclick="tab('users',this)">Пользователи <span id=c_users class=muted></span></button>
  <button data-t=orders onclick="tab('orders',this)">Заказы <span id=c_orders class=muted></span></button>
  <button data-t=subs onclick="tab('subs',this)">Подписки <span id=c_subs class=muted></span></button>
  <button data-t=vpn onclick="tab('vpn',this)">VPN-сервер</button>
  <button data-t=ref onclick="tab('ref',this)">Рефералы</button>
</div>

<!-- ══ ОБЗОР ══ -->
<div class="tab on" id=tab-ov>
  <div class=grid>
    <div class="card acc"><div class=k>Пользователи бота</div><div class=v id=users_total>—</div>
      <div class=n id=users_sub>—</div></div>
    <div class=card><div class=k>Активных подписок</div><div class=v id=active>—</div><div class=n id=active_sub>—</div></div>
    <div class=card><div class=k>Выручка всего</div><div class=v id=rev>—</div><div class=n id=rev_sub>—</div></div>
    <div class=card><div class=k>Онлайн в VPN</div><div class=v id=online>—</div><div class=n id=online_sub>—</div></div>
    <div class=card><div class=k>Средний чек</div><div class=v id=avg>—</div><div class=n id=avg_sub>—</div></div>
    <div class=card><div class=k>Ждут оплаты</div><div class=v id=await>—</div><div class=n id=await_sub>—</div></div>
  </div>

  <div class=two>
    <div class=sect><h2>Новые пользователи</h2><div class=bars id=bars_u></div></div>
    <div class=sect><h2>Выручка</h2><div class=bars id=bars_r></div></div>
  </div>

  <div class=three>
    <div class=sect><h2>Воронка</h2><div class=funnel id=funnel>загрузка…</div></div>
    <div class=sect><h2>VPN-сервер</h2><div id=vpn>загрузка…</div></div>
    <div class=sect><h2>Заказы и тарифы</h2><div id=orders>загрузка…</div>
      <h2 style=margin-top:14px>Выручка по тарифам</h2><div id=planrev>загрузка…</div></div>
  </div>

  <div class=two>
    <div class=sect><h2>Активность сегодня по часам</h2><div class=bars id=bars_h></div></div>
    <div class=sect><h2>Последние события</h2><div id=events>загрузка…</div></div>
  </div>

  <div class=sect id=exp_sect style=display:none><h2>Истекают в ближайшие 7 дней</h2><div id=expiring></div></div>
</div>

<!-- ══ ПОЛЬЗОВАТЕЛИ ══ -->
<div class=tab id=tab-users>
  <div class=sect>
    <div class=form><input class=srch id=q placeholder='Поиск: ник, ID или имя…' onkeydown="if(event.key==='Enter')reload()">
    <button class=btn onclick=reload()>Найти</button><button class=btn onclick="document.getElementById('q').value='';reload()">Сброс</button>
    <span class=muted id=users_hint></span></div>
    <div class=wrap><table id=tbl_users><thead><tr>
      <th onclick=sort('users',0)>ID</th><th onclick=sort('users',1)>Пользователь</th>
      <th onclick=sort('users',2)>Регистрация</th><th onclick=sort('users',3)>Яз.</th>
      <th onclick=sort('users',4)>Подписка</th><th onclick=sort('users',5)>Действует до</th>
      <th onclick=sort('users',6)>Заказов</th><th onclick=sort('users',7)>Потрачено</th>
      <th onclick=sort('users',8)>Пригласил</th><th>Статус</th></tr></thead><tbody></tbody></table></div>
  </div>
</div>

<!-- ══ ЗАКАЗЫ ══ -->
<div class=tab id=tab-orders>
  <div class=sect>
    <div class=form><select id=ost class=btn onchange=render(last)>
      <option value=''>все статусы</option><option value=awaiting>ждёт оплаты</option>
      <option value=paid>оплачен</option><option value=issued>выдан</option>
      <option value=rejected>отклонён</option><option value=canceled>отменён</option></select>
      <span class=muted id=orders_hint></span></div>
    <div class=wrap><table id=tbl_orders><thead><tr>
      <th onclick=sort('orders',0)>№</th><th onclick=sort('orders',1)>Создан</th>
      <th onclick=sort('orders',2)>Пользователь</th><th onclick=sort('orders',3)>Тариф</th>
      <th onclick=sort('orders',4)>Сумма</th><th onclick=sort('orders',5)>Статус</th>
      <th onclick=sort('orders',6)>Способ</th><th>Оплачен</th></tr></thead><tbody></tbody></table></div>
  </div>
</div>

<!-- ══ ПОДПИСКИ ══ -->
<div class=tab id=tab-subs>
  <div class=sect>
    <div class=wrap><table id=tbl_subs><thead><tr>
      <th onclick=sort('subs',0)>Пользователь</th><th onclick=sort('subs',1)>Тариф</th>
      <th onclick=sort('subs',2)>Устройств</th><th onclick=sort('subs',3)>Активирована</th>
      <th onclick=sort('subs',4)>Истекает</th><th onclick=sort('subs',5)>Осталось</th>
      <th>Ключ</th><th>Статус</th></tr></thead><tbody></tbody></table></div>
  </div>
</div>

<!-- ══ VPN ══ -->
<div class=tab id=tab-vpn>
  <div class=two style=margin-bottom:14px>
    <div class=sect><h2>Сервер</h2><div id=vpn2>загрузка…</div></div>
    <div class=sect><h2>Нагрузка · последние 2 часа</h2><svg id=chart viewBox='0 0 600 150' preserveAspectRatio=none></svg>
      <div class=legend><span><i style=background:#3fb950></i>Память %</span>
      <span><i style=background:#d29922></i>Онлайн</span></div>
      <div class=muted style=margin-top:6px id=hist_info></div></div>
  </div>
  <div class=sect><h2>Пользователи панели</h2><div class=wrap><table id=tbl_vpn><thead><tr>
    <th onclick=sort('vpn',0)>Пользователь</th><th onclick=sort('vpn',1)>Статус</th>
    <th onclick=sort('vpn',2)>Трафик</th><th onclick=sort('vpn',3)>Лимит</th><th>Использовано</th><th>Онлайн</th></tr></thead>
    <tbody></tbody></table></div></div>
</div>

<!-- ══ РЕФЕРАЛЫ ══ -->
<div class=tab id=tab-ref>
  <div class=grid>
    <div class=card><div class=k>Пришли по приглашению</div><div class=v id=ref_total>—</div></div>
    <div class=card><div class=k>Доля от всех</div><div class=v id=ref_pct>—</div></div>
  </div>
  <div class=two>
    <div class=sect><h2>Топ приглашающих</h2><div id=top_refs>загрузка…</div></div>
    <div class=sect><h2>Языки интерфейса</h2><div id=langs>загрузка…</div></div>
  </div>
  <div class=sect><h2>Приглашённые пользователи</h2><div class=wrap><table id=tbl_refs><thead><tr>
    <th>Пользователь</th><th>Пригласил</th><th>Дата</th></tr></thead><tbody></tbody></table></div></div>
</div>

<script>
const $=id=>document.getElementById(id);
let last=null,curTab='ov';
const P={issued:'выдан',paid:'оплачен',awaiting:'ждёт оплаты',new:'создан',rejected:'отклонён',
canceled:'отменён',expired:'истёк',limited:'лимит',active:'активен',disabled:'выкл',on_hold:'пауза'};
const CLS={issued:'g',paid:'g',active:'g',awaiting:'y',new:'b',rejected:'r',canceled:'r',expired:'r',
limited:'y',disabled:'r',on_hold:'y'};
const pill=s=>`<span class="pill ${CLS[s]||''}">${P[s]||s}</span>`;
const esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const hum=b=>{b=b||0;const u=['Б','КБ','МБ','ГБ','ТБ'];let i=0;while(b>=1024&&i<u.length-1){b/=1024;i++}
return (i?b.toFixed(1):Math.round(b))+' '+u[i]};
const num=n=>(n||0).toLocaleString('ru-RU');
const short=d=>{try{return new Date(d).toLocaleString('ru-RU',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'})}
catch(e){return d||''}};
const dt=d=>{try{return new Date(d).toLocaleDateString('ru-RU',{day:'2-digit',month:'2-digit',year:'2-digit'})}
catch(e){return d||''}};

function tab(name,btn){curTab=name;document.querySelectorAll('.tab').forEach(e=>e.classList.remove('on'));
document.querySelectorAll('.nav button').forEach(b=>b.classList.remove('on'));
$('tab-'+name).classList.add('on');if(btn)btn.classList.add('on');if(last)render(last);}

function bars(el,data,key,color){const max=Math.max(1,...data.map(d=>d[key]));
el.innerHTML=data.map(d=>`<div class=bar${color?' g':''}><b>${d[key]||''}</b>
<i style="height:${Math.max(2,d[key]/max*78)}px"></i><b>${d.d}</b></div>`).join('');}

function meter(label,val,pct,cls){return `<div class=row><span>${label}</span><span class=r>${val}</span></div>
<div class=mh ${cls||''}><i style="width:${Math.min(100,pct)}%"></i></div>`;}

function reload(){const d=$('days').value,q=encodeURIComponent($('q').value);
fetch(`/dashboard/data?days=${d}&q=${q}`,{cache:'no-store'}).then(r=>r.ok?r.json():null)
.then(j=>{if(j){last=j;render(j)}}).catch(()=>{});}

function line(el,series,keys,colors,max){
  const W=600,H=150,n=series.length;if(n<2){el.innerHTML='';return}
  let out='';
  keys.forEach((k,ki)=>{const vals=series.map(s=>s[k]);
    const m=max||Math.max(1,...vals);
    const pts=vals.map((v,i)=>`${(i/(n-1)*W).toFixed(1)},${(H-6-Math.min(1,v/m)*(H-16)).toFixed(1)}`).join(' ');
    out+=`<polyline points="${pts}" fill="none" stroke="${colors[ki]}" stroke-width="1.8"
    stroke-linejoin="round" stroke-linecap="round"/>`;});
  el.innerHTML=out;
}

function render(d){
  last=d;const b=d.bot,v=d.vpn;
  $('brand').textContent=d.brand+' · живая панель';
  $('sub').textContent=`Обновлено ${d.ts} · автообновление каждые 10 с`;

  if(curTab==='ov'){
    $('users_total').textContent=num(b.users_total);
    $('users_sub').textContent=`+${b.users_24h} за 24 ч · +${b.users_7d} за 7 дн. · забанено ${b.banned}`;
    $('active').textContent=num(b.active_subs);
    $('active_sub').textContent=`Базовая ${b.plans.basic} · Premium ${b.plans.premium}`;
    $('rev').textContent=num(b.revenue_total)+' ₽';
    $('rev_sub').textContent=`за ${b.days} дн.: ${num(b.revenue_N)} ₽ · за 7 дн.: ${num(b.revenue_7d)} ₽`;
    $('online').textContent=v.ok?(v.online||0):'—';
    $('online_sub').textContent=v.ok?`в панели ${v.total||0} · активных ${v.active||0} · ${v.latency_ms} мс`:'сервер недоступен';
    $('avg').textContent=num(b.avg_check)+' ₽';
    $('avg_sub').textContent=`платящих: ${b.paying_users} · повторных: ${b.repeat_users} · ARPU ${num(b.arpu)} ₽`;
    $('await').textContent=b.await_cnt;
    $('await_sub').textContent=b.await_cnt?`на сумму ${num(b.await_sum)} ₽`:'нет ожидающих';
    bars($('bars_u'),b.series,'users');
    bars($('bars_r'),b.series,'revenue',true);
    const f=[['Зарегистрировались',b.users_total],['Создали заказ',b.ordered_users],
    ['Оплатили',b.paying_users],['Активная подписка',b.active_subs]];
    const fm=Math.max(1,b.users_total);
    $('funnel').innerHTML=f.map(x=>`<div class=fstep><span>${x[0]}</span>
    <div class=fbar style="width:${Math.max(2,x[1]/fm*100)}%"></div><b>${x[1]}</b>
    <span class=muted>${(x[1]/fm*100).toFixed(1)}%</span></div>`).join('');
    const hh=b.hours.map((n,i)=>({d:i,n:n}));
    bars($('bars_h'),hh,'n');

    if(!v.ok){$('vpn').innerHTML='<div class=row><span>Состояние</span><span class=r>'+pill('disabled')+
    ' не отвечает</span></div>';}
    else{$('vpn').innerHTML=
      `<div class=row><span>Состояние</span><span class=r>${pill('active')} ${v.latency_ms} мс</span></div>`+
      `<div class=row><span>Remnawave</span><span class=r>v${esc(v.version||'?')} · ядер ${v.cores||'—'}</span></div>`+
      meter('CPU','н/д',0,'')+
      meter('Память',hum(v.mem_used)+' / '+hum(v.mem_total),v.mem_pct||0,(v.mem_pct||0)>80?'r':'g')+
      `<div class=row><span>Трафик</span><span class=r>↓ ${v.rx!=null?hum(v.rx):'—'} · ↑ ${v.tx!=null?hum(v.tx):'—'}</span></div>`+
      `<div class=row><span>Скорость</span><span class=r>↓ ${v.rx_speed!=null?hum(v.rx_speed)+'/с':'—'} · ↑ ${v.tx_speed!=null?hum(v.tx_speed)+'/с':'—'}</span></div>`+
      `<div class=row><span>Лимит / истекли</span><span class=r>${v.limited||0} / ${v.expired||0}</span></div>`;}

    const o=b.orders||{},ks=Object.keys(o);
    $('orders').innerHTML=ks.length?ks.map(k=>`<div class=row><span>${pill(k)}</span>
    <span class=r>${o[k]}</span></div>`).join(''):'<div class=empty>заказов пока нет</div>';
    $('planrev').innerHTML=(b.plan_rows||[]).length?b.plan_rows.map(p=>`<div class=row>
    <span>${esc(p.title)}</span><span class=r>${num(p.sum)} ₽ · ${p.n} шт.</span></div>`).join('')
    :'<div class=empty>оплат пока нет</div>';

    $('events').innerHTML=(b.events||[]).length?b.events.map(e=>e.kind==='order'
    ?`<div class=row><span class=r style="text-align:left;flex:0 0 88px">${short(e.t)}</span>
    <span>Заказ №${e.id} · ${esc(e.who)} · ${esc(e.plan)}</span>
    <span class=r>${e.amount} ₽ ${pill(e.status)}</span></div>`
    :`<div class=row><span class=r style="text-align:left;flex:0 0 88px">${short(e.t)}</span>
    <span>Новый пользователь · ${esc(e.who)}</span><span class=r><code>${e.id}</code></span></div>`
    ).join(''):'<div class=empty>событий пока нет</div>';

    if((b.expiring||[]).length){$('exp_sect').style.display='block';
    $('expiring').innerHTML=b.expiring.map(x=>`<div class=row><span>${esc(x.who)} · ${esc(x.plan)}</span>
    <span class=r>${x.days<=0?'сегодня':('через '+x.days+' дн.')} · ${esc(x.until)}</span></div>`).join('');}
    else $('exp_sect').style.display='none';
  }

  if(curTab==='users'){
    $('c_users').textContent='('+b.users.length+')';
    $('users_hint').textContent=b.q?('поиск: «'+b.q+'»'):'показаны последние '+b.users.length;
    $('tbl_users').querySelector('tbody').innerHTML=b.users.length?b.users.map(u=>`<tr>
    <td><code>${u.id}</code></td>
    <td>${u.username?esc('@'+u.username):'<span class=muted>—</span>'}${u.name?' <span class=muted>'+esc(u.name)+'</span>':''}</td>
    <td>${dt(u.created)}</td><td>${esc(u.lang)}</td>
    <td>${u.active?esc(u.sub||''):'<span class=muted>нет</span>'}</td>
    <td>${u.until?esc(u.until):'—'}</td><td>${u.paid}</td><td>${num(u.spent)} ₽</td>
    <td>${u.ref_by?'<code>'+u.ref_by+'</code>':'—'}</td>
    <td>${u.banned?pill('disabled'):(u.active?pill('active'):'<span class=muted>—</span>')}</td></tr>`).join('')
    :'<tr><td colspan=10 class=empty>ничего не найдено</td></tr>';
  }

  if(curTab==='orders'){
    $('c_orders').textContent='('+b.orders_rows.length+')';
    const f=$('ost').value,rows=f?b.orders_rows.filter(o=>o.status===f):b.orders_rows;
    $('orders_hint').textContent=rows.length+' записей';
    $('tbl_orders').querySelector('tbody').innerHTML=rows.length?rows.map(o=>`<tr>
    <td>${o.id}</td><td>${short(o.created)}</td><td>${esc(o.who)} <code>${o.uid}</code></td>
    <td>${esc(o.plan)}</td><td>${num(o.amount)} ₽</td><td>${pill(o.status)}</td>
    <td>${esc(o.via)}</td><td>${o.paid_at?short(o.paid_at):'—'}</td></tr>`).join('')
    :'<tr><td colspan=8 class=empty>заказов нет</td></tr>';
  }

  if(curTab==='subs'){
    $('c_subs').textContent='('+b.subs.length+')';
    $('tbl_subs').querySelector('tbody').innerHTML=b.subs.length?b.subs.map(s=>`<tr>
    <td>${esc(s.who)} <code>${s.uid}</code></td><td>${esc(s.plan)}</td><td>${s.devices}</td>
    <td>${esc(s.activated)}</td><td>${esc(s.until)}</td>
    <td>${s.active?(s.days_left+' дн.'):'истекла'}</td>
    <td>${s.has_key?pill('active'):pill('new')}</td>
    <td>${s.active?pill('active'):pill('expired')}</td></tr>`).join('')
    :'<tr><td colspan=8 class=empty>подписок нет</td></tr>';
  }

  if(curTab==='vpn'){
    $('vpn2').innerHTML=!v.ok?'<div class=row><span>Состояние</span><span class=r>'+pill('disabled')+
    ' сервер не отвечает</span></div>'
    :meter('CPU','н/д',0,'')+
    meter('Память',hum(v.mem_used)+' / '+hum(v.mem_total),v.mem_pct||0,(v.mem_pct||0)>80?'r':'g')+
    `<div class=row><span>Remnawave</span><span class=r>v${esc(v.version||'?')} · ядер ${v.cores||'—'} · ${v.latency_ms} мс</span></div>`+
    `<div class=row><span>Всего / онлайн</span><span class=r>${v.total||0} / ${v.online||0}</span></div>`+
    `<div class=row><span>Активных / лимит / истекли</span><span class=r>${v.active||0} / ${v.limited||0} / ${v.expired||0}</span></div>`+
    `<div class=row><span>Выкл / пауза</span><span class=r>${v.disabled||0} / ${v.on_hold||0}</span></div>`+
    `<div class=row><span>Трафик всего</span><span class=r>↓ ${v.rx!=null?hum(v.rx):'—'} · ↑ ${v.tx!=null?hum(v.tx):'—'}</span></div>`+
    `<div class=row><span>Скорость сейчас</span><span class=r>↓ ${v.rx_speed!=null?hum(v.rx_speed)+'/с':'—'} · ↑ ${v.tx_speed!=null?hum(v.tx_speed)+'/с':'—'}</span></div>`;
    line($('chart'),v.history||[],['mem','online'],['#3fb950','#d29922']);
    const h=v.history||[];
    $('hist_info').textContent=h.length
    ?`${h.length} точек · ${h[0].ts} — ${h[h.length-1].ts} · сбор раз в минуту`
    :'данных ещё нет — сбор идёт раз в минуту после запуска бота';
    $('tbl_vpn').querySelector('tbody').innerHTML=(v.users||[]).length?v.users.map(u=>{
    const use=u.limit?Math.min(100,u.used/u.limit*100):0;
    return `<tr><td><code>${esc(u.name)}</code></td><td>${pill(u.status)}</td>
    <td>${hum(u.used)}</td><td>${u.limit?hum(u.limit):'безлимит'}</td>
    <td style="min-width:90px">${u.limit?`<div class=mh ${use>85?'r':(use>60?'y':'g')}><i style="width:${use}%">
    </i></div><span class=muted>${use.toFixed(0)}%</span>`:'—'}</td>
    <td>${u.online?'<span class="pill g">online</span>':'<span class=muted>офлайн</span>'}</td></tr>`}).join('')
    :'<tr><td colspan=6 class=empty>в панели пока нет пользователей</td></tr>';
  }

  if(curTab==='ref'){
    $('ref_total').textContent=num(b.referred);
    $('ref_pct').textContent=((b.referred/Math.max(1,b.users_total))*100).toFixed(1)+'%';
    $('top_refs').innerHTML=(b.top_refs||[]).length?b.top_refs.map((r,i)=>`<div class=row>
    <span>${i+1}. ${esc(r.who)}</span><span class=r>${r.n} пригл.</span></div>`).join('')
    :'<div class=empty>приглашений пока нет</div>';
    const lk=Object.keys(b.langs||{});
    $('langs').innerHTML=lk.length?lk.map(k=>`<div class=row><span>${k==='ru'?'🇷🇺 Русский':'🇬🇧 English'}</span>
    <span class=r>${b.langs[k]} · ${(b.langs[k]/Math.max(1,b.users_total)*100).toFixed(0)}%</span></div>`).join('')
    :'<div class=empty>нет данных</div>';
    $('tbl_refs').querySelector('tbody').innerHTML=b.users.filter(u=>u.ref_by).length
    ?b.users.filter(u=>u.ref_by).map(u=>`<tr><td>${u.username?esc('@'+u.username):'<code>'+u.id+'</code>'}</td>
    <td><code>${u.ref_by}</code></td><td>${dt(u.created)}</td></tr>`).join('')
    :'<tr><td colspan=3 class=empty>приглашённых пока нет</td></tr>';
  }
}

const sorts={};
function sort(name,col){const t={users:'tbl_users',orders:'tbl_orders',subs:'tbl_subs',vpn:'tbl_vpn'}[name];
if(!t)return;const key=name+col;sorts[key]=!sorts[key];const tb=$(t).querySelector('tbody');
const rows=[...tb.querySelectorAll('tr')];rows.sort((a,b)=>{
const x=a.children[col]?a.children[col].innerText.trim():'';
const y=b.children[col]?b.children[col].innerText.trim():'';
const nx=parseFloat(x.replace(/\\s/g,'').replace(',','.')),ny=parseFloat(y.replace(/\\s/g,'').replace(',','.'));
const c=(!isNaN(nx)&&!isNaN(ny))?nx-ny:x.localeCompare(y,'ru');
return sorts[key]?c:-c;});rows.forEach(r=>tb.appendChild(r));}

async function tick(){try{const d=$('days').value,q=encodeURIComponent($('q').value);
const r=await fetch(`/dashboard/data?days=${d}&q=${q}`,{cache:'no-store'});
if(r.status===404){location.reload();return}
if(!r.ok)throw 0;last=await r.json();render(last);
$('dot').className='dot';$('state').textContent='онлайн';
}catch(e){$('dot').className='dot off';$('state').textContent='нет связи';}}
tick();setInterval(tick,10000);
</script>
""", "Живая панель")


# ── обработчики ─────────────────────────────────────────────────────────────
def _auth(request: web.Request) -> bool:
    return enabled() and check_token(request.cookies.get(COOKIE, ""))


async def page(request: web.Request) -> web.Response:
    if not enabled():
        raise web.HTTPNotFound()
    return web.Response(text=HTML if _auth(request) else login_page(),
                        content_type="text/html", charset="utf-8")


async def login(request: web.Request) -> web.Response:
    if not enabled():
        raise web.HTTPNotFound()
    ip = _ip(request)
    if _blocked(ip):
        return web.Response(status=429, text="too many attempts")
    try:
        form = await request.post()
    except Exception:
        form = {}
    if hmac.compare_digest(str(form.get("password") or "").encode(), DASHBOARD_PASSWORD.encode()):
        _fail.pop(ip, None)
        resp = web.HTTPFound("/dashboard")
        resp.set_cookie(COOKIE, make_token(), max_age=_TTL, httponly=True, secure=True,
                        samesite="Strict", path="/dashboard")
        return resp
    _fail[ip].append(time.monotonic())
    await asyncio.sleep(0.4)
    return web.Response(text=login_page("Неверный пароль"), content_type="text/html",
                        charset="utf-8", status=401)


async def logout(request: web.Request) -> web.Response:
    resp = web.HTTPFound("/dashboard")
    resp.del_cookie(COOKIE, path="/dashboard")
    return resp


async def data(request: web.Request) -> web.Response:
    if not _auth(request):
        raise web.HTTPNotFound()
    try:
        days = min(90, max(1, int(request.query.get("days", 14))))
    except ValueError:
        days = 14
    q = (request.query.get("q") or "")[:64]
    return web.json_response(await collect(days, q))


async def export_csv(request: web.Request) -> web.Response:
    """Выгрузка таблиц в CSV (для бухучёта и аналитики в Excel)."""
    if not _auth(request):
        raise web.HTTPNotFound()
    kind = request.query.get("type", "orders")
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    if kind == "users":
        w.writerow(["id", "username", "first_name", "created_at", "lang", "ref_by", "banned", "paid_orders", "spent"])
        for r in db._all("SELECT u.*, (SELECT COUNT(*) FROM orders o WHERE o.user_id=u.id AND "
                         "o.status IN ('paid','issued')) paid, (SELECT COALESCE(SUM(amount),0) FROM orders o "
                         "WHERE o.user_id=u.id AND o.status IN ('paid','issued')) spent FROM users u "
                         "ORDER BY u.created_at DESC"):
            w.writerow([r["id"], r["username"] or "", r["first_name"] or "", r["created_at"],
                        r["lang"], r["ref_by"] or "", r["banned"], r["paid"], r["spent"]])
        name = "users.csv"
    else:
        w.writerow(["id", "created_at", "paid_at", "user_id", "username", "plan_id", "amount", "status", "via"])
        for r in db._all("SELECT o.*, u.username FROM orders o LEFT JOIN users u ON u.id=o.user_id "
                         "ORDER BY o.id DESC"):
            w.writerow([r["id"], r["created_at"], r["paid_at"] or "", r["user_id"], r["username"] or "",
                        r["plan_id"], r["amount"], r["status"], r["via"]])
        name = "orders.csv"
    return web.Response(text="\ufeff" + buf.getvalue(), content_type="text/csv", charset="utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})


def register(app: web.Application) -> None:
    app.router.add_get("/dashboard", page)
    app.router.add_post("/dashboard/login", login)
    app.router.add_post("/dashboard/logout", logout)
    app.router.add_get("/dashboard/data", data)
    app.router.add_get("/dashboard/export", export_csv)
