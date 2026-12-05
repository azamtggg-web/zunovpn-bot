# -*- coding: utf-8 -*-
"""Клиентская часть: главный экран, тарифы, оплата, устройства, приглашение, поддержка, язык."""
import logging

from aiogram import Bot, F, Router
from aiogram.filters import BaseFilter, Command, CommandStart
from aiogram.types import CallbackQuery, Message

import config
import db
import keyboards as kb
import payments
import screens
import service
import texts
from config import BRAND, CABINET_URL, DEVICES_MAX, DEVICE_ADDON_ID, DEVICE_ADDON_PRICE, LANGS, PLAN_BY_ID, \
    ROLLY_ENABLED

log = logging.getLogger("user")
router = Router(name="user")


class NotBanned(BaseFilter):
    async def __call__(self, event) -> bool:
        uid = getattr(getattr(event, "from_user", None), "id", None)
        return uid is not None and not db.is_banned(uid)


router.message.filter(NotBanned())
router.callback_query.filter(NotBanned())


def L(uid: int) -> str:
    return db.get_lang(uid)


async def edit(cb: CallbackQuery, text: str, reply_markup=None) -> None:
    try:
        await cb.message.edit_text(text, reply_markup=reply_markup, disable_web_page_preview=True)
    except Exception:  # noqa: BLE001 — сообщение слишком старое / недоступно
        await cb.message.answer(text, reply_markup=reply_markup, disable_web_page_preview=True)
    await cb.answer()


async def send_main(bot: Bot, uid: int, chat_id: int | None = None) -> None:
    """Главный экран как в референсе: карточка статуса, под ней — ключ отдельным сообщением."""
    lang = L(uid)
    chat_id = chat_id or uid
    await bot.send_message(chat_id, screens.main_screen(uid, lang), reply_markup=kb.main_reply(lang),
                           disable_web_page_preview=True)
    key = screens.key_message(uid)
    if key:
        await bot.send_message(chat_id, texts.t(lang, "key_header"))
        await bot.send_message(chat_id, key)


# ── /start ──
@router.message(CommandStart())
async def cmd_start(m: Message, bot: Bot):
    args = (m.text or "").split(maxsplit=1)
    ref = None
    if len(args) > 1 and args[1].startswith("ref_"):
        try:
            ref = int(args[1][4:])
        except ValueError:
            ref = None
    if ref == m.from_user.id:
        ref = None
    is_new = db.upsert_user(m.from_user, ref_by=ref)
    if config.BOOTSTRAP_ADMIN and not config.ADMIN_IDS:
        config.add_admin(m.from_user.id)
        log.warning("Первый пользователь %s (@%s) назначен администратором", m.from_user.id, m.from_user.username)
        await m.answer("🔐 <b>Вы назначены администратором бота.</b>\nПанель админа: /admin")
        try:
            from commands import ADMIN_CMDS
            from aiogram.types import BotCommandScopeChat
            await bot.set_my_commands(ADMIN_CMDS, scope=BotCommandScopeChat(chat_id=m.from_user.id))
        except Exception as e:  # noqa: BLE001
            log.warning("set admin commands: %s", e)
    elif m.from_user.id in config.ADMIN_IDS:
        # админ заходит (в т.ч. впервые) — показываем ему меню команд администратора
        try:
            from commands import ADMIN_CMDS
            from aiogram.types import BotCommandScopeChat
            await bot.set_my_commands(ADMIN_CMDS, scope=BotCommandScopeChat(chat_id=m.from_user.id))
        except Exception as e:  # noqa: BLE001
            log.warning("set admin commands: %s", e)
    await send_main(bot, m.from_user.id)
    if is_new and ref and db.get_user(ref):
        lang_ref = L(ref)
        await service.safe_send(bot, ref, texts.t(lang_ref, "invite_referrer_notify"))


# ── нижнее меню (текст кнопок зависит от языка — ловим все варианты) ──
@router.message(F.text.in_(kb.labels_for("buy")))
async def msg_buy(m: Message):
    await m.answer(screens.plans_screen(L(m.from_user.id)), reply_markup=kb.plans(L(m.from_user.id)),
                   disable_web_page_preview=True)


@router.message(F.text.in_(kb.labels_for("connect")))
async def msg_connect(m: Message):
    lang = L(m.from_user.id)
    await m.answer(texts.t(lang, "help"), disable_web_page_preview=True)
    key = screens.key_message(m.from_user.id)
    if key:
        await m.answer(texts.t(lang, "key_header"))
        await m.answer(key)


