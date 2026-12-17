# -*- coding: utf-8 -*-
"""Админ-часть: заказы, подтверждение оплаты, выдача ключа, статистика, рассылка, ручная выдача, бан."""
import logging
import re
from datetime import timedelta
from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import BaseFilter, Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import db
import keyboards as kb
import remnawave
import payments
import screens
import service
import texts
import config
from config import ADMIN_IDS, DEVICE_ADDON_ID, PLAN_BY_ID

log = logging.getLogger("admin")
router = Router(name="admin")


class IsAdmin(BaseFilter):
    async def __call__(self, message: Message) -> bool:
        return bool(message.from_user and message.from_user.id in ADMIN_IDS)


def cb_is_admin(cb: CallbackQuery) -> bool:
    return cb.from_user.id in ADMIN_IDS


def _int(s: str) -> int | None:
    """Безопасно достать число из callback-данных (битые данные — не падаем)."""
    try:
        return int(s)
    except (TypeError, ValueError):
        return None


class AdminStates(StatesGroup):
    waiting_key = State()
    waiting_broadcast = State()
    waiting_broadcast_confirm = State()
    waiting_reply = State()
    waiting_post = State()


# ── меню ──
@router.message(Command("admin"), IsAdmin())
async def cmd_admin(m: Message):
    await m.answer(texts.ADMIN_HELP, reply_markup=kb.admin_menu(), disable_web_page_preview=True)


@router.callback_query(F.data == "adm:menu")
async def cb_admin_menu(cb: CallbackQuery):
    if not cb_is_admin(cb):
        return await cb.answer("Нет доступа", show_alert=True)
    await cb.message.edit_text(texts.ADMIN_HELP, reply_markup=kb.admin_menu(), disable_web_page_preview=True)
    await cb.answer()


# ── заказы ──
async def send_orders(bot: Bot, chat_id: int) -> None:
    rows = db.open_orders()
    if not rows:
        return await bot.send_message(chat_id, "✅ Заказов в работе нет.")
    await bot.send_message(chat_id, f"🛒 <b>Заказов в работе: {len(rows)}</b>")
    for o in rows:
        prefix = "💰 Оплачен (RollyPay), ждёт ключа" if o["status"] == "paid" else "⏳ Ждёт подтверждения оплаты"
        await bot.send_message(chat_id, f"{prefix}\n" + service.order_brief(o),
                               reply_markup=kb.admin_order(o), disable_web_page_preview=True)


@router.message(Command("orders"), IsAdmin())
async def cmd_orders(m: Message, bot: Bot):
    await send_orders(bot, m.chat.id)


@router.callback_query(F.data == "adm:orders")
async def cb_orders(cb: CallbackQuery, bot: Bot):
    if not cb_is_admin(cb):
        return await cb.answer("Нет доступа", show_alert=True)
    await send_orders(bot, cb.message.chat.id)
    await cb.answer()


async def start_key_issue(bot: Bot, msg: Message, state: FSMContext, order_id: int | None, uid: int,
                          plan_id: str) -> None:
    """Для обычного тарифа — просим ключ; для докупки устройства — начисляем сразу (ключ не нужен)."""
    u = db.get_user(uid)
    plan = PLAN_BY_ID.get(plan_id)
    admin_id = msg.from_user.id if msg.from_user else 0
    if plan_id == DEVICE_ADDON_ID:
        synced = await service.grant_device(bot, uid, order_id, admin_id)
        if not synced:
            return await msg.answer(f"⚠️ Оплата/выдача доп. устройства для {screens.user_tag(u)} "
                                    f"(id <code>{uid}</code>) требует проверки: панель не подтвердила обновление. "
                                    f"Заказ остаётся в работе, если он был оформлен.")
        return await msg.answer(f"📱 +1 устройство начислено: {screens.user_tag(u)} (id <code>{uid}</code>).")
    if remnawave.enabled():
        # автовыдача: пользователь в панели Remnawave создаётся сам, ключ уходит клиенту сразу
        try:
            await service.issue_key(bot, uid=uid, plan_id=plan_id, order_id=order_id,
                                    key_text=None, key_file_id=None, admin_id=admin_id)
        except Exception as e:  # noqa: BLE001
            log.exception("auto issue failed")
            await msg.answer(f"⚠️ Автовыдача не удалась ({e}). Можно ввести ключ вручную — пришлите его сообщением.")
        else:
            sub = db.get_active_sub(uid)
            return await msg.answer(f"✅ Ключ выдан автоматически: {screens.user_tag(u)} → "
                                    f"до {screens.fmt_date(sub['expires_at'])}"
                                    f"{f', заказ #{order_id} закрыт' if order_id else ''}.\n"
                                    f"👤 Пользователь панели: <code>{remnawave.username_for(uid)}</code>")
    await state.set_state(AdminStates.waiting_key)
    await state.update_data(order_id=order_id, user_id=uid, plan_id=plan_id)
    who = f"{screens.user_tag(u)} (id <code>{uid}</code>)"
    await msg.answer(texts.ASK_KEY.format(who=who, plan=plan.title if plan else plan_id),
                     disable_web_page_preview=True)


