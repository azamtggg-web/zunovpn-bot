# -*- coding: utf-8 -*-
"""Клавиатуры. Нижней (reply) клавиатуры нет — все кнопки инлайн, внутри сообщений.
С Bot API 9.4 кнопки красятся: primary (синяя), success (зелёная), danger (красная)."""
from urllib.parse import quote

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import config
import db
from config import ADMIN_IDS, CABINET_URL, CURRENCY, DEVICE_ADDON_ID, DEVICE_ADDON_PRICE, LANGS, PLAN_BY_ID, PLAN_TITLE_EN, PLANS, TIER_BY_PLAN, STARS_DEVICE_ADDON_PRICE, STARS_PRICE_BY_PLAN
from texts import days_word, t
import legal

# подписи кнопок главного экрана по языкам
LABELS = {
    "ru": {"buy": "💳 Купить подписку", "connect": "🔁 Подключиться", "devices": "💻 Устройства",
           "invite": "👥 Пригласить", "support": "🎧 Поддержка", "cabinet": "👤 Личный кабинет",
           "about": "🌳 О сервисе", "lang": "🌐 Язык", "my": "📱 Моя подписка",
           "trial": "🎁 Попробовать бесплатно", "partners": "🤝 Сотрудничество",
           "offer": "📄 Оферта", "privacy": "🔒 Конфиденциальность"},
    "en": {"buy": "💳 Buy subscription", "connect": "🔁 Connect", "devices": "💻 Devices",
           "invite": "👥 Invite", "support": "🎧 Support", "cabinet": "👤 Dashboard",
           "about": "🌳 About", "lang": "🌐 Language", "my": "📱 My subscription",
           "trial": "🎁 Try for free", "partners": "🤝 Partnership",
           "offer": "📄 Terms", "privacy": "🔒 Privacy"},
}


def money(amount: int) -> str:
    return f"{amount:,}".replace(",", " ") + f" {CURRENCY}"


def ib(text: str, cb: str, style: str | None = None) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=cb, style=style)


