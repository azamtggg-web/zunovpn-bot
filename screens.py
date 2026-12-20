# -*- coding: utf-8 -*-
"""Экраны клиента (главный, оплата, моя подписка, устройства, приглашение) — по образцу референса."""
from datetime import datetime, timezone
from html import escape
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import db
import keyboards as kb
from config import BRAND, CABINET_URL, DEVICES_DEFAULT, DEVICES_MAX, DEVICE_ADDON_PRICE, DEVICE_ADDON_ID, STARS_DEVICE_ADDON_PRICE, \
    PLAN_TITLE_EN, DISPLAY_TZ, PLAN_BY_ID, PLANS, REFERRAL_BONUS_DAYS, REFERRAL_INVITEE_BONUS_DAYS, TIERS, TIER_BY_PLAN, TRIAL_PLAN_ID, \
    plan_allows_device_addons, plan_data_limit_gb, plan_device_limit, plan_devices
from texts import days_word, devices_word, t

_TZ = ZoneInfo(DISPLAY_TZ)


def fmt_date(iso_s: str) -> str:
    return db.parse(iso_s).astimezone(_TZ).strftime("%d.%m.%Y")


def fmt_datetime(iso_s: str) -> str:
    return db.parse(iso_s).astimezone(_TZ).strftime("%d.%m.%Y %H:%M")


def days_left(iso_s: str) -> int:
    delta = db.parse(iso_s) - datetime.now(timezone.utc)
    return max(0, delta.days + (1 if delta.seconds > 0 else 0))


def user_tag(user_row) -> str:
    if not user_row:
        return "—"
    if user_row["username"]:
        return f"@{user_row['username']}"
    return escape(user_row["first_name"] or str(user_row["id"]))


def plan_title(plan_id: str, lang: str) -> str:
    if str(plan_id).lower() == TRIAL_PLAN_ID:
        return "Пробный период · 48 часов" if lang == "ru" else "Free trial · 48 hours"
    if str(plan_id).lower() == "trial":
        return "Базовая · бонус" if lang == "ru" else "Basic · bonus"
    p = PLAN_BY_ID.get(plan_id)
    if p:
        return PLAN_TITLE_EN.get(p.id, p.title) if lang != "ru" else p.title
    if plan_id == DEVICE_ADDON_ID:
        return "+1 устройство" if lang == "ru" else "+1 device"
    return plan_id


def quote(lines: list[str]) -> str:
    return "\n".join(f"> {ln}" for ln in lines if ln)


def main_screen(uid: int, lang: str) -> str:
    """Главный экран в стиле референса: заголовок, блок «Статус», блок строк с эмодзи (ID, тариф, срок,
    подсказка, кабинет, бренд) — оба как Telegram-цитаты; ключ — под карточкой, если подписка активна."""
    sub = db.get_active_sub(uid)
    cabinet = ""
    if CABINET_URL:
        host = urlparse(CABINET_URL).netloc or CABINET_URL
        cabinet = t(lang, "cabinet_line", url=CABINET_URL, host=host)
    uid_line = t(lang, "id_line", uid=uid)
    if sub:
        left = days_left(sub["expires_at"])
        devices = plan_device_limit(sub["plan_id"], sub["devices"])
        status = t(lang, "status_active")
        info = [
            uid_line,
            t(lang, "plan_line", plan=plan_title(sub["plan_id"], lang), devices=devices,
              dw=devices_word(lang, devices)),
            t(lang, "expiry_line", expires=fmt_date(sub["expires_at"]), days=left, dd=days_word(lang, left)),
            t(lang, "note_active"),
            cabinet,
            t(lang, "star"),
        ]
    else:
        last = db.get_latest_sub(uid)
        if last:
            status = t(lang, "status_expired")
            info = [uid_line, t(lang, "expired_line", expires=fmt_date(last["expires_at"])), t(lang, "note_expired"),
                    cabinet, t(lang, "star")]
        else:
            status = t(lang, "status_none")
            info = [uid_line, t(lang, "note_none"), t(lang, "hint_none"), cabinet, t(lang, "star")]
    card = (t(lang, "header") + "\n\n"
            + f"<blockquote expandable>{status}</blockquote>\n"
            + "<blockquote expandable>" + "\n".join(x for x in info if x) + "</blockquote>")
    if sub and sub["key_text"]:
        card += "\n\n" + t(lang, "key_header") + f"\n<code>{escape(sub['key_text'])}</code>"
        hy2 = db.row_get(sub, "hy2_text")
        if hy2:
            card += "\n" + t(lang, "key_hy2_short") + f"\n<code>{escape(hy2)}</code>"
        hy2_de = db.row_get(sub, "hy2_text_de")
        if hy2_de:
            card += "\n" + t(lang, "key_hy2_de_short") + f"\n<code>{escape(hy2_de)}</code>"
    return card


