# -*- coding: utf-8 -*-
"""Живая панель владельца: статистика бота (из рабочей БД) и VPN-сервера (из Marzban /api/system).
Маршруты: GET /dashboard, POST /dashboard/login, POST /dashboard/logout, GET /dashboard/data.
Защита: пароль DASHBOARD_PASSWORD + подписанная HMAC сессия в HttpOnly-cookie; перебор блокируется по IP."""
import asyncio
import hashlib
import hmac
import html
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import aiohttp
from aiohttp import web

import db
import marzban
from config import ADMIN_API_SECRET, BRAND, DASHBOARD_PASSWORD, DISPLAY_TZ, MARZBAN_URL, PLAN_BY_ID, TIERS

COOKIE = "zuno_dash"
_TTL = 7 * 86400                     # сессия живёт 7 дней
_fail: dict[str, deque] = defaultdict(deque)
_MAX_FAILS = 5
_FAIL_WINDOW = 900                   # 15 минут

_tz = ZoneInfo(DISPLAY_TZ)


def enabled() -> bool:
    return bool(DASHBOARD_PASSWORD and ADMIN_API_SECRET)


# ── сессия ──────────────────────────────────────────────────────────────────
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


# ── сбор данных ─────────────────────────────────────────────────────────────
def _pct(cur, total):
    return round(cur * 100 / total, 1) if total else 0


def _hum(b: float) -> str:
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if abs(b) < 1024:
            return f"{b:.1f} {unit}" if unit != "Б" else f"{int(b)} Б"
        b /= 1024
    return f"{b:.1f} ПБ"


async def _latency() -> tuple[bool, int | None]:
    """Отклик VPN-сервера: время установки TCP-соединения с панелью (мс)."""
    if not MARZBAN_URL:
        return False, None
    from urllib.parse import urlparse
    u = urlparse(MARZBAN_URL)
    host, port = u.hostname, u.port or (443 if u.scheme == "https" else 80)
    t0 = time.monotonic()
    try:
        fut = asyncio.open_connection(host, port)
        _, w = await asyncio.wait_for(fut, timeout=6)
        w.close()
        return True, int((time.monotonic() - t0) * 1000)
    except Exception:
        return False, None


async def _vpn() -> dict:
    out = {"ok": False}
    out["ok"], out["latency_ms"] = await _latency()
    if not out["ok"] or not marzban.enabled():
        return out
    try:
        m = marzban.client()
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as s:
            tok = await m._get_token(s)
            r = await s.get(m.base + "/api/system", headers={"Authorization": f"Bearer {tok}"}, ssl=False)
            if r.status == 200:
                j = await r.json()
                out.update(
                    version=j.get("version"),
                    cpu=j.get("cpu_usage"),
                    cores=j.get("cpu_cores"),
                    mem_used=j.get("mem_used", 0),
                    mem_total=j.get("mem_total", 0),
                    mem_pct=_pct(j.get("mem_used", 0), j.get("mem_total", 0)),
                    total=j.get("total_user", 0),
                    online=j.get("online_users", 0),
                    active=j.get("users_active", 0),
                    limited=j.get("users_limited", 0),
                    expired=j.get("users_expired", 0),
                    disabled=j.get("users_disabled", 0),
                    on_hold=j.get("users_on_hold", 0),
                    rx=j.get("incoming_bandwidth", 0),
                    tx=j.get("outgoing_bandwidth", 0),
                    rx_speed=j.get("incoming_bandwidth_speed", 0),
                    tx_speed=j.get("outgoing_bandwidth_speed", 0),
                )
                r2 = await s.get(m.base + "/api/users", headers={"Authorization": f"Bearer {tok}"}, ssl=False)
                if r2.status == 200:
                    us = (await r2.json()).get("users") or []
                    us.sort(key=lambda u: (u.get("used_traffic") or 0), reverse=True)
                    out["top"] = [{
                        "name": u.get("username"),
                        "status": u.get("status"),
                        "used": u.get("used_traffic") or 0,
                        "online": bool(u.get("online_at")),
                        "expire": u.get("expire"),
                        "limit": u.get("data_limit") or 0,
                    } for u in us[:8]]
    except Exception as e:
        out["error"] = str(e)[:120]
    return out