def mk(rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back(lang: str, cb: str = "menu") -> list[InlineKeyboardButton]:
    return [ib("← Главное меню" if lang == "ru" else "← Main menu", cb, "danger")]


def has_sub(uid: int | None) -> bool:
    """True — пользователю открыты все разделы (есть активная подписка или гейт выключен)."""
    if uid is None or not config.GATE_WITHOUT_SUB:
        return True
    return bool(db.get_active_sub(uid))


def buy_inline(lang: str) -> InlineKeyboardMarkup:
    """Кнопка «Купить подписку» — показываем, когда раздел закрыт из-за отсутствия подписки."""
    return mk([[ib(LABELS[lang]["buy"], "plans", "primary")]])


def channel_gate(lang: str) -> InlineKeyboardMarkup:
    """Экран обязательной подписки на канал: ссылка + кнопка перепроверки."""
    import channel
    rows = []
    if channel.link():
        rows.append([InlineKeyboardButton(text=t(lang, "channel_sub_btn"), url=channel.link())])
    rows.append([ib(t(lang, "channel_check_btn"), "chcheck", "primary")])
    return mk(rows)


def trial_gate(lang: str) -> InlineKeyboardMarkup:
    rows = []
    if config.REQUIRED_CHANNEL_URL:
        rows.append([InlineKeyboardButton(
            text="📢 Подписаться на канал" if lang == "ru" else "📢 Subscribe to channel",
            url=config.REQUIRED_CHANNEL_URL,
        )])
    rows.append([ib("✅ Проверить подписку" if lang == "ru" else "✅ Check subscription",
                    "trial:check", "primary")])
    rows.append(back(lang))
    return mk(rows)


def partners(lang: str) -> InlineKeyboardMarkup:
    message = ("Здравствуйте! Хочу обсудить сотрудничество с @ZunooVPN_bot.\n"
               "Ссылка на площадку: \nОхваты: \nФормат и условия: ")
    url = f"https://t.me/{config.PARTNERS_USERNAME}?text={quote(message, safe='')}"
    title = "✉️ Написать менеджеру" if lang == "ru" else "✉️ Message the manager"
    return mk([[InlineKeyboardButton(text=title, url=url, style="primary")], back(lang)])


def trial_connect_actions(lang: str) -> InlineKeyboardMarkup:
    help_text = "🔌 Как подключить" if lang == "ru" else "🔌 How to connect"
    support_text = "🎧 Поддержка" if lang == "ru" else "🎧 Support"
    connected = "✅ Да, всё работает" if lang == "ru" else "✅ Yes, it works"
    return mk([[ib(connected, "trial:connected", "success")],
               [ib(help_text, "help"), ib(support_text, "support")], back(lang)])


def trial_renewal(lang: str, include_invite: bool = False) -> InlineKeyboardMarkup:
    rows = [[ib("⚡ Basic", "tier:basic"), ib("⭐ Premium", "tier:premium", "primary")]]
    if include_invite:
        rows.append([ib("👥 Пригласить и получить +5 дней" if lang == "ru" else "👥 Invite friends for +5 days",
                        "trial:invite")])
    rows.append(back(lang))
    return mk(rows)


def main_inline(lang: str, uid: int | None = None) -> InlineKeyboardMarkup:
    """Главное меню как в референсе: широкая «Купить подписку» + сетка 2×2 (Устройства/Пригласить,
    Поддержка/Подключиться, О сервисе/Язык). Документы — внутри «О сервисе». MENU_LAYOUT=full — прежний вариант.
    Без активной подписки остаются только покупка, поддержка, «О сервисе» и язык."""
    L = LABELS[lang]
    trial_row = [[ib(L["trial"], "trial:get", "success")]] if uid is not None and db.trial_available(uid) else []
    if not has_sub(uid):
        rows = [[ib(L["buy"], "plans", "primary")], *trial_row,
                [ib(L["support"], "support"), ib(L["about"], "about")],
                [ib(L["partners"], "partners")], [ib(L["lang"], "lang")]]
        if uid is not None and uid in ADMIN_IDS:
            rows.append([ib("⚙️ Админ-панель" if lang == "ru" else "⚙️ Admin panel", "adm:menu", "danger")])
        return mk(rows)
    if config.MENU_LAYOUT == "full":
        return main_inline_full(lang, uid)
    rows = [
        [ib(L["buy"], "plans", "primary")],
        *trial_row,
        [ib(L["devices"], "devices"), ib(L["invite"], "invite")],
        [ib(L["support"], "support"), ib(L["connect"], "help")],
        [ib(L["about"], "about"), ib(L["partners"], "partners")],
        [ib(L["lang"], "lang")],
    ]
    if uid is not None and uid in ADMIN_IDS:
        rows.append([ib("⚙️ Админ-панель" if lang == "ru" else "⚙️ Admin panel", "adm:menu", "danger")])
    return mk(rows)


def about(lang: str) -> InlineKeyboardMarkup:
    """Кнопки под «О сервисе»: документы + канал (если ссылка задана)."""
    import channel
    L = LABELS[lang]
    rows = [[ib(L["offer"], "doc:offer"), ib(L["privacy"], "doc:privacy")]]
    if channel.link():
        rows.append([InlineKeyboardButton(text=t(lang, "channel_btn"), url=channel.link())])
    rows.append(back(lang))
    return mk(rows)


def main_inline_full(lang: str, uid: int | None = None) -> InlineKeyboardMarkup:
    """Прежнее меню (все кнопки в главном экране) — включается MENU_LAYOUT=full."""
    L = LABELS[lang]
    cab = ([InlineKeyboardButton(text=f"{L['cabinet']} ↗", url=CABINET_URL)] if CABINET_URL
           else [ib(L["my"], "my")])
    trial_row = [[ib(L["trial"], "trial:get", "success")]] if uid is not None and db.trial_available(uid) else []
    rows = [
        [ib(L["buy"], "plans", "primary")],
        *trial_row,
        [ib(L["connect"], "help", "success")],
        [ib(L["devices"], "devices"), ib(L["invite"], "invite")],
        [ib(L["support"], "support"), *cab],
        [ib(L["about"], "about"), ib(L["partners"], "partners")],
        [ib(L["lang"], "lang")],
        [ib(L["offer"], "doc:offer"), ib(L["privacy"], "doc:privacy")],
    ]
    if uid is not None and uid in ADMIN_IDS:
        rows.append([ib("⚙️ Админ-панель" if lang == "ru" else "⚙️ Admin panel", "adm:menu", "danger")])
    return mk(rows)


def consent(lang: str) -> InlineKeyboardMarkup:
    """Экран принятия документов: две ссылки на тексты + кнопка «Принять»."""
    ok = "✅ Принять и продолжить" if lang == "ru" else "✅ Accept and continue"
    off = "📄 Оферта" if lang == "ru" else "📄 Terms of Service"
    priv = "🔒 Политика конфиденциальности" if lang == "ru" else "🔒 Privacy Policy"
    return mk([[ib(off, "doc:offer"), ib(priv, "doc:privacy")], [ib(ok, "accept", "primary")]])


def doc_links(lang: str, doc: str) -> InlineKeyboardMarkup:
    txt = "🔗 Открыть в браузере / сохранить PDF" if lang == "ru" else "🔗 Open in browser / save as PDF"
    return mk([[InlineKeyboardButton(text=txt, url=legal.doc_url(doc), style="primary")]])


def intro(lang: str) -> InlineKeyboardMarkup:
    """Вступительная карточка: одна синяя кнопка «Старт»."""
    return mk([[ib("Старт" if lang == "ru" else "Start", "start", "primary")]])


def plans(lang: str) -> InlineKeyboardMarkup:
    """Шаг 1: выбор уровня подписки."""
    return mk([
        [ib(t(lang, "tier_basic_btn"), "tier:basic")],
        [ib(t(lang, "tier_premium_btn"), "tier:premium", "primary")],
        back(lang),
    ])


def tier_durations(lang: str, tier_id: str) -> InlineKeyboardMarkup:
    """Шаг 2: выбор срока для выбранного уровня."""
    rows = [[ib(f"{p.days} {days_word(lang, p.days)} — {money(p.price)}", f"plan:{p.id}")]
            for p in PLANS if p.tier == tier_id]
    rows.append([ib("← Назад" if lang == "ru" else "← Back", "plans", "danger")])
    return mk(rows)


def plan_confirm(lang: str, plan_id: str, promo: tuple[str, int] | None = None) -> InlineKeyboardMarkup:
    """Card with a currency chooser for RUB and Telegram Stars."""
    price = DEVICE_ADDON_PRICE if plan_id == DEVICE_ADDON_ID else PLAN_BY_ID[plan_id].price
    stars_price = (STARS_DEVICE_ADDON_PRICE if plan_id == DEVICE_ADDON_ID
                   else STARS_PRICE_BY_PLAN.get(plan_id))
    pay_txt = f"💳 Оплатить {money(price)}" if lang == "ru" else f"💳 Pay {money(price)}"
    rows = [[ib(pay_txt, f"buy:{plan_id}:rub", "primary")]]
    if stars_price and int(stars_price) > 0:
        stars_txt = f"⭐ Оплатить {stars_price} Stars" if lang == "ru" else f"⭐ Pay {stars_price} Stars"
        rows.append([ib(stars_txt, f"buy:{plan_id}:stars")])
    back_txt = "← Назад к тарифам" if lang == "ru" else "← Back to plans"
    terms_txt = "📄 Условия оферты" if lang == "ru" else "📄 Terms of Service"
    back_data = "plans" if plan_id == DEVICE_ADDON_ID else f"tier:{TIER_BY_PLAN[plan_id].id}"
    if config.PROMO_ENABLED and plan_id != DEVICE_ADDON_ID:
        if promo:
            code, days = promo
            rows.append([ib(t(lang, "promo_btn_set", code=code, days=days, dd=days_word(lang, days)),
                            f"promo:clear:{plan_id}")])
        else:
            rows.append([ib(t(lang, "promo_btn"), f"promo:ask:{plan_id}")])
    rows.append([InlineKeyboardButton(text=terms_txt, url=legal.doc_url("offer"))])
    rows.append([ib(back_txt, back_data)])
    return mk(rows)


def promo_enter(lang: str) -> InlineKeyboardMarkup:
    """Под вопросом «отправьте промокод»: только «Отмена» (возврат к карточке тарифа)."""
    return mk([[ib(t(lang, "promo_cancel_prompt"), "promo:cancel", "danger")]])


def pay_url(lang: str, order_id: int, url: str, amount: int) -> InlineKeyboardMarkup:
    pay_txt = f"💳 Оплатить {money(amount)}" if lang == "ru" else f"💳 Pay {money(amount)}"
    check_txt = "🔄 Проверить оплату" if lang == "ru" else "🔄 Check payment"
    return mk([[InlineKeyboardButton(text=pay_txt, url=url, style="primary")],
               [ib(check_txt, f"check:{order_id}")], back(lang)])


def manual_pay(lang: str, order_id: int) -> InlineKeyboardMarkup:
    ok_txt = "✅ Я оплатил" if lang == "ru" else "✅ I’ve paid"
    return mk([[ib(ok_txt, f"paid:{order_id}", "success")], back(lang)])


def renew(lang: str) -> InlineKeyboardMarkup:
    txt = "💳 Продлить" if lang == "ru" else "💳 Renew"
    return mk([[ib(txt, "plans", "primary")]])


def devices(lang: str, plan_id: str | None = None) -> InlineKeyboardMarkup:
    """Клавиатура докупки слота для активных Basic/Premium тарифов."""
    from config import plan_allows_device_addons
    rows = []
    if plan_id is not None and plan_allows_device_addons(plan_id):
        txt = (f"➕ Докупить 1 устройство · {money(DEVICE_ADDON_PRICE)}" if lang == "ru"
               else f"➕ Add 1 device · {money(DEVICE_ADDON_PRICE)}")
        rows.append([ib(txt, f"plan:{DEVICE_ADDON_ID}", "primary")])
    return mk(rows + [back(lang)])


def cabinet(url: str, lang: str) -> InlineKeyboardMarkup:
    txt = "🔗 Открыть личный кабинет" if lang == "ru" else "🔗 Open dashboard"
    return mk([[InlineKeyboardButton(text=txt, url=url, style="primary")], back(lang)])


def lang_select() -> InlineKeyboardMarkup:
    return mk([[ib(LANGS["ru"], "lang:ru"), ib(LANGS["en"], "lang:en")]])


def invite_share(query: str) -> InlineKeyboardMarkup:
    return mk([[InlineKeyboardButton(text="📲 Поделиться ссылкой", switch_inline_query=query)]])


def my_actions(lang: str) -> InlineKeyboardMarkup:
    help_txt = "🔌 Как подключить" if lang == "ru" else "🔌 How to connect"
    renew_txt = "💳 Продлить" if lang == "ru" else "💳 Renew"
    dev_txt = "📱 Устройства" if lang == "ru" else "📱 Devices"
    return mk([[ib(help_txt, "help", "success"), ib(renew_txt, "plans", "primary")], [ib(dev_txt, "devices")], back(lang)])


def support_reply(uid: int) -> InlineKeyboardMarkup:
    """Кнопка под сообщением пользователя в поддержку: админ жмёт и пишет ответ."""
    return mk([[ib("✉️ Ответить", f"sup:{uid}", "primary")]])


def wipe_confirm() -> InlineKeyboardMarkup:
    return mk([[ib("🧹 Да, удалить всё", "adm:wipe:yes", "danger"), ib("Отмена", "adm:wipe:no")]])


def admin_menu() -> InlineKeyboardMarkup:
    return mk([[ib("🛒 Заказы в работе", "adm:orders", "primary")],
               [ib("📊 Статистика", "adm:stats"), ib("👥 Пользователи", "adm:users")],
               [ib("📣 Рассылка", "adm:broadcast")]])


def admin_order(order) -> InlineKeyboardMarkup:
    if order["status"] == "awaiting":
        return mk([[ib("✅ Оплата получена", f"adm:ok:{order['id']}", "success"),
                    ib("❌ Отклонить", f"adm:no:{order['id']}", "danger")]])
    label = "📱 Добавить устройство" if order["plan_id"] == DEVICE_ADDON_ID else "🤖 Автовыдача"
    return mk([[ib(label, f"adm:key:{order['id']}", "primary")]])


def broadcast_confirm(n: int) -> InlineKeyboardMarkup:
    return mk([[ib(f"✅ Отправить {n}", "adm:bcast:yes", "primary"),
                ib("❌ Отмена", "adm:bcast:no", "danger")]])
