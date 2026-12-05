# -*- coding: utf-8 -*-
"""Клавиатуры. С Bot API 9.4 кнопки красятся: primary (синяя), success (зелёная), danger (красная)."""
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

from config import CABINET_URL, CURRENCY, DEVICE_ADDON_ID, DEVICE_ADDON_PRICE, LANGS, PLAN_BY_ID, PLANS
from texts import t

# подписи нижнего меню по языкам (действие → текст кнопки). Нажатия ловим по любому из вариантов.
LABELS = {
    "ru": {"buy": "💳 Купить подписку", "connect": "🔌 Подключиться", "devices": "📱 Устройства",
           "invite": "👥 Пригласить", "support": "🎧 Поддержка", "cabinet": "👤 Личный кабинет",
           "about": "🌴 О сервисе", "lang": "🌐 Язык", "my": "📱 Моя подписка"},
    "en": {"buy": "💳 Buy subscription", "connect": "🔌 How to connect", "devices": "📱 Devices",
           "invite": "👥 Invite a friend", "support": "🎧 Support", "cabinet": "👤 Dashboard",
           "about": "🌴 About", "lang": "🌐 Language", "my": "📱 My subscription"},
}


def labels_for(action: str) -> set[str]:
    return {LABELS[lang][action] for lang in LABELS}


def money(amount: int) -> str:
    return f"{amount:,}".replace(",", " ") + f" {CURRENCY}"


def main_reply(lang: str) -> ReplyKeyboardMarkup:
    """Нижнее меню — как в референсе: две широкие цветные кнопки + три ряда по две."""
    second_row = ("cabinet" if CABINET_URL else "my", "invite")
    rows = [
        [KeyboardButton(text=LABELS[lang]["buy"], style="primary")],
        [KeyboardButton(text=LABELS[lang]["connect"], style="success")],
        [KeyboardButton(text=LABELS[lang]["devices"]), KeyboardButton(text=LABELS[lang]["invite"])],
        [KeyboardButton(text=LABELS[lang]["support"]), KeyboardButton(text=LABELS[lang][second_row[0]])],
        [KeyboardButton(text=LABELS[lang]["about"]), KeyboardButton(text=LABELS[lang]["lang"])],
    ]
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, is_persistent=True,
                               input_field_placeholder="…" if lang == "ru" else "Message…")


def ib(text: str, cb: str, style: str | None = None) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=cb, style=style)


def mk(rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back(lang: str, cb: str = "menu") -> list[InlineKeyboardButton]:
    return [ib("← Главное меню" if lang == "ru" else "← Main menu", cb, "danger")]


def plans(lang: str) -> InlineKeyboardMarkup:
    rows = []
    for p in PLANS:
        label = f"{p.badge + ' ' if p.badge else ''}{p.title} · {t(lang, 'plan_from', price=money(p.price))}"
        rows.append([ib(label, f"plan:{p.id}")])
    rows.append(back(lang))
    return mk(rows)


def plan_confirm(lang: str, plan_id: str) -> InlineKeyboardMarkup:
    # «Добавить устройство» (dev1) — не тариф, а услуга: берём её цену отдельно
    price = DEVICE_ADDON_PRICE if plan_id == DEVICE_ADDON_ID else PLAN_BY_ID[plan_id].price
    pay_txt = f"💳 Оплатить {money(price)}" if lang == "ru" else f"💳 Pay {money(price)}"
    back_txt = "← Назад к тарифам" if lang == "ru" else "← Back to plans"
    return mk([[ib(pay_txt, f"buy:{plan_id}", "primary")], [ib(back_txt, "plans")]])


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


def devices(lang: str) -> InlineKeyboardMarkup:
    txt = (f"➕ Докупить 1 устройство · {money(DEVICE_ADDON_PRICE)}" if lang == "ru"
           else f"➕ Add 1 device · {money(DEVICE_ADDON_PRICE)}")
    return mk([[ib(txt, f"plan:{DEVICE_ADDON_ID}", "primary")], back(lang)])


def cabinet(url: str, lang: str) -> InlineKeyboardMarkup:
    txt = "🔗 Открыть личный кабинет" if lang == "ru" else "🔗 Open dashboard"
    return mk([[InlineKeyboardButton(text=txt, url=url, style="primary")]])


def lang_select() -> InlineKeyboardMarkup:
    return mk([[ib(LANGS["ru"], "lang:ru"), ib(LANGS["en"], "lang:en")]])


def invite_share(query: str) -> InlineKeyboardMarkup:
    return mk([[InlineKeyboardButton(text="📲 Поделиться ссылкой", switch_inline_query=query)]])


def my_actions(lang: str) -> InlineKeyboardMarkup:
    help_txt = "🔌 Как подключить" if lang == "ru" else "🔌 How to connect"
    renew_txt = "💳 Продлить" if lang == "ru" else "💳 Renew"
    return mk([[ib(help_txt, "help", "success"), ib(renew_txt, "plans", "primary")]])


def admin_menu() -> InlineKeyboardMarkup:
    return mk([[ib("🛒 Заказы в работе", "adm:orders", "primary")],
               [ib("📊 Статистика", "adm:stats"), ib("👥 Пользователи", "adm:users")],
               [ib("📣 Рассылка", "adm:broadcast")]])


def admin_order(order) -> InlineKeyboardMarkup:
    if order["status"] == "awaiting":
        return mk([[ib("✅ Оплата получена", f"adm:ok:{order['id']}", "success"),
                    ib("❌ Отклонить", f"adm:no:{order['id']}", "danger")]])
    label = "📱 Добавить устройство" if order["plan_id"] == DEVICE_ADDON_ID else "🔑 Выдать ключ"
    return mk([[ib(label, f"adm:key:{order['id']}", "primary")]])


def broadcast_confirm(n: int) -> InlineKeyboardMarkup:
    return mk([[ib(f"✅ Отправить {n}", "adm:bcast:yes", "primary"),
                ib("❌ Отмена", "adm:bcast:no", "danger")]])