def _bot() -> dict:
    now = datetime.now(timezone.utc)
    d1 = (now - timedelta(days=1)).isoformat()
    d7 = (now - timedelta(days=7)).isoformat()
    d14 = (now - timedelta(days=14)).isoformat()

    users_total = db._one("SELECT COUNT(*) c FROM users")["c"]
    users_24 = db._one("SELECT COUNT(*) c FROM users WHERE created_at>?", d1)["c"]
    users_7 = db._one("SELECT COUNT(*) c FROM users WHERE created_at>?", d7)["c"]
    active = db._one("SELECT COUNT(*) c FROM subs WHERE active=1 AND expires_at>?", now.isoformat())["c"]

    orders = {r["status"]: r["c"] for r in db._all("SELECT status, COUNT(*) c FROM orders GROUP BY status")}
    rev_total = db._one("SELECT COALESCE(SUM(amount),0) s FROM orders WHERE status IN ('paid','issued')")["s"]
    rev_7 = db._one("SELECT COALESCE(SUM(amount),0) s FROM orders WHERE status IN ('paid','issued') AND COALESCE(paid_at,created_at)>?", d7)["s"]

    plans = {"basic": 0, "premium": 0}
    for r in db._all("SELECT plan_id, COUNT(*) c FROM subs WHERE active=1 AND expires_at>? GROUP BY plan_id", now.isoformat()):
        tier = TIERS.get(PLAN_BY_ID[r["plan_id"]].tier) if r["plan_id"] in PLAN_BY_ID else None
        if tier:
            plans[tier.id] += r["c"]

    # ── ряды за 14 дней (локальное время владельца) ──
    by_day = {i: {"users": 0, "revenue": 0} for i in range(14)}
    today = datetime.now(_tz).date()

    def idx(iso: str) -> int | None:
        try:
            d = datetime.fromisoformat(iso).astimezone(_tz).date()
        except Exception:
            return None
        k = (today - d).days
        return k if 0 <= k < 14 else None

    for r in db._all("SELECT created_at FROM users WHERE created_at>?", d14):
        i = idx(r["created_at"])
        if i is not None:
            by_day[i]["users"] += 1
    for r in db._all("SELECT amount, COALESCE(paid_at,created_at) ts FROM orders "
                     "WHERE status IN ('paid','issued') AND COALESCE(paid_at,created_at)>?", d14):
        i = idx(r["ts"])
        if i is not None:
            by_day[i]["revenue"] += r["amount"]
    series = [{"d": (today - timedelta(days=i)).strftime("%d.%m"), "users": by_day[i]["users"],
               "revenue": by_day[i]["revenue"]} for i in range(13, -1, -1)]

    # ── события ──
    events = []
    for r in db._all("SELECT o.id, o.user_id, o.plan_id, o.amount, o.status, o.created_at, u.username "
                     "FROM orders o LEFT JOIN users u ON u.id=o.user_id ORDER BY o.id DESC LIMIT 12"):
        events.append({"t": r["created_at"], "kind": "order", "id": r["id"],
                       "who": r["username"] or str(r["user_id"]),
                       "plan": r["plan_id"], "amount": r["amount"], "status": r["status"]})
    for r in db._all("SELECT id, username, first_name, created_at FROM users ORDER BY created_at DESC LIMIT 8"):
        events.append({"t": r["created_at"], "kind": "user", "id": r["id"],
                       "who": r["username"] or (r["first_name"] or str(r["id"]))})
    events.sort(key=lambda e: e["t"], reverse=True)

    # ── истекающие подписки ──
    soon = (now + timedelta(days=7)).isoformat()
    expiring = []
    for r in db._all("SELECT s.user_id, s.plan_id, s.expires_at, u.username FROM subs s "
                     "LEFT JOIN users u ON u.id=s.user_id WHERE s.active=1 AND s.expires_at>? AND s.expires_at<=? "
                     "ORDER BY s.expires_at", now.isoformat(), soon):
        expiring.append({"who": r["username"] or str(r["user_id"]), "plan": r["plan_id"],
                         "until": r["expires_at"][:10]})

    return {
        "users_total": users_total, "users_24h": users_24, "users_7d": users_7,
        "active_subs": active, "orders": orders, "revenue_total": rev_total, "revenue_7d": rev_7,
        "plans": plans, "series": series, "events": events, "expiring": expiring,
    }