@router.message(F.text.in_(kb.labels_for("devices")))
async def msg_devices(m: Message):
    lang = L(m.from_user.id)
    sub = db.get_active_sub(m.from_user.id)
    if not sub:
        return await m.answer(texts.t(lang, "no_sub_for_devices"))
    if sub["devices"] >= DEVICES_MAX:
        return await m.answer(texts.t(lang, "devices_max", max=DEVICES_MAX))
    await m.answer(screens.devices_screen(m.from_user.id, lang), reply_markup=kb.devices(lang),
                   disable_web_page_preview=True)


@router.message(F.text.in_(kb.labels_for("invite")))
async def msg_invite(m: Message, bot: Bot):
    me = await bot.me()
    await m.answer(screens.invite_screen(m.from_user.id, me.username, L(m.from_user.id)),
                   reply_markup=kb.invite_share(screens.invite_url(m.from_user.id, me.username)),
                   disable_web_page_preview=True)


@router.message(F.text.in_(kb.labels_for("support")))
async def msg_support(m: Message):
    await m.answer(texts.t(L(m.from_user.id), "support"), disable_web_page_preview=True)


@router.message(F.text.in_(kb.labels_for("about")))
async def msg_about(m: Message):
    await m.answer(texts.t(L(m.from_user.id), "about"), disable_web_page_preview=True)


@router.message(F.text.in_(kb.labels_for("cabinet")))
async def msg_cabinet(m: Message):
    lang = L(m.from_user.id)
    if not CABINET_URL:
        return await m.answer(screens.my_screen(m.from_user.id, lang), reply_markup=kb.my_actions(lang),
                              disable_web_page_preview=True)
    await m.answer(screens.cabinet_screen(lang), reply_markup=kb.cabinet(CABINET_URL, lang),
                   disable_web_page_preview=True)


@router.message(F.text.in_(kb.labels_for("my")))
async def msg_my(m: Message):
    lang = L(m.from_user.id)
    await m.answer(screens.my_screen(m.from_user.id, lang), reply_markup=kb.my_actions(lang),
                   disable_web_page_preview=True)


@router.message(F.text.in_(kb.labels_for("lang")))
async def msg_lang(m: Message):
    await m.answer(screens.lang_screen(L(m.from_user.id)), reply_markup=kb.lang_select(),
                   disable_web_page_preview=True)


@router.message(Command("menu", "my", "invite", "support", "about", "devices", "lang"))
async def cmd_aliases(m: Message, bot: Bot):
    cmd = (m.text or "").split(maxsplit=1)[0].lstrip("/").split("@")[0]
    lang = L(m.from_user.id)
    if cmd == "my":
        return await m.answer(screens.my_screen(m.from_user.id, lang), reply_markup=kb.my_actions(lang),
                              disable_web_page_preview=True)
    if cmd == "support":
        return await m.answer(texts.t(lang, "support"), disable_web_page_preview=True)
    if cmd == "about":
        return await m.answer(texts.t(lang, "about"), disable_web_page_preview=True)
    if cmd == "devices":
        sub = db.get_active_sub(m.from_user.id)
        if not sub:
            return await m.answer(texts.t(lang, "no_sub_for_devices"))
        return await m.answer(screens.devices_screen(m.from_user.id, lang), reply_markup=kb.devices(lang),
                              disable_web_page_preview=True)
    if cmd == "lang":
        return await m.answer(screens.lang_screen(lang), reply_markup=kb.lang_select())
    if cmd == "invite":
        me = await bot.me()
        return await m.answer(screens.invite_screen(m.from_user.id, me.username, lang),
                              reply_markup=kb.invite_share(screens.invite_url(m.from_user.id, me.username)),
                              disable_web_page_preview=True)
    await send_main(bot, m.from_user.id)


# ── инлайн-кнопки ──
@router.callback_query(F.data == "menu")
async def cb_menu(cb: CallbackQuery, bot: Bot):
    lang = L(cb.from_user.id)
    # редактируем текущее сообщение до карточки статуса, ключ досылаем отдельным сообщением
    await edit(cb, screens.main_screen(cb.from_user.id, lang), None)
    key = screens.key_message(cb.from_user.id)
    if key:
        await bot.send_message(cb.from_user.id, texts.t(lang, "key_header"))
        await bot.send_message(cb.from_user.id, key)


@router.callback_query(F.data == "plans")
async def cb_plans(cb: CallbackQuery):
    await edit(cb, screens.plans_screen(L(cb.from_user.id)), kb.plans(L(cb.from_user.id)))


@router.callback_query(F.data.startswith("plan:"))
async def cb_plan(cb: CallbackQuery):
    pid = cb.data.split(":", 1)[1]
    if pid != DEVICE_ADDON_ID and pid not in PLAN_BY_ID:
        return await cb.answer("Недоступно", show_alert=True)
    lang = L(cb.from_user.id)
    if pid == DEVICE_ADDON_ID and not db.get_active_sub(cb.from_user.id):
        return await cb.answer(texts.t(lang, "no_sub_for_devices"), show_alert=True)
    await edit(cb, screens.plan_screen(lang, pid), kb.plan_confirm(lang, pid))