def intro_screen(lang: str, bot_username: str) -> str:
    """Вступительная карточка (под логотипом): «Что умеет этот бот?» — как в референсе, но без пробного периода."""
    return "\n".join([
        t(lang, "intro_title"), "",
        t(lang, "intro_try"),
        t(lang, "intro_feat1"),
        t(lang, "intro_feat2"),
        t(lang, "intro_feat3", devices=DEVICES_DEFAULT),
        t(lang, "intro_support"),
        "", f"@{bot_username}",
    ])


def key_message(uid: int) -> str | None:
    """Ключ отдельным сообщением-кодом: у такого сообщения Telegram показывает кнопку «копировать»."""
    sub = db.get_active_sub(uid)
    if not sub or not sub["key_text"]:
        return None
    out = f"<code>{escape(sub['key_text'])}</code>"
    lang = db.get_lang(uid)
    hy2 = db.row_get(sub, "hy2_text")
    if hy2:
        out += "\n" + t(lang, "key_hy2_short") + f"\n<code>{escape(hy2)}</code>"
    hy2_de = db.row_get(sub, "hy2_text_de")
    if hy2_de:
        out += "\n" + t(lang, "key_hy2_de_short") + f"\n<code>{escape(hy2_de)}</code>"
    return out


def about_text(lang: str) -> str:
    """Текст «О сервисе» + строка про канал, если он подключён."""
    import channel
    base = t(lang, "about")
    if channel.link():
        base += "\n" + t(lang, "about_channel", url=channel.link())
    return base


def partners_screen(lang: str) -> str:
    return t(lang, "partners")


def plans_screen(lang: str) -> str:
    """Шаг 1: «Покупка подписки» — что получаете + выбор уровня."""
    return "\n".join([
        t(lang, "plans_title"), "",
        t(lang, "plans_what"), "",
        t(lang, "plans_feat1"),
        t(lang, "plans_feat2", DEVICES_DEFAULT=DEVICES_DEFAULT),
        t(lang, "plans_feat3"),
        t(lang, "plans_feat4"),
        "",
        t(lang, "plans_choose_level"),
    ])


def tier_screen(lang: str, tier_id: str) -> str:
    """Шаг 2: описание уровня + выбор срока."""
    k = "tier_basic" if tier_id == "basic" else "tier_premium"
    tier = TIERS["basic" if tier_id == "basic" else "premium"]
    lines = [t(lang, f"{k}_title"), ""]
    if tier_id == "basic":
        # у «Базовой» лимит свой у каждого срока — показываем всю линейку
        per_month = min(plan_data_limit_gb(p.id) for p in PLANS if p.tier == tier_id) or 20
        d, g = ("дн.", "ГБ") if lang == "ru" else ("d", "GB")
        rows = " · ".join(f"{p.days} {d} — {plan_data_limit_gb(p.id)} {g}" for p in PLANS
                          if p.tier == tier_id and plan_data_limit_gb(p.id))
        lines += [t(lang, "tier_basic_traffic", gb=per_month), t(lang, "tier_basic_limits", rows=rows),
                  t(lang, "tier_basic_total")]
    else:
        lines += [t(lang, f"{k}_feat1"), t(lang, f"{k}_feat2", gb=tier.data_limit_gb),
                  t(lang, f"{k}_feat3"), t(lang, "tier_premium_feat4")]
    lines.append(t(lang, "tier_devices", dev=tier.devices))
    addon_prices = f"{kb.money(DEVICE_ADDON_PRICE)} / {STARS_DEVICE_ADDON_PRICE} Stars"
    lines.append(t(lang, "tier_devices_addon", max=DEVICES_MAX, price=addon_prices))
    lines += ["", t(lang, "tier_choose")]
    return "\n".join(lines)


def plan_screen(lang: str, plan_id: str) -> str:
    return _plan_screen_raw(lang, plan_id) + "\n\n" + t(lang, "legal_note")


def _plan_screen_raw(lang: str, plan_id: str) -> str:
    if plan_id == DEVICE_ADDON_ID:
        rub_cost = kb.money(DEVICE_ADDON_PRICE)
        stars_cost = f"{STARS_DEVICE_ADDON_PRICE} Stars"
        price_line = (f"💰 Стоимость: <b>{rub_cost} или {stars_cost}</b>" if lang == "ru"
                      else f"💰 Price: <b>{rub_cost} or {stars_cost}</b>")
        return (f"📱 <b>{'+1 устройство Basic/Premium' if lang == 'ru' else '+1 Basic/Premium device'}</b>\n\n"
                f"{price_line}\n\n" +
                ("Доступно при активной подписке Basic или Premium. Ссылка останется прежней — увеличится лимит устройств." if lang == "ru"
                 else "Available with an active Basic or Premium subscription. Your link stays the same; the device limit increases.") + "\n\n" +
                ("Выберите способ оплаты ниже." if lang == "ru" else "Choose a payment method below."))
    p = PLAN_BY_ID[plan_id]
    save = t(lang, "plan_save", note=p.note) if p.note else ""
    lim = plan_data_limit_gb(plan_id)
    traffic = t(lang, "traffic_limited", gb=lim) if lim else t(lang, "traffic_unlimited")
    return t(lang, "plan_view", badge=f"{p.badge} " if p.badge else "", title=plan_title(plan_id, lang), days=p.days,
             dd=days_word(lang, p.days), devices=plan_devices(plan_id), traffic=traffic, save=save, price=kb.money(p.price))