@router.callback_query(F.data.startswith("adm:ok:"))
async def cb_ok(cb: CallbackQuery, state: FSMContext, bot: Bot):
    if not cb_is_admin(cb):
        return await cb.answer("Нет доступа", show_alert=True)
    oid = _int(cb.data.rsplit(":", 1)[1])
    if oid is None:
        return await cb.answer()
    order = db.get_order(oid)
    if not order or order["status"] not in ("awaiting", "new"):
        return await cb.answer("Заказ уже обработан", show_alert=True)
    db.set_order_status(oid, "paid", cb.from_user.id)
    await service.safe_send(bot, order["user_id"], texts.t(db.get_lang(order["user_id"]), "paid_wait_key", oid=oid))
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.answer(f"✅ Заказ #{oid}: оплата подтверждена. Теперь выдайте ключ.",
                            reply_markup=kb.admin_order(db.get_order(oid)))
    await start_key_issue(bot, cb.message, state, oid, order["user_id"], order["plan_id"])
    await cb.answer()


@router.callback_query(F.data.startswith("adm:no:"))
async def cb_no(cb: CallbackQuery, bot: Bot):
    if not cb_is_admin(cb):
        return await cb.answer("Нет доступа", show_alert=True)
    oid = _int(cb.data.rsplit(":", 1)[1])
    if oid is None:
        return await cb.answer()
    order = db.get_order(oid)
    if not order or order["status"] in ("issued", "rejected", "paid"):
        return await cb.answer("Заказ уже обработан", show_alert=True)
    db.set_order_status(oid, "rejected", cb.from_user.id)
    await service.safe_send(bot, order["user_id"], texts.t(db.get_lang(order["user_id"]), "order_rejected", oid=oid))
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.answer(f"❌ Заказ #{oid} отклонён, клиент уведомлён.")
    await cb.answer()


@router.callback_query(F.data.startswith("adm:key:"))
async def cb_key(cb: CallbackQuery, state: FSMContext, bot: Bot):
    if not cb_is_admin(cb):
        return await cb.answer("Нет доступа", show_alert=True)
    oid = _int(cb.data.rsplit(":", 1)[1])
    if oid is None:
        return await cb.answer()
    order = db.get_order(oid)
    if not order or order["status"] not in ("paid", "awaiting", "new"):
        return await cb.answer("Заказ уже обработан", show_alert=True)
    if order["status"] != "paid":
        db.set_order_status(oid, "paid", cb.from_user.id)
    await start_key_issue(bot, cb.message, state, oid, order["user_id"], order["plan_id"])
    await cb.answer()


# ── получение ключа от админа ──
@router.message(StateFilter(AdminStates.waiting_key), IsAdmin(), Command("cancel"))
async def key_cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Отменено. Заказ остаётся в списке: /orders")