@router.callback_query(F.data.startswith("buy:"))
async def cb_buy(cb: CallbackQuery, bot: Bot):
    pid = cb.data.split(":", 1)[1]
    uid = cb.from_user.id
    lang = L(uid)
    if pid == DEVICE_ADDON_ID:
        title, price = "+1 устройство", DEVICE_ADDON_PRICE
    else:
        plan = PLAN_BY_ID.get(pid)
        if not plan:
            return await cb.answer("Недоступно", show_alert=True)
        title, price = plan.title, plan.price

    if ROLLY_ENABLED:
        order = db.find_open_order(uid, pid)
        oid = order["id"] if order else db.create_order(uid, pid, price, via="rollypay")
        order = db.get_order(oid)
        await cb.answer("…" if lang != "ru" else "Создаём платеж…")
        resp = await payments.create_payment(amount=price, order_id=f"{BRAND.lower()}-{oid}",
                                             description=f"{BRAND}: {title}", chat_id=uid)
        if not resp or not resp.get("pay_url"):
            db.set_order_status(oid, "canceled")
            await service.notify_admins(bot, f"⚠️ RollyPay не создал платёж для заказа #{oid}:\n<code>{resp}</code>")
            return await cb.message.answer(texts.t(lang, "pay_error"))
        pay_id = payments.payment_id_of(resp) or order["payment_id"]
        if pay_id:
            db.set_payment_id(oid, pay_id)
        return await edit(cb, screens.pay_url_screen(lang, order), kb.pay_url(lang, oid, resp["pay_url"], price))

    order = db.find_open_order(uid, pid)
    oid = order["id"] if order else db.create_order(uid, pid, price, via="manual")
    order = db.get_order(oid)
    await edit(cb, screens.manual_pay_screen(lang, order), kb.manual_pay(lang, oid))


@router.callback_query(F.data.startswith("check:"))
async def cb_check(cb: CallbackQuery, bot: Bot):
    oid = int(cb.data.split(":", 1)[1])
    lang = L(cb.from_user.id)
    order = db.get_order(oid)
    if not order or order["user_id"] != cb.from_user.id:
        return await cb.answer("—", show_alert=True)
    if order["status"] in ("paid", "issued"):
        return await cb.answer("✅" if lang != "ru" else "Оплата уже получена ✅")
    if not order["payment_id"]:
        return await cb.answer("…" if lang != "ru" else "Платёж ещё не создавался — нажмите «Оплатить»", show_alert=True)
    await cb.answer("…" if lang != "ru" else "Проверяем…")
    info = await payments.get_payment(order["payment_id"])
    if info and payments.is_paid(info):
        service.schedule(service.on_payment_paid(bot, oid, order["payment_id"]))
        await edit(cb, texts.t(lang, "paid_wait_key", oid=oid))
    else:
        status = (info or {}).get("status", "—" if lang != "ru" else "нет данных")
        await cb.message.answer(texts.t(lang, "check_pending", status=status))


@router.callback_query(F.data.startswith("paid:"))
async def cb_paid(cb: CallbackQuery, bot: Bot):
    oid = int(cb.data.split(":", 1)[1])
    lang = L(cb.from_user.id)
    order = db.get_order(oid)
    if not order or order["user_id"] != cb.from_user.id:
        return await cb.answer("—", show_alert=True)
    if order["status"] not in ("new", "awaiting"):
        return await cb.answer("✅")
    await service.on_manual_paid(bot, oid)
    await edit(cb, texts.t(lang, "paid_thanks", oid=oid))


@router.callback_query(F.data.startswith("lang:"))
async def cb_lang(cb: CallbackQuery, bot: Bot):
    lang = cb.data.split(":", 1)[1]
    if lang not in LANGS:
        return await cb.answer()
    db.set_lang(cb.from_user.id, lang)
    try:
        await cb.message.delete()
    except Exception:  # noqa: BLE001
        pass
    await cb.answer(LANGS[lang])
    await send_main(bot, cb.from_user.id)


@router.callback_query(F.data == "help")
async def cb_help(cb: CallbackQuery):
    lang = L(cb.from_user.id)
    await cb.message.answer(texts.t(lang, "help"), disable_web_page_preview=True)
    key = screens.key_message(cb.from_user.id)
    if key:
        await cb.message.answer(texts.t(lang, "key_header"))
        await cb.message.answer(key)
    await cb.answer()