def promo_line(lang: str, order) -> str:
    """Строка «Промокод X: +N дней в подарок» для экранов оплаты ('' — если промокода нет)."""
    try:
        code, days = order["promo_code"], int(order["promo_days"] or 0)
    except (IndexError, KeyError):
        return ""
    if not code or days <= 0:
        return ""
    return t(lang, "promo_line", code=escape(code), days=days, dd=days_word(lang, days))


def pay_url_screen(lang: str, order) -> str:
    return (t(lang, "pay_url_screen", oid=order["id"], title=plan_title(order["plan_id"], lang),
              price=kb.money(order["amount"])) + promo_line(lang, order))


def manual_pay_screen(lang: str, order) -> str:
    from config import PAYMENT_TITLE, PAYMENT_DETAILS
    return (t(lang, "manual_pay_screen", oid=order["id"], title=plan_title(order["plan_id"], lang),
              price=kb.money(order["amount"]), ptitle=escape(PAYMENT_TITLE), pdetails=escape(PAYMENT_DETAILS))
            + promo_line(lang, order))


def my_screen(uid: int, lang: str) -> str:
    sub = db.get_active_sub(uid)
    if not sub:
        last = db.get_latest_sub(uid)
        if last:
            return t(lang, "my_expired", expires=fmt_date(last["expires_at"]))
        return t(lang, "my_none")
    left = days_left(sub["expires_at"])
    devices = plan_device_limit(sub["plan_id"], sub["devices"])
    return t(lang, "my", plan=plan_title(sub["plan_id"], lang), expires=fmt_date(sub["expires_at"]),
             days=left, dd=days_word(lang, left), devices=devices)


def devices_screen(uid: int, lang: str) -> str | None:
    """None — если активной подписки нет; add-on карточка — для активных Basic и Premium."""
    sub = db.get_active_sub(uid)
    if not sub:
        return None
    if str(sub["plan_id"]).lower() == TRIAL_PLAN_ID:
        return t(lang, "trial_device_addon_blocked")
    if not plan_allows_device_addons(sub["plan_id"]):
        return t(lang, "device_addon_premium_only")
    devices = plan_device_limit(sub["plan_id"], sub["devices"])
    if devices >= DEVICES_MAX:
        return t(lang, "devices_max", max=DEVICES_MAX)
    return t(lang, "devices", plan=plan_title(sub["plan_id"], lang), devices=devices,
             dw=devices_word(lang, devices), price=kb.money(DEVICE_ADDON_PRICE))


def invite_screen(uid: int, bot_username: str, lang: str) -> str:
    url = f"https://t.me/{bot_username}?start=ref_{uid}"
    bonus = t(lang, "invite_bonus") if REFERRAL_BONUS_DAYS > 0 else ""
    if REFERRAL_INVITEE_BONUS_DAYS > 0:
        bonus += t(lang, "invite_bonus_friend")

    contest = db.get_referral_contest()
    if contest["start_at"] and contest["end_at"]:
        contest_status = contest["status"]
        if contest_status == "active":
            if db.utcnow() < db.parse(contest["end_at"]):
                n = db.count_referrals_between(uid, contest["start_at"], contest["end_at"])
                bonus += t(lang, "referral_contest_active", n=n, end=fmt_date(contest["end_at"]))
            else:
                bonus += t(lang, "referral_contest_ending")
        elif contest_status == "finishing":
            bonus += t(lang, "referral_contest_ending")
        elif contest_status == "finished":
            bonus += t(lang, "referral_contest_finished")

    if bonus:
        bonus += t(lang, "invite_share_hint")   # делиться ссылкой — в личке (юридическая гигиена)
    return t(lang, "invite", url=url, n=db.count_referrals(uid), n_paid=db.count_paid_referrals(uid), bonus=bonus)


def invite_url(uid: int, bot_username: str) -> str:
    return f"https://t.me/{bot_username}?start=ref_{uid}"


def lang_screen(lang: str) -> str:
    return t(lang, "lang_screen")


def cabinet_screen(lang: str) -> str:
    host = urlparse(CABINET_URL).netloc or CABINET_URL
    return t(lang, "cabinet", url=CABINET_URL, host=host)