@router.message(StateFilter(AdminStates.waiting_key), IsAdmin())
async def key_got(m: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    key_text = None
    key_file_id = None
    if m.document:
        key_file_id = m.document.file_id
    elif m.text and not m.text.startswith("/"):
        key_text = m.text.strip()
    else:
        return await m.answer("Пришлите ключ текстом или файлом. /cancel — отмена.")

    plan_id = data["plan_id"]
    uid = data["user_id"]
    order_id = data.get("order_id")
    try:
        await service.issue_key(bot, uid=uid, plan_id=plan_id, order_id=order_id,
                                key_text=key_text, key_file_id=key_file_id, admin_id=m.from_user.id)
    except Exception as e:  # noqa: BLE001
        log.exception("issue_key failed")
        return await m.answer(f"⚠️ Не удалось выдать ключ: {e}. Попробуйте ещё раз или /cancel")
    await state.clear()
    sub = db.get_active_sub(uid)
    await m.answer(f"✅ Ключ выдан: {screens.user_tag(db.get_user(uid))} → до {screens.fmt_date(sub['expires_at'])}"
                   f"{f', заказ #{order_id} закрыт' if order_id else ''}.")


# ── ручная выдача доступа (тест / подарок) ──
@router.message(Command("grant"), IsAdmin())
async def cmd_grant(m: Message, state: FSMContext, bot: Bot):
    parts = (m.text or "").split()
    ok_plans = set(PLAN_BY_ID) | {DEVICE_ADDON_ID}
    if len(parts) != 3 or parts[2] not in ok_plans or not parts[1].isdigit():
        return await m.answer("Формат: /grant &lt;user_id&gt; &lt;plan&gt;, где plan — " +
                              ", ".join(sorted(ok_plans)) + "\nНапример: /grant 123456789 m1")
    await start_key_issue(bot, m, state, None, int(parts[1]), parts[2])


# ── статистика / пользователи ──
@router.message(Command("delorder"), IsAdmin())
async def cmd_delorder(m: Message):
    """/delorder <id> — удалить заказ, по которому ещё не выдан ключ (тестовый/ошибочный)."""
    parts = (m.text or "").split()
    oid = _int(parts[1]) if len(parts) > 1 else None
    if oid is None:
        return await m.answer("Использование: <code>/delorder &lt;номер заказа&gt;</code>")
    try:
        row = db.delete_order(oid)
    except ValueError as e:
        return await m.answer(f"⛔ Заказ №{oid}: {e}")
    if not row:
        return await m.answer(f"Заказ №{oid} не найден.")
    await m.answer(f"🗑 Заказ №{oid} удалён\n"
                   f"Пользователь: <code>{row['user_id']}</code> · тариф <code>{row['plan_id']}</code> · "
                   f"{row['amount']} ₽ · статус <code>{row['status']}</code>")


# ── RollyPay: тестовый платёж (sandbox) и отключение доступа ──
@router.message(Command("paytest"), IsAdmin())
async def cmd_paytest(m: Message):
    """/paytest [тариф] — sandbox-платёж RollyPay без денег: заказ → страница «Симулировать успешную оплату»
    → вебхук → автовыдача. Ключ выдаётся по-настоящему (продлит вашу подписку); после проверки:
    /revoke <свой id> и /delorder <id тестового заказа>."""
    if not config.ROLLY_ENABLED:
        return await m.answer("RollyPay не настроен: заполните ROLLY_API_KEY и ROLLY_SIGNING_SECRET.")
    parts = (m.text or "").split()
    pid = parts[1] if len(parts) > 1 else "b30"
    plan = PLAN_BY_ID.get(pid)
    if not plan:
        return await m.answer("Формат: /paytest &lt;тариф&gt; — " + ", ".join(sorted(PLAN_BY_ID))
                              + "\nНапример: /paytest b30")
    uid = m.from_user.id
    oid = db.create_order(uid, pid, plan.price, via="rollypay_test")
    resp = await payments.create_payment(amount=plan.price, order_id=f"{config.BRAND.lower()}-{oid}",
                                         description=f"{config.BRAND} TEST: {plan.title}", chat_id=uid, test=True)
    if not resp or not resp.get("pay_url"):
        db.set_order_status(oid, "canceled")
        return await m.answer(f"⚠️ RollyPay не создал тестовый платёж:\n<code>{resp}</code>")
    pay_id = payments.payment_id_of(resp)
    if pay_id:
        db.set_payment_id(oid, pay_id)
    await m.answer(f"🧪 Тестовый платёж <b>#{oid}</b> · {plan.title} · {plan.price} ₽ (sandbox, без денег).\n"
                   "Откройте страницу оплаты и нажмите «Симулировать успешную оплату» — ключ придёт автоматически. "
                   "Если вебхук не дошёл — «Проверить оплату».",
                   reply_markup=kb.pay_url("ru", oid, resp["pay_url"], plan.price), disable_web_page_preview=True)


@router.message(Command("revoke"), IsAdmin())
async def cmd_revoke(m: Message):
    """/revoke <user_id> — отключить доступ: удалить пользователя из панели Remnawave и погасить подписки."""
    parts = (m.text or "").split()
    uid = _int(parts[1]) if len(parts) > 1 else None
    if uid is None:
        return await m.answer("Использование: <code>/revoke &lt;user_id&gt;</code>")
    revoked = await service.revoke_user(uid)
    await m.answer(f"{'🚫' if revoked else 'ℹ️'} Пользователь <code>{uid}</code>: "
                   + ("удалён из панели, подписки погашены" if revoked else "в панели не найден, подписки погашены (если были)"))


# ── промокоды (бонусные дни к подписке; цена заказа не меняется) ──
@router.message(Command("promo"), IsAdmin())
async def cmd_promo(m: Message):
    """//promo <код> <дней> [лимит_активаций] [срок_дней] [комментарий]"""
    parts = (m.text or "").split()
    if len(parts) < 3 or not parts[2].isdigit() or int(parts[2]) <= 0:
        return await m.answer("Формат: <code>/promo &lt;код&gt; &lt;дней&gt; [лимит] [срок_дней] [комментарий]</code>\n"
                              "Например: <code>/promo GIFT7 7 100 14 новогодний</code> — +7 дней, 100 активаций, 14 дней")
    code = db.normalize_promo(parts[1])
    if not re.fullmatch(r"[A-Z0-9_-]{3,24}", code):
        return await m.answer("Код: 3–24 символа, латиница, цифры, <code>_</code> или <code>-</code> (регистр не важен).")
    days = int(parts[2])
    max_uses = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
    valid_days = int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else 0
    note = " ".join(parts[5:])[:80]
    expires = db.iso(db.utcnow() + timedelta(days=valid_days)) if valid_days else None
    if not db.create_promo(code, days, max_uses, expires, note):
        return await m.answer(f"Промокод <code>{code}</code> уже существует. Список: /promos · отключить: /promodel {code}")
    await m.answer(f"✅ Промокод <code>{code}</code>: <b>+{days} дн.</b> к подписке\n"
                   f"Лимит активаций: {max_uses or 'без лимита'} · срок: {valid_days or 'бессрочно'}"
                   f"{f' · {note}' if note else ''}\n\n"
                   f"Пользователь вводит его на карточке тарифа (кнопка «🏷 Промокод»).\n"
                   f"⚠️ Не публикуйте промокоды в канале — рассылайте через /broadcast или в личке.")


@router.message(Command("promos"), IsAdmin())
async def cmd_promos(m: Message):
    rows = db.list_promos()
    if not rows:
        return await m.answer("Промокодов пока нет. Создать: <code>/promo GIFT7 7</code>")
    out = ["🏷 <b>Промокоды</b>", ""]
    for p in rows:
        st = "✅" if p["active"] else "⛔"
        exp = screens.fmt_date(p["expires_at"]) if p["expires_at"] else "бессрочно"
        out.append(f"{st} <code>{p['code']}</code> · +{p['days']} дн. · активаций: {p['uses']}/{p['max_uses'] or '∞'} · до {exp}"
                   + (f" · {p['note']}" if p['note'] else ""))
    await m.answer("\n".join(out))


@router.message(Command("promodel", "promoon"), IsAdmin())
async def cmd_promo_toggle(m: Message):
    parts = (m.text or "").split()
    if len(parts) != 2:
        return await m.answer("Формат: /promodel &lt;код&gt; — отключить · /promoon &lt;код&gt; — включить снова")
    code = db.normalize_promo(parts[1])
    if not db.set_promo_active(code, parts[0].lstrip("/").split("@")[0] == "promoon"):
        return await m.answer(f"Промокод <code>{code}</code> не найден. Список: /promos")
    await m.answer(f"{'✅ Промокод включён' if parts[0].startswith('/promoon') else '⛔ Промокод отключён'}: <code>{code}</code>")


# ── канал: «Статус сервера» ──
@router.message(Command("statuspost", "statuspreview"), IsAdmin())
async def cmd_statuspost(m: Message, bot: Bot):
    """/statuspost — опубликовать «Статус сервера» сейчас; /statuspreview — показать текст без публикации."""
    import channel as ch
    if not ch.enabled():
        return await cmd_channel(m, bot)
    text = await ch.collect_status()
    if not text:
        return await m.answer("⚠️ Сервер сейчас недоступен — публиковать статус не нужно (при сбое сработает автопост).")
    if (m.text or "").startswith("/statuspreview"):
        return await m.answer(text)
    if await ch.post(bot, text):
        await m.answer("✅ Статус опубликован в канале.")
    else:
        await m.answer("⚠️ Не удалось опубликовать. Проверьте канал: /channel")


@router.message(Command("channel"), IsAdmin())
async def cmd_channel(m: Message, bot: Bot):
    """/channel — проверить, подключён ли канал и может ли бот в него писать."""
    import channel as ch
    if not ch.enabled():
        return await m.answer("📢 Канал не подключён.\n\nДобавьте в <code>.env</code> и на Render:\n"
                              "<code>CHANNEL_ID</code> — ID канала (например <code>@zunovpn</code> или <code>-100…</code>)\n"
                              "<code>CHANNEL_LINK</code> — ссылка <code>https://t.me/…</code> для кнопки в боте")
    info = await ch.chat_info(bot)
    if not info.get("ok"):
        return await m.answer(f"⚠️ Канал <code>{config.CHANNEL_ID}</code> недоступен:\n<code>{info.get('reason')}</code>\n\n"
                              "Проверьте, что бот добавлен администратором канала с правом «Публикация сообщений».")
    st = "✅ бот может публиковать" if info.get("can_post") else "⛔ у бота НЕТ права публиковать сообщения"
    await m.answer(f"📢 Канал подключён\n\nНазвание: <b>{info.get('title')}</b>\n"
                   f"Тип: <code>{info.get('type')}</code> · бот: <code>{info.get('bot_status')}</code>\n{st}")


@router.message(Command("post"), IsAdmin())
async def cmd_post(m: Message, state: FSMContext):
    """/post — опубликовать любое сообщение в канал от имени бота (без «переслано от владельца»)."""
    import channel as ch
    if not ch.enabled():
        return await cmd_channel(m, m.bot)
    await state.set_state(AdminStates.waiting_post)
    await m.answer("📢 Отправьте сообщение, которое нужно опубликовать в канал.\n\n"
                   "Можно текст, фото, видео или кружок — бот скопирует его в канал как есть.\n"
                   "Форматирование Telegram (жирный, курсив, ссылки) сохранится.\n\n/cancel — отмена.")


@router.message(StateFilter(AdminStates.waiting_post), IsAdmin(), Command("cancel"))
async def post_cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Отменено.")


@router.message(StateFilter(AdminStates.waiting_post), IsAdmin())
async def post_got(m: Message, state: FSMContext, bot: Bot):
    import channel as ch
    if await ch.copy(bot, m.chat.id, m.message_id):
        await state.clear()
        await m.answer("✅ Опубликовано в канале.")
    else:
        await m.answer("⚠️ Не удалось опубликовать. Проверьте канал командой /channel.")


@router.message(Command("postready"), IsAdmin())
async def cmd_postready(m: Message):
    """/postready — готовые посты: публикуются одной кнопкой."""
    import channel as ch
    if not ch.enabled():
        return await cmd_channel(m, m.bot)
    rows = [[InlineKeyboardButton(text=title, callback_data=f"chpost:{key}")] for key, (title, _) in ch.READY_POSTS.items()]
    await m.answer("📢 Готовые посты — нажмите, чтобы опубликовать:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("chpost:"), cb_is_admin)
async def cb_chpost(cb: CallbackQuery, bot: Bot):
    import channel as ch
    key = cb.data.split(":", 1)[1]
    item = ch.READY_POSTS.get(key)
    if not item:
        return await cb.answer("Нет такого поста", show_alert=True)
    if await ch.post(bot, item[1]):
        await cb.answer(f"✅ «{item[0]}» опубликовано", show_alert=True)
    else:
        await cb.answer("⚠️ Не удалось опубликовать", show_alert=True)


@router.message(Command("stats"), IsAdmin())
async def cmd_stats(m: Message):
    await m.answer(stats_text())


@router.callback_query(F.data == "adm:stats")
async def cb_stats(cb: CallbackQuery):
    if not cb_is_admin(cb):
        return await cb.answer("Нет доступа", show_alert=True)
    await cb.message.answer(stats_text())
    await cb.answer()


def stats_text() -> str:
    s = db.stats()
    o = s["orders"]
    names = {"new": "создан", "awaiting": "ждёт подтверждения", "paid": "оплачен, ждёт ключа",
             "issued": "выполнен", "rejected": "отклонён", "canceled": "отменён", "expired": "истёк"}
    lines = [f"📊 <b>Статистика</b>", "",
             f"👥 Пользователей: <b>{s['users']}</b>",
             f"🔑 Активных подписок: <b>{s['active_subs']}</b>",
             f"💰 Выручка (оплачено): <b>{kb.money(s['revenue'])}</b>", "", "<b>Заказы:</b>"]
    lines += [f"• {names.get(k, k)}: {v}" for k, v in o.items()] or ["• нет"]
    return "\n".join(lines)


@router.message(Command("users"), IsAdmin())
async def cmd_users(m: Message):
    await m.answer(users_text())


@router.callback_query(F.data == "adm:users")
async def cb_users(cb: CallbackQuery):
    if not cb_is_admin(cb):
        return await cb.answer("Нет доступа", show_alert=True)
    await cb.message.answer(users_text())
    await cb.answer()


def users_text() -> str:
    rows = db.recent_users(15)
    if not rows:
        return "Пока никто не запускал бота."
    out = [f"👥 Последние {len(rows)} пользователей:", ""]
    for r in rows:
        sub = db.get_active_sub(r["id"])
        st = f"✅ до {screens.fmt_date(sub['expires_at'])}" if sub else "—"
        out.append(f"• {screens.user_tag(r)} <code>{r['id']}</code> · {st}")
    return "\n".join(out)


# ── админы ──
@router.message(Command("addadmin"), IsAdmin())
async def cmd_addadmin(m: Message):
    parts = (m.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        return await m.answer("Формат: /addadmin <user_id>\nПусть друг откроет @userinfobot и пришлёт вам свой Id.")
    config.add_admin(int(parts[1]))
    await m.answer(f"✅ Пользователь {parts[1]} теперь админ (сохранено в admins.json).")


# ── бан ──
@router.message(Command("ban", "unban"), IsAdmin())
async def cmd_ban(m: Message):
    parts = (m.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        return await m.answer("Формат: /ban &lt;user_id&gt; или /unban &lt;user_id&gt;")
    flag = parts[0] == "/ban"
    db.set_banned(int(parts[1]), flag)
    await m.answer(f"{'⛔ Заблокирован' if flag else '✅ Разблокирован'} пользователь {parts[1]}")


# ── рассылка ──
@router.message(Command("broadcast"), IsAdmin())
async def cmd_broadcast(m: Message, state: FSMContext):
    await state.set_state(AdminStates.waiting_broadcast)
    await m.answer(f"📣 Пришлите сообщение для рассылки (текст, фото или видео — оно будет отправлено как есть).\n"
                   f"Получателей: <b>{db.count_users()}</b>. /cancel — отмена.")


@router.message(StateFilter(AdminStates.waiting_broadcast), IsAdmin(), Command("cancel"))
async def bcast_cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Рассылка отменена.")


@router.message(StateFilter(AdminStates.waiting_broadcast), IsAdmin())
async def bcast_got(m: Message, state: FSMContext):
    await state.set_state(AdminStates.waiting_broadcast_confirm)
    await state.update_data(chat_id=m.chat.id, message_id=m.message_id)
    await m.answer(f"Отправить это сообщение <b>{db.count_users()}</b> пользователям?",
                   reply_markup=kb.broadcast_confirm(db.count_users()))


@router.callback_query(StateFilter(AdminStates.waiting_broadcast_confirm), F.data == "adm:bcast:yes")
async def bcast_yes(cb: CallbackQuery, state: FSMContext, bot: Bot):
    if not cb_is_admin(cb):
        return await cb.answer("Нет доступа", show_alert=True)
    data = await state.get_data()
    await state.clear()
    await cb.message.edit_reply_markup(reply_markup=None)
    ids = db.all_user_ids()
    sent = 0
    for uid in ids:
        try:
            await bot.copy_message(uid, data["chat_id"], data["message_id"])
            sent += 1
        except Exception:  # noqa: BLE001
            pass
    await cb.message.answer(f"📣 Готово: отправлено {sent} из {len(ids)}.")
    await cb.answer()


@router.callback_query(StateFilter(AdminStates.waiting_broadcast_confirm), F.data == "adm:bcast:no")
async def bcast_no(cb: CallbackQuery, state: FSMContext):
    if not cb_is_admin(cb):
        return await cb.answer("Нет доступа", show_alert=True)
    await state.clear()
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.answer("Рассылка отменена.")
    await cb.answer()


@router.callback_query(F.data == "adm:broadcast")
async def cb_broadcast(cb: CallbackQuery, state: FSMContext):
    if not cb_is_admin(cb):
        return await cb.answer("Нет доступа", show_alert=True)
    await state.set_state(AdminStates.waiting_broadcast)
    await cb.message.answer(f"📣 Пришлите сообщение для рассылки (текст, фото или видео).\n"
                            f"Получателей: <b>{db.count_users()}</b>. /cancel — отмена.")
    await cb.answer()


# ── поддержка: ответ пользователю ──
@router.callback_query(F.data.startswith("sup:"))
async def cb_support_reply(cb: CallbackQuery, state: FSMContext):
    if not cb_is_admin(cb):
        return await cb.answer("Нет доступа", show_alert=True)
    uid = _int(cb.data.rsplit(":", 1)[1])
    if uid is None:
        return await cb.answer()
    await state.set_state(AdminStates.waiting_reply)
    await state.update_data(reply_to=uid)
    await cb.message.answer(texts.ADMIN_REPLY_PROMPT.format(uid=uid))
    await cb.answer()


@router.message(StateFilter(AdminStates.waiting_reply), IsAdmin(), Command("cancel"))
async def reply_cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Отменено.")


@router.message(StateFilter(AdminStates.waiting_reply), IsAdmin(), F.text)
async def reply_send(m: Message, bot: Bot, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    uid = data.get("reply_to")
    if not uid:
        return await m.answer("Не выбран получатель.")
    try:
        await bot.send_message(uid, texts.USER_SUPPORT_PREFIX + escape(m.text.strip()[:3500]))
        await m.answer(texts.ADMIN_REPLY_SENT)
    except TelegramAPIError as e:
        await m.answer(f"⚠️ Не удалось отправить (пользователь заблокировал бота?): {type(e).__name__}")


# ── полный сброс ключей (тестовые данные) ──
@router.message(Command("wipe"), IsAdmin())
async def cmd_wipe(m: Message):
    await m.answer("⚠️ <b>Удалить ВСЕ выданные ключи и подписки?</b>\n\n"
                   "Будут удалены: пользователи в панели Remnawave, все подписки и заказы в статусе «выдан/отклонён». "
                   "Пользователи бота и ожидающие оплаты заказы останутся.",
                   reply_markup=kb.wipe_confirm(), disable_web_page_preview=True)


@router.callback_query(F.data.in_(("adm:wipe:yes", "adm:wipe:no")))
async def cb_wipe(cb: CallbackQuery):
    if not cb_is_admin(cb):
        return await cb.answer("Нет доступа", show_alert=True)
    if cb.data == "adm:wipe:no":
        try:
            await cb.message.edit_reply_markup(reply_markup=None)
        except Exception:  # noqa: BLE001
            pass
        return await cb.answer("Отменено")
    await cb.answer("Удаляю…")
    res = await service.wipe_all_keys()
    try:
        await cb.message.edit_text(f"🧹 <b>Готово.</b>\nУдалено подписок: <b>{res['subs']}</b>, заказов: <b>{res['orders']}</b>, "
                                   f"пользователей панели: <b>{res['panel_users_removed']}</b>.")
    except Exception:  # noqa: BLE001
        pass