async def collect() -> dict:
    vpn, bot = await asyncio.gather(_vpn(), asyncio.to_thread(_bot))
    return {"ts": datetime.now(_tz).strftime("%d.%m.%Y %H:%M:%S"), "brand": BRAND, "bot": bot, "vpn": vpn}


# ── HTML ────────────────────────────────────────────────────────────────────
_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{background:#0b0e14;color:#e6e9ef;font:14px/1.45 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;padding:18px}
h1{font-size:19px;font-weight:650;letter-spacing:.2px}
.sub{color:#7d8597;font-size:12px;margin-top:3px}
.top{display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:10px;margin-bottom:18px}
.live{display:inline-flex;align-items:center;gap:7px;font-size:12px;color:#8b949e}
.dot{width:8px;height:8px;border-radius:50%;background:#3fb950;box-shadow:0 0 0 0 #3fb950;animation:p 2s infinite}
.dot.off{background:#f85149;box-shadow:none;animation:none}
@keyframes p{0%{box-shadow:0 0 0 0 rgba(63,185,80,.6)}70%{box-shadow:0 0 0 7px rgba(63,185,80,0)}100%{box-shadow:0 0 0 0 rgba(63,185,80,0)}}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(158px,1fr));gap:11px;margin-bottom:16px}
.card{background:#151a23;border:1px solid #21262d;border-radius:11px;padding:13px 14px}
.card .k{color:#7d8597;font-size:11.5px;margin-bottom:6px}
.card .v{font-size:21px;font-weight:650;letter-spacing:.3px}
.card .n{color:#7d8597;font-size:11px;margin-top:4px}
.sect{background:#151a23;border:1px solid #21262d;border-radius:11px;padding:14px;margin-bottom:16px}
.sect h2{font-size:13px;font-weight:600;color:#9aa4b2;text-transform:uppercase;letter-spacing:.6px;margin-bottom:13px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media(max-width:720px){.two{grid-template-columns:1fr}}
.bars{display:flex;align-items:flex-end;gap:4px;height:88px}
.bar{flex:1;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;gap:3px}
.bar i{width:100%;background:linear-gradient(180deg,#4c8dff,#2f6fe0);border-radius:3px 3px 0 0;min-height:2px}
.bar.g i{background:linear-gradient(180deg,#3fb950,#2c9240)}
.bar b{font-size:10px;color:#6e7681;font-weight:400}
.row{display:flex;justify-content:space-between;padding:6px 0;border-bottom:1px solid #1c2129;font-size:12.8px;gap:12px}
.row:last-child{border-bottom:none}
.row .r{color:#8b949e;text-align:right}
.bar-h{height:6px;background:#21262d;border-radius:3px;overflow:hidden;margin-top:6px}
.bar-h i{display:block;height:100%;background:#4c8dff;border-radius:3px}
.bar-h.g i{background:#3fb950}.bar-h.y i{background:#d29922}.bar-h.r i{background:#f85149}
table{width:100%;border-collapse:collapse;font-size:12.6px}
th{text-align:left;color:#7d8597;font-weight:500;font-size:11.5px;padding:5px 6px;border-bottom:1px solid #21262d}
td{padding:6px;border-bottom:1px solid #1c2129}
tr:last-child td{border-bottom:none}
.pill{display:inline-block;padding:1px 7px;border-radius:20px;font-size:11px;background:#21262d;color:#9aa4b2}
.pill.g{background:rgba(63,185,80,.14);color:#3fb950}.pill.y{background:rgba(210,153,34,.14);color:#d29922}
.pill.r{background:rgba(248,81,73,.14);color:#f85149}.pill.b{background:rgba(76,141,255,.14);color:#6ea8ff}
form{max-width:320px;margin:12vh auto;background:#151a23;border:1px solid #21262d;border-radius:13px;padding:26px}
form h1{margin-bottom:6px}form p{color:#7d8597;font-size:12.5px;margin-bottom:18px}
input{width:100%;padding:11px 12px;background:#0b0e14;border:1px solid #2b323c;border-radius:8px;color:#e6e9ef;
font-size:14px;margin-bottom:12px;outline:none}
input:focus{border-color:#4c8dff}
button{width:100%;padding:11px;background:#2f6fe0;border:none;border-radius:8px;color:#fff;font-size:14px;
font-weight:600;cursor:pointer}
button:hover{background:#3a7cf0}
.err{color:#f85149;font-size:12.5px;margin-bottom:12px}
.out{float:right;font-size:12px;color:#7d8597;text-decoration:none;border:1px solid #21262d;padding:5px 11px;border-radius:7px}
"""


def _page(body: str, title: str) -> str:
    return (f"<!doctype html><html lang=ru><head><meta charset=utf-8>"
            f"<meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<meta name=robots content='noindex,nofollow,noarchive'>"
            f"<title>{html.escape(title)}</title><style>{_CSS}</style></head><body>{body}</body></html>")


def login_page(err: str = "") -> str:
    e = f"<div class=err>{html.escape(err)}</div>" if err else ""
    return _page(
        f"<form method=post action=/dashboard/login autocomplete=off>"
        f"<h1>{html.escape(BRAND)} · панель</h1>"
        f"<p>Введите пароль для доступа к живой статистике.</p>{e}"
        f"<input type=password name=password placeholder='Пароль' autofocus required>"
        f"<button type=submit>Войти</button></form>", "Вход")


HTML = _page("""
<div class=top>
  <div><h1 id=brand></h1><div class=sub>Живая статистика · обновление каждые 10 секунд</div></div>
  <div class=right><span class=live><span class=dot id=dot></span><span id=state>подключение…</span></span>
  <a class=out href=/dashboard/logout>Выйти</a></div>
</div>

<div class=grid>
  <div class=card><div class=k>Пользователи бота</div><div class=v id=users_total>—</div><div class=n id=users_sub>—</div></div>
  <div class=card><div class=k>Активных подписок</div><div class=v id=active>—</div><div class=n id=active_sub>—</div></div>
  <div class=card><div class=k>Выручка всего</div><div class=v id=rev>—</div><div class=n id=rev_sub>—</div></div>
  <div class=card><div class=k>Онлайн в VPN</div><div class=v id=online>—</div><div class=n id=online_sub>—</div></div>
</div>

<div class=two>
  <div class=sect><h2>Новые пользователи · 14 дней</h2><div class=bars id=bars_u></div></div>
  <div class=sect><h2>Выручка · 14 дней</h2><div class=bars id=bars_r></div></div>
</div>

<div class=two>
  <div class=sect>
    <h2>VPN-сервер</h2>
    <div id=vpn>загрузка…</div>
  </div>
  <div class=sect>
    <h2>Статусы заказов</h2><div id=orders>загрузка…</div>
    <h2 style=margin-top:16px>Подписки по уровням</h2><div id=plans>загрузка…</div>
  </div>
</div>

<div class=two>
  <div class=sect><h2>Последние события</h2><div id=events>загрузка…</div></div>
  <div class=sect><h2>Топ по трафику (панель)</h2><div id=top>загрузка…</div></div>
</div>

<div class=sect id=exp_sect style=display:none><h2>Истекают в ближайшие 7 дней</h2><div id=expiring></div></div>
<script>
const $=id=>document.getElementById(id);
const P={issued:'выдан',paid:'оплачен',awaiting:'ждёт оплаты',new:'создан',rejected:'отклонён',
canceled:'отменён',expired:'истёк',limited:'лимит',active:'активен',disabled:'выкл',on_hold:'пауза'};
const CLS={issued:'g',paid:'g',active:'g',awaiting:'y',new:'b',rejected:'r',canceled:'r',expired:'r',
limited:'y',disabled:'r',on_hold:'y'};
const pill=s=>`<span class="pill ${CLS[s]||''}">${P[s]||s}</span>`;
const hum=b=>{b=b||0;const u=['Б','КБ','МБ','ГБ','ТБ'];let i=0;while(b>=1024&&i<u.length-1){b/=1024;i++}
return (i?b.toFixed(1):Math.round(b))+' '+u[i]};
const esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const short=d=>{try{const t=new Date(d);return t.toLocaleString('ru-RU',{day:'2-digit',month:'2-digit',
hour:'2-digit',minute:'2-digit'})}catch(e){return d}};

function bars(el,data,key,color){
  const max=Math.max(1,...data.map(d=>d[key]));
  el.innerHTML=data.map(d=>`<div class=bar${color?' g':''}><b>${d[key]||''}</b>
  <i style="height:${Math.max(2,d[key]/max*72)}px"></i><b>${d.d}</b></div>`).join('');
}

function meter(label,val,unit,pct,cls){
  return `<div class=row><span>${label} <b style="color:#c9d1d9">${val}${unit}</b></span>
  <span class=r>${pct}%</span></div><div class=bar-h ${cls||''}><i style="width:${Math.min(100,pct)}%"></i></div>`;
}

function render(d){
  $('brand').textContent=d.brand+' · живая панель';
  const b=d.bot,v=d.vpn;
  $('users_total').textContent=b.users_total;
  $('users_sub').textContent=`+${b.users_24h} за 24 ч · +${b.users_7d} за 7 дней`;
  $('active').textContent=b.active_subs;
  const pb=b.plans||{};
  $('active_sub').textContent=`Базовая ${pb.basic||0} · Premium ${pb.premium||0}`;
  $('rev').textContent=(b.revenue_total||0).toLocaleString('ru-RU')+' ₽';
  $('rev_sub').textContent=`за 7 дней: ${(b.revenue_7d||0).toLocaleString('ru-RU')} ₽`;
  $('online').textContent=v.ok?(v.online||0):'—';
  $('online_sub').textContent=v.ok?`в панели ${v.total||0} польз. · активных ${v.active||0}`:'сервер недоступен';
  bars($('bars_u'),b.series,'users');
  bars($('bars_r'),b.series,'revenue',true);

  if(!v.ok){$('vpn').innerHTML='<div class=row><span>Состояние</span><span class=r>'+pill('disabled')+
  ' сервер не отвечает</span></div>';}
  else{
    $('vpn').innerHTML=
      `<div class=row><span>Состояние</span><span class=r>${pill('active')} ${v.latency_ms} мс</span></div>`+
      `<div class=row><span>Marzban</span><span class=r>v${esc(v.version||'?')} · ядер ${v.cores||1}</span></div>`+
      meter('CPU',v.cpu!=null?+v.cpu.toFixed(1):0,'%',v.cpu||0,v.cpu>80?'r':(v.cpu>50?'y':'g'))+
      meter('Память',hum(v.mem_used||0)+' / '+hum(v.mem_total||0),'',v.mem_pct||0,(v.mem_pct||0)>80?'r':'g')+
      `<div class=row><span>Пользователи</span><span class=r>всего ${v.total||0} · онлайн ${v.online||0} ·
      лимит ${v.limited||0} · истекли ${v.expired||0}</span></div>`+
      `<div class=row><span>Трафик</span><span class=r>↓ ${hum(v.rx||0)} · ↑ ${hum(v.tx||0)}</span></div>`+
      `<div class=row><span>Скорость сейчас</span><span class=r>↓ ${hum(v.rx_speed||0)}/с · ↑ ${hum(v.tx_speed||0)}/с</span></div>`;
  }

  const o=b.orders||{};
  const keys=Object.keys(o);
  $('orders').innerHTML=keys.length?keys.map(k=>`<div class=row><span>${pill(k)}</span>
  <span class=r>${o[k]}</span></div>`).join(''):'<div class=row><span class=r>заказов пока нет</span></div>';

  $('plans').innerHTML=(['basic','premium'].map(t=>{
    const n=(b.plans||{})[t]||0,tot=Math.max(1,b.active_subs||0);
    const meta={basic:'⚡ Базовая',premium:'⭐ Premium'}[t];
    return `<div class=row><span>${meta}</span><span class=r>${n} · ${Math.round(n/tot*100)}%</span></div>
    <div class=bar-h ${t==='premium'?'y':'g'}><i style="width:${Math.round(n/tot*100)}%"></i></div>`;
  })).join('');

  $('events').innerHTML=(b.events||[]).length?(b.events||[]).map(e=>{
    if(e.kind==='order')return `<div class=row><span class=r style="text-align:left;flex:0 0 92px">${short(e.t)}</span>
    <span>Заказ №${e.id} · ${esc(e.who)} · <code>${esc(e.plan)}</code></span>
    <span class=r>${e.amount} ₽ ${pill(e.status)}</span></div>`;
    return `<div class=row><span class=r style="text-align:left;flex:0 0 92px">${short(e.t)}</span>
    <span>Новый пользователь · ${esc(e.who)}</span><span class=r><code>${e.id}</code></span></div>`;
  }).join(''):'<div class=row><span class=r>событий пока нет</span></div>';

  $('top').innerHTML=(v.top||[]).length?`<table><tr><th>Пользователь</th><th>Статус</th><th>Трафик</th></tr>`+
    v.top.map(u=>`<tr><td><code>${esc(u.name)}</code>${u.online?' <span class="pill g">online</span>':''}</td>
    <td>${pill(u.status)}</td><td>${hum(u.used)}${u.limit?' / '+hum(u.limit):''}</td></tr>`).join('')+`</table>`
    :'<div class=row><span class=r>в панели пока нет пользователей</span></div>';

  if((b.expiring||[]).length){$('exp_sect').style.display='block';
    $('expiring').innerHTML=b.expiring.map(x=>`<div class=row><span>${esc(x.who)} ·
    <code>${esc(x.plan)}</code></span><span class=r>до ${esc(x.until)}</span></div>`).join('');}
  else $('exp_sect').style.display='none';
}

async function tick(){
  try{const r=await fetch('/dashboard/data',{cache:'no-store'});
    if(r.status===404){location.reload();return}
    if(!r.ok)throw 0;
    render(await r.json());
    $('dot').className='dot';$('state').textContent='онлайн';
  }catch(e){$('dot').className='dot off';$('state').textContent='нет связи';}
}
tick();setInterval(tick,10000);
</script>
""", "Живая панель")


# ── обработчики ─────────────────────────────────────────────────────────────
async def page(request: web.Request) -> web.Response:
    if not enabled():
        raise web.HTTPNotFound()
    ok = check_token(request.cookies.get(COOKIE, ""))
    return web.Response(text=HTML if ok else login_page(), content_type="text/html", charset="utf-8")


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
    pw = str(form.get("password") or "")
    if hmac.compare_digest(pw.encode(), DASHBOARD_PASSWORD.encode()):
        _fail.pop(ip, None)
        resp = web.HTTPFound("/dashboard")
        resp.set_cookie(COOKIE, make_token(), max_age=_TTL, httponly=True, secure=True,
                        samesite="Strict", path="/dashboard")
        return resp
    _fail[ip].append(time.monotonic())
    await asyncio.sleep(0.4)
    return web.Response(text=login_page("Неверный пароль"), content_type="text/html", charset="utf-8",
                        status=401)


async def logout(request: web.Request) -> web.Response:
    resp = web.HTTPFound("/dashboard")
    resp.del_cookie(COOKIE, path="/dashboard")
    return resp


async def data(request: web.Request) -> web.Response:
    if not enabled() or not check_token(request.cookies.get(COOKIE, "")):
        raise web.HTTPNotFound()
    return web.json_response(await collect())


def register(app: web.Application) -> None:
    app.router.add_get("/dashboard", page)
    app.router.add_post("/dashboard/login", login)
    app.router.add_post("/dashboard/logout", logout)
    app.router.add_get("/dashboard/data", data)
