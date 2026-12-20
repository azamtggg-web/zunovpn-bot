# -*- coding: utf-8 -*-
"""Клиентская часть: вступительная карточка, главный экран (кнопки внутри сообщения), тарифы, оплата,
устройства, приглашение, поддержка, язык. Нижней клавиатуры нет — всё кликабельно в чате."""
import logging
from html import escape
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import BaseFilter, Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (CallbackQuery, ChatMemberUpdated, FSInputFile, LabeledPrice, Message,
                           PreCheckoutQuery, ReplyKeyboardRemove)

import channel
import config
import db
import keyboards as kb
import legal
import payments
import remnawave
import screens
import service
import texts
from config import BRAND, CABINET_URL, DEVICES_MAX, DEVICE_ADDON_ID, DEVICE_ADDON_PRICE, LANGS, PLAN_BY_ID, \
    ROLLY_ENABLED, TIERS

log = logging.getLogger("user")
router = Router(name="user")
_ASSETS = Path(__file__).resolve().parent.parent / "assets"
LOGO = _ASSETS / "logo.jpg"
BANNER = _ASSETS / "banner.mp4"   # приветственная анимация (играет как GIF)
_banner_file_id: str | None = None                            # Telegram file_id — не загружаем файл при каждом /start


class NotBanned(BaseFilter):
    async def __call__(self, event) -> bool:
        uid = getattr(getattr(event, "from_user", None), "id", None)
        return uid is not None and not db.is_banned(uid)


router.message.filter(NotBanned())
router.callback_query.filter(NotBanned())

_pending_promo: dict[int, str] = {}   # uid -> промокод, выбранный на карточке тарифа (до нажатия «Оплатить»)


class PromoStates(StatesGroup):
    enter = State()   # ждём от пользователя текст промокода


def _promo_for(uid: int) -> tuple[str, int] | None:
    """(код, дней) для карточки тарифа — если пользователь выбрал промокод и тот ещё существует."""
    code = _pending_promo.get(uid)
    p = db.get_promo(code) if code else None
    return (code, int(p["days"])) if p else None


def _attach_promo(uid: int, oid: int, code: str | None) -> None:
    """Привязать промокод к только что созданному/найденному заказу. Недействительный — молча снять."""
    code = db.normalize_promo(code) if code else None
    p = db.get_promo(code) if code else None
    if p and not db.promo_error(code, uid):
        db.set_order_promo(oid, code, int(p["days"]))
    else:
        db.set_order_promo(oid, None, 0)


def _find_open_order_at_price(uid: int, plan_id: str, price: int, *,
                              provider: str | None = None, via: str | None = None,
                              currency: str | None = None):
    """Reuse only an invoice from the same provider/currency; expire stale-price RUB orders."""
    order = db.find_open_order(uid, plan_id, provider=provider, currency=currency, via=via)
    if order and int(order["amount"]) != int(price):
        # Keep any late payment tied to its original amount/order; create a fresh order below.
        db.set_order_status(int(order["id"]), "expired")
        return None
    return order


def L(uid: int) -> str:
    return db.get_lang(uid)


async def edit(cb: CallbackQuery, text: str, reply_markup=None) -> None:
    try:
        await cb.message.edit_text(text, reply_markup=reply_markup, disable_web_page_preview=True)
    except Exception:  # noqa: BLE001 — сообщение слишком старое / недоступно
        await cb.message.answer(text, reply_markup=reply_markup, disable_web_page_preview=True)
    await cb.answer()


async def remove_reply_kb(bot: Bot, chat_id: int) -> None:
    """Убрать старую нижнюю клавиатуру у тех, кто заходил до редизайна (сообщение сразу удаляется)."""
    try:
        m = await bot.send_message(chat_id, "…", reply_markup=ReplyKeyboardRemove())
        await m.delete()
    except Exception:  # noqa: BLE001
        pass


async def send_key(bot: Bot, chat_id: int, uid: int, lang: str) -> None:
    """Ключ отдельным сообщением-кодом: у такого сообщения Telegram показывает кнопку «копировать»."""
    await service.refresh_key(uid)
    key = screens.key_message(uid)
    if key:
        await bot.send_message(chat_id, texts.t(lang, "key_header"))
        await bot.send_message(chat_id, key)


async def send_main(bot: Bot, uid: int, chat_id: int | None = None, remove_kb: bool = False) -> None:
    """Главный экран как в референсе: одна карточка статуса (ключ внутри неё) с кнопками внутри сообщения."""
    lang = L(uid)
    chat_id = chat_id or uid
    if remove_kb:
        await remove_reply_kb(bot, chat_id)
    await bot.send_message(chat_id, screens.main_screen(uid, lang), reply_markup=kb.main_inline(lang, uid),
                           disable_web_page_preview=True)


async def send_intro(bot: Bot, uid: int) -> None:
    """Вступительная карточка: анимированный баннер (или логотип) + «Что умеет этот бот?» + кнопка «Старт»."""
    global _banner_file_id
    lang = L(uid)
    me = await bot.me()
    caption = screens.intro_screen(lang, me.username)
    if _banner_file_id or BANNER.exists():
        try:
            msg = await bot.send_animation(uid, _banner_file_id or FSInputFile(BANNER), caption=caption,
                                           reply_markup=kb.intro(lang))
            if msg.animation and msg.animation.file_id:
                _banner_file_id = msg.animation.file_id
            return
        except Exception as e:  # noqa: BLE001 — баннер не отправился, покажем логотип
            log.warning("banner send failed: %s", e)
    if LOGO.exists():
        await bot.send_photo(uid, FSInputFile(LOGO), caption=caption, reply_markup=kb.intro(lang))
    else:
        await bot.send_message(uid, caption, reply_markup=kb.intro(lang), disable_web_page_preview=True)


# ── разделы (общие для команд и инлайн-кнопок) ──
def gated(uid: int) -> bool:
    """Раздел закрыт: нет активной подписки и включён гейт (GATE_WITHOUT_SUB)."""
    return not kb.has_sub(uid)


async def deny(bot: Bot, uid: int, lang: str, cb: CallbackQuery | None = None) -> None:
    """Сообщаем, что раздел доступен только с подпиской, и даём кнопку покупки."""
    if cb is not None:
        await cb.answer(texts.t(lang, "need_sub_alert"), show_alert=True)
    await bot.send_message(uid, texts.t(lang, "need_sub"), reply_markup=kb.buy_inline(lang),
                           disable_web_page_preview=True)


async def show_devices(bot: Bot, uid: int, lang: str) -> None:
    sub = db.get_active_sub(uid)
    if not sub:
        return await bot.send_message(uid, texts.t(lang, "no_sub_for_devices"))
    if str(sub["plan_id"]).lower() == config.TRIAL_PLAN_ID:
        return await bot.send_message(uid, texts.t(lang, "trial_device_addon_blocked"))
    limit = config.plan_device_limit(sub["plan_id"], sub["devices"])
    if not config.plan_allows_device_addons(sub["plan_id"]):
        return await bot.send_message(uid, texts.t(lang, "device_addon_premium_only"))
    if limit >= DEVICES_MAX:
        return await bot.send_message(uid, texts.t(lang, "devices_max", max=DEVICES_MAX))
    await bot.send_message(uid, screens.devices_screen(uid, lang), reply_markup=kb.devices(lang, sub["plan_id"]),
                           disable_web_page_preview=True)


async def show_invite(bot: Bot, uid: int, lang: str) -> None:
    me = await bot.me()
    await bot.send_message(uid, screens.invite_screen(uid, me.username, lang),
                           reply_markup=kb.invite_share(screens.invite_url(uid, me.username)),
                           disable_web_page_preview=True)


async def show_my(bot: Bot, uid: int, lang: str) -> None:
    await bot.send_message(uid, screens.my_screen(uid, lang), reply_markup=kb.my_actions(lang),
                           disable_web_page_preview=True)


async def show_cabinet(bot: Bot, uid: int, lang: str) -> None:
    if not CABINET_URL:
        return await show_my(bot, uid, lang)
    await bot.send_message(uid, screens.cabinet_screen(lang), reply_markup=kb.cabinet(CABINET_URL, lang),
                           disable_web_page_preview=True)


async def show_help(bot: Bot, uid: int, lang: str) -> None:
    await bot.send_message(uid, texts.t(lang, "help"), disable_web_page_preview=True)
    await send_key(bot, uid, uid, lang)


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
    if ref == m.from_user.id or (ref is not None and not db.get_user(ref)):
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
    if not is_new:
        await remove_reply_kb(bot, m.from_user.id)  # у старых пользователей могла остаться нижняя клавиатура
    # приветствие (GIF-баннер + «Что умеет этот бот?») показывает сам Telegram ДО кнопки «Старт»
    # (BotFather → Edit Description Picture + описание бота); после /start — принятие документов (один раз
    # на редакцию), затем главный экран
    consent = db.get_consent(m.from_user.id)
    if consent and consent[1] == config.LEGAL_VERSION:
        await send_main(bot, m.from_user.id)
    else:
        await send_consent(bot, m.from_user.id)
    if is_new and ref:
        await service.award_referral_signup_bonus(bot, m.from_user.id, ref)


# ── команды ──
async def send_consent(bot: Bot, uid: int, lang: str | None = None) -> None:
    """Экран юридических документов: оферта + политика (кнопки) и «Принять и продолжить»."""
    lang = lang or L(uid)
    await bot.send_message(uid, texts.t(lang, "consent"), reply_markup=kb.consent(lang), disable_web_page_preview=True)


async def send_doc(bot: Bot, uid: int, lang: str, doc: str) -> None:
    """Текст документа частями в чат; к последней части — кнопка «Открыть в браузере»."""
    parts = legal.telegram_parts(doc, lang)
    for i, part in enumerate(parts):
        await bot.send_message(uid, part, disable_web_page_preview=True,
                               reply_markup=kb.doc_links(lang, doc) if i == len(parts) - 1 else None)


@router.callback_query(F.data == "accept")
async def cb_accept(cb: CallbackQuery, bot: Bot):
    uid = cb.from_user.id
    db.set_consent(uid, config.LEGAL_VERSION)
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except Exception:  # noqa: BLE001
        pass
    await cb.answer(texts.t(L(uid), "consent_ok"))
    await send_main(bot, uid)


@router.callback_query(F.data.startswith("doc:"))
async def cb_doc(cb: CallbackQuery, bot: Bot):
    doc = cb.data.split(":", 1)[1]
    if doc not in legal.DOCS:
        return await cb.answer()
    await cb.answer()
    await send_doc(bot, cb.from_user.id, L(cb.from_user.id), doc)


@router.message(Command("offer", "privacy"))
async def cmd_docs(m: Message, bot: Bot):
    doc = "offer" if (m.text or "").startswith("/offer") else "privacy"
    await send_doc(bot, m.from_user.id, L(m.from_user.id), doc)


@router.message(Command("menu", "help"))
async def cmd_menu(m: Message, bot: Bot):
    if (m.text or "").startswith("/help"):
        return await show_help(bot, m.from_user.id, L(m.from_user.id))
    await send_main(bot, m.from_user.id, remove_kb=True)


@router.message(Command("my", "invite", "support", "about", "devices", "lang", "partners"))
async def cmd_sections(m: Message, bot: Bot):
    cmd = (m.text or "").split(maxsplit=1)[0].lstrip("/").split("@")[0]
    uid, lang = m.from_user.id, L(m.from_user.id)
    if cmd in ("my", "invite", "devices") and gated(uid):
        return await deny(bot, uid, lang)
    if cmd == "my":
        await show_my(bot, uid, lang)
    elif cmd == "support":
        await bot.send_message(uid, texts.t(lang, "support"), disable_web_page_preview=True)
    elif cmd == "about":
        await bot.send_message(uid, screens.about_text(lang), reply_markup=kb.about(lang),
                               disable_web_page_preview=True)
    elif cmd == "partners":
        await bot.send_message(uid, screens.partners_screen(lang), reply_markup=kb.partners(lang),
                               disable_web_page_preview=True)
    elif cmd == "devices":
        await show_devices(bot, uid, lang)
    elif cmd == "lang":
        await bot.send_message(uid, screens.lang_screen(lang), reply_markup=kb.lang_select())
    elif cmd == "invite":
        await show_invite(bot, uid, lang)


def _int(s: str) -> int | None:
    """Безопасно достать число из callback-данных (битые данные — не падаем)."""
    try:
        return int(s)
    except (TypeError, ValueError):
        return None


@router.message(StateFilter(PromoStates.enter), Command("cancel"))
async def promo_cancel(m: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    await state.clear()
    await _back_to_plan(bot, m.from_user.id, L(m.from_user.id), data.get("plan_id"), data.get("card_msg_id"))


@router.message(StateFilter(PromoStates.enter), F.text & ~F.text.startswith("/"))
async def promo_got(m: Message, state: FSMContext, bot: Bot):
    """Пользователь прислал промокод: проверяем и возвращаемся к карточке тарифа."""
    uid, lang = m.from_user.id, L(m.from_user.id)
    data = await state.get_data()
    code = db.normalize_promo(m.text or "")
    err = db.promo_error(code, uid)
    if err:
        return await m.answer(texts.t(lang, f"promo_bad_{err}"))
    p = db.get_promo(code)
    _pending_promo[uid] = code
    await state.clear()
    try:
        await m.delete()   # код не остаётся в истории чата
    except TelegramAPIError:
        pass
    await _back_to_plan(bot, uid, lang, data.get("plan_id"), data.get("card_msg_id"))
    log.info("promo %s applied to pending by %s (+%s days)", code, uid, p["days"])


@router.message(F.text & ~F.text.startswith("/"))
async def msg_any(m: Message, bot: Bot, state: FSMContext):
    """Любой текст от пользователя — обращение в поддержку: копируется админам (без публичного ника),
    админ отвечает кнопкой «✉️ Ответить», ответ приходит пользователю сюда же."""
    uid = m.from_user.id
    if await state.get_state():   # пользователь отвечает на вопрос бота (промокод и т. п.) — это не поддержка
        return
    if uid in config.ADMIN_IDS:
        return await m.answer(texts.ADMIN_TEXT_HINT, disable_web_page_preview=True)
    lang = L(uid)
    await m.answer(texts.t(lang, "support_got"))
    who = screens.user_tag(db.get_user(uid))
    for aid in config.ADMIN_IDS:
        try:
            await bot.send_message(aid, texts.SUPPORT_ADMIN_NEW.format(who=who, uid=uid, lang=lang))
            await m.copy_to(aid, reply_markup=kb.support_reply(uid))
        except TelegramAPIError as e:
            log.warning("поддержка → админ %s: %s", aid, e)


@router.my_chat_member()
async def on_my_member(evt: ChatMemberUpdated, bot: Bot):
    """Бота добавили в группу/канал — сразу выходим (бот работает только в личке)."""
    if evt.chat.type in ("group", "supergroup", "channel"):
        try:
            await bot.leave_chat(evt.chat.id)
        except TelegramAPIError as e:
            log.warning("leave_chat %s: %s", evt.chat.id, e)


# ── инлайн-кнопки ──
@router.callback_query(F.data == "start")
async def cb_start(cb: CallbackQuery, bot: Bot):
    try:  # убираем кнопку «Старт» под карточкой
        await cb.message.edit_reply_markup(reply_markup=None)
    except Exception:  # noqa: BLE001
        pass
    await cb.answer()
    await send_main(bot, cb.from_user.id)


@router.callback_query(F.data == "menu")
async def cb_menu(cb: CallbackQuery, bot: Bot):
    lang = L(cb.from_user.id)
    # редактируем текущее сообщение до карточки статуса (ключ — внутри карточки) с кнопками
    await edit(cb, screens.main_screen(cb.from_user.id, lang), kb.main_inline(lang, cb.from_user.id))


@router.callback_query(F.data == "chcheck")
async def cb_chcheck(cb: CallbackQuery, bot: Bot):
    """Legacy callback: channel membership is required only for the trial flow now."""
    await cb.answer("Проверка подписки нужна только для пробного доступа." if L(cb.from_user.id) == "ru"
                    else "Channel membership is checked only for the free trial.", show_alert=True)


async def _trial_claim(cb: CallbackQuery, bot: Bot) -> None:
    uid, lang = int(cb.from_user.id), L(cb.from_user.id)
    if not db.trial_available(uid):
        return await edit(cb, texts.t(lang, "trial_not_available"), kb.main_inline(lang, uid))

    member = await channel.trial_membership(bot, uid)
    if member is None:
        return await edit(cb, texts.t(lang, "trial_channel_unavailable"), kb.main_inline(lang, uid))
    if not member:
        return await edit(cb, texts.t(lang, "trial_channel_gate"), kb.trial_gate(lang))

    await cb.answer("Выдаём пробный доступ…" if lang == "ru" else "Setting up your trial…")
    result = await service.grant_trial(bot, uid)
    if result == "issued":
        try:
            await cb.message.edit_text(screens.main_screen(uid, lang), reply_markup=kb.main_inline(lang, uid),
                                       disable_web_page_preview=True)
        except Exception:  # noqa: BLE001
            await send_main(bot, uid)
        return
    if result == "provision_error":
        return  # service already sent a safe error message and logged/notified admins
    if result == "service_unavailable":
        text = texts.t(lang, "trial_service_unavailable")
    else:
        text = texts.t(lang, "trial_not_available")
    try:
        await cb.message.edit_text(text, reply_markup=kb.main_inline(lang, uid), disable_web_page_preview=True)
    except Exception:  # noqa: BLE001
        await bot.send_message(uid, text, reply_markup=kb.main_inline(lang, uid), disable_web_page_preview=True)


@router.callback_query(F.data.in_(("trial:get", "trial:check")))
async def cb_trial_claim(cb: CallbackQuery, bot: Bot):
    await _trial_claim(cb, bot)


@router.callback_query(F.data == "trial:connected")
async def cb_trial_connected(cb: CallbackQuery):
    await cb.answer(texts.t(L(cb.from_user.id), "trial_connected_thanks"), show_alert=True)


@router.callback_query(F.data == "trial:invite")
async def cb_trial_invite(cb: CallbackQuery, bot: Bot):
    # Referral access is independent of the trial's channel gate and stays available after expiry.
    await cb.answer()
    await show_invite(bot, cb.from_user.id, L(cb.from_user.id))


@router.callback_query(F.data == "partners")
async def cb_partners(cb: CallbackQuery, bot: Bot):
    await cb.answer()
    lang = L(cb.from_user.id)
    await bot.send_message(cb.from_user.id, screens.partners_screen(lang), reply_markup=kb.partners(lang),
                           disable_web_page_preview=True)


@router.callback_query(F.data == "plans")
async def cb_plans(cb: CallbackQuery, bot: Bot):
    # цены и описание тарифов открыты всем — подписка на канал требуется только на шаге оплаты
    lang = L(cb.from_user.id)
    await edit(cb, screens.plans_screen(lang), kb.plans(lang))


@router.callback_query(F.data.startswith("tier:"))
async def cb_tier(cb: CallbackQuery):
    tid = cb.data.split(":", 1)[1]
    if tid not in TIERS:
        return await cb.answer("Недоступно", show_alert=True)
    lang = L(cb.from_user.id)
    await edit(cb, screens.tier_screen(lang, tid), kb.tier_durations(lang, tid))


@router.callback_query(F.data.startswith("plan:"))
async def cb_plan(cb: CallbackQuery):
    pid = cb.data.split(":", 1)[1]
    if pid != DEVICE_ADDON_ID and pid not in PLAN_BY_ID:
        return await cb.answer("Недоступно", show_alert=True)
    lang = L(cb.from_user.id)
    if pid == DEVICE_ADDON_ID:
        sub = db.get_active_sub(cb.from_user.id)
        if not sub:
            return await cb.answer(texts.t(lang, "no_sub_for_devices"), show_alert=True)
        if str(sub["plan_id"]).lower() == config.TRIAL_PLAN_ID:
            return await cb.answer(texts.t(lang, "trial_device_addon_blocked"), show_alert=True)
        limit = config.plan_device_limit(sub["plan_id"], sub["devices"])
        if not config.plan_allows_device_addons(sub["plan_id"]):
            return await cb.answer(texts.t(lang, "device_addon_premium_only"), show_alert=True)
        if limit >= DEVICES_MAX:
            return await cb.answer(texts.t(lang, "devices_max", max=DEVICES_MAX), show_alert=True)
    await edit(cb, screens.plan_screen(lang, pid), kb.plan_confirm(lang, pid, _promo_for(cb.from_user.id)))


def _make_stars_payload(order_type: str, code: str, uid: int, oid: int, quantity: int = 0) -> str:
    if order_type == "slot":
        payload = f"zuno:v1:slot:{code}:{int(quantity)}:{int(uid)}:{int(oid)}"
    else:
        payload = f"zuno:v1:plan:{code}:{int(uid)}:{int(oid)}"
    if len(payload.encode("utf-8")) > 128:
        raise ValueError("Telegram invoice payload exceeds 128 bytes")
    return payload


def _parse_stars_payload(payload: str) -> dict | None:
    try:
        parts = str(payload or "").split(":")
        if parts[:2] != ["zuno", "v1"]:
            return None
        if len(parts) == 6 and parts[2] == "plan":
            _, _, _, code, uid, oid = parts
            if code not in PLAN_BY_ID:
                return None
            return {"order_type": "plan", "code": code, "quantity": 0,
                    "user_id": int(uid), "order_id": int(oid)}
        if len(parts) == 7 and parts[2] == "slot":
            _, _, _, code, quantity, uid, oid = parts
            if code != DEVICE_ADDON_ID or int(quantity) != 1:
                return None
            return {"order_type": "slot", "code": code, "quantity": 1,
                    "user_id": int(uid), "order_id": int(oid)}
    except (TypeError, ValueError):
        return None
    return None


def _slot_purchase_error(uid: int, lang: str) -> str | None:
    sub = db.get_active_sub(uid)
    if not sub:
        return texts.t(lang, "no_sub_for_devices")
    if str(sub["plan_id"]).lower() == config.TRIAL_PLAN_ID:
        return texts.t(lang, "trial_device_addon_blocked")
    if not config.plan_allows_device_addons(sub["plan_id"]):
        return texts.t(lang, "device_addon_premium_only")
    limit = config.plan_device_limit(sub["plan_id"], sub["devices"])
    if limit >= DEVICES_MAX:
        return texts.t(lang, "devices_max", max=DEVICES_MAX)
    return None


@router.callback_query(F.data.startswith("buy:"))
async def cb_buy(cb: CallbackQuery, bot: Bot):
    parts = (cb.data or "").split(":")
    if len(parts) not in (2, 3) or not parts[1]:
        return await cb.answer("Недоступно", show_alert=True)
    pid = parts[1]
    currency = parts[2].lower() if len(parts) == 3 else "rub"  # old cards default to RUB
    uid = cb.from_user.id
    lang = L(uid)
    if currency not in {"rub", "stars"}:
        return await cb.answer("Недоступно", show_alert=True)

    if pid == DEVICE_ADDON_ID:
        error = _slot_purchase_error(uid, lang)
        if error:
            return await cb.answer(error, show_alert=True)
        title = "+1 устройство"
        rub_price = DEVICE_ADDON_PRICE
        stars_price = config.STARS_DEVICE_ADDON_PRICE
        order_type = "slot"
    else:
        plan = PLAN_BY_ID.get(pid)
        if not plan:
            return await cb.answer("Недоступно", show_alert=True)
        title = plan.title
        rub_price = plan.price
        stars_price = config.STARS_PRICE_BY_PLAN.get(pid, 0)
        order_type = "plan"

    if currency == "stars":
        if int(stars_price or 0) <= 0:
            return await cb.answer("Оплата Stars временно недоступна.", show_alert=True)
        oid = db.create_order(uid, pid, int(stars_price), via="stars", order_type=order_type,
                              provider="stars", currency="XTR")
        code = None if pid == DEVICE_ADDON_ID else _pending_promo.pop(uid, None)
        if code:
            _attach_promo(uid, oid, code)
        payload = _make_stars_payload(order_type, pid, uid, oid, quantity=1 if order_type == "slot" else 0)
        await cb.answer("Создаём счёт в Stars…" if lang == "ru" else "Creating Stars invoice…")
        try:
            await bot.send_invoice(
                chat_id=uid,
                title=f"{BRAND}: {title}"[:32],
                description=(f"{BRAND}: {title} · заказ #{oid}")[:255],
                payload=payload,
                provider_token="",
                currency="XTR",
                prices=[LabeledPrice(label=title[:32], amount=int(stars_price))],
            )
        except Exception as exc:  # noqa: BLE001
            db.set_order_status(oid, "canceled")
            log.exception("Stars invoice creation failed for order %s", oid)
            await service.notify_admins(bot, f"⚠️ Не удалось создать Telegram Stars invoice для заказа #{oid}: {exc}")
            return await bot.send_message(uid, texts.t(lang, "stars_invoice_error"))
        log.info("Stars invoice created provider=stars order_type=%s order_id=%s user_id=%s amount=%s XTR",
                 order_type, oid, uid, stars_price)
        return

    price = int(rub_price)
    code = None if pid == DEVICE_ADDON_ID else _pending_promo.pop(uid, None)
    if ROLLY_ENABLED:
        order = _find_open_order_at_price(uid, pid, price, provider="rollypay", via="rollypay", currency="RUB")
        oid = order["id"] if order else db.create_order(uid, pid, price, via="rollypay", order_type=order_type,
                                                        provider="rollypay", currency="RUB")
        _attach_promo(uid, oid, code)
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

    order = _find_open_order_at_price(uid, pid, price, provider="manual", via="manual", currency="RUB")
    oid = order["id"] if order else db.create_order(uid, pid, price, via="manual", order_type=order_type,
                                                    provider="manual", currency="RUB")
    _attach_promo(uid, oid, code)
    order = db.get_order(oid)
    await edit(cb, screens.manual_pay_screen(lang, order), kb.manual_pay(lang, oid))


@router.pre_checkout_query()
async def pre_checkout_stars(query: PreCheckoutQuery):
    """Fast integrity/eligibility check; Telegram requires a response within 10 seconds."""
    uid = int(query.from_user.id)
    lang = L(uid)
    payload = _parse_stars_payload(query.invoice_payload)
    error = None
    if not payload or int(payload["user_id"]) != uid:
        error = "Счёт недействителен. Откройте оплату заново из меню." if lang == "ru" else "Invalid invoice. Start checkout again from the menu."
    else:
        order = db.get_order(int(payload["order_id"]))
        kind = payload["order_type"]
        code = payload["code"]
        expected = (config.STARS_DEVICE_ADDON_PRICE if kind == "slot"
                    else config.STARS_PRICE_BY_PLAN.get(code, 0))
        valid_order = bool(
            order and int(order["user_id"]) == uid and str(order["status"]) == "new"
            and str(order["provider"]) == "stars" and str(order["via"]) == "stars"
            and str(order["currency"]) == "XTR" and str(order["order_type"]) == kind
            and str(order["plan_id"]) == code
        )
        if not valid_order or int(expected or 0) <= 0:
            error = "Заказ недействителен или уже обработан. Создайте новый счёт." if lang == "ru" else "This order is invalid or already processed. Create a new invoice."
        elif (str(query.currency) != "XTR" or int(query.total_amount) != int(order["amount"])
              or int(order["amount"]) != int(expected)):
            error = "Сумма счёта не совпадает. Создайте новый счёт." if lang == "ru" else "Invoice amount mismatch. Create a new invoice."
        elif kind == "slot":
            error = _slot_purchase_error(uid, lang)

    if error:
        log.warning("Stars pre_checkout rejected provider=stars user_id=%s payload=%r reason=%s",
                    uid, query.invoice_payload, error)
        await query.answer(ok=False, error_message=error)
        return
    log.info("Stars pre_checkout accepted provider=stars order_type=%s order_id=%s user_id=%s amount=%s XTR",
             payload["order_type"], payload["order_id"], uid, query.total_amount)
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def successful_payment_stars(message: Message, bot: Bot):
    """Persist Telegram's successful_payment exactly once, then reuse the RollyPay issuance pipeline."""
    payment = message.successful_payment
    if payment is None or message.from_user is None:
        return
    parsed = _parse_stars_payload(payment.invoice_payload)
    order_id = int(parsed["order_id"]) if parsed else 0
    order_type = str(parsed["order_type"]) if parsed else "invalid"
    result = db.record_stars_payment(
        charge_id=str(payment.telegram_payment_charge_id or ""),
        order_id=order_id,
        user_id=int(message.from_user.id),
        amount=int(payment.total_amount),
        order_type=order_type,
        currency=str(payment.currency or ""),
    )
    log.info("Stars successful_payment provider=stars order_type=%s order_id=%s user_id=%s "
             "amount=%s currency=%s charge_id=%s result=%s",
             order_type, order_id, message.from_user.id, payment.total_amount, payment.currency,
             payment.telegram_payment_charge_id, result)
    lang = L(message.from_user.id)
    order = db.get_order(order_id) if order_id > 0 else None
    if result in {"new", "retry"}:
        service.schedule(service.on_payment_paid(bot, order_id, str(payment.telegram_payment_charge_id or "")))
        await message.answer(texts.t(lang, "stars_payment_received"))
        return
    if result == "duplicate":
        # A duplicated update may be the only retry trigger after a transient panel failure.
        if order and str(order["status"]) == "paid":
            service.schedule(service.on_payment_paid(bot, order_id, str(payment.telegram_payment_charge_id or "")))
        return
    if result == "extra":
        await service.notify_admins(
            bot, f"⚠️ Повторный Telegram Stars платёж без повторной выдачи: charge "
                 f"<code>{escape(str(payment.telegram_payment_charge_id or '')[:100])}</code>\n"
                 + (service.order_brief(order, "duplicate Stars charge") if order else f"order_id={order_id}"),
        )
        await message.answer(texts.t(lang, "stars_payment_extra"))
        return
    await service.notify_admins(
        bot, "⚠️ Telegram Stars платёж не сопоставлен с действительным заказом; выдача не выполнялась.\n"
             f"user_id=<code>{message.from_user.id}</code> · order_id={order_id} · order_type={escape(order_type)} · "
             f"amount={int(payment.total_amount)} {escape(str(payment.currency or ''))} · "
             f"charge_id=<code>{escape(str(payment.telegram_payment_charge_id or '')[:100])}</code>",
    )
    await message.answer(texts.t(lang, "stars_payment_review"))


# ── промокод на карточке тарифа ──
async def _back_to_plan(bot: Bot, uid: int, lang: str, pid: str | None, msg_id: int | None) -> None:
    """Вернуть карточку тарифа (с учётом выбранного промокода) вместо вопроса про промокод."""
    if not pid or pid not in PLAN_BY_ID:
        return await send_main(bot, uid)
    markup = kb.plan_confirm(lang, pid, _promo_for(uid))
    if msg_id:
        try:
            return await bot.edit_message_text(screens.plan_screen(lang, pid), chat_id=uid, message_id=msg_id,
                                               reply_markup=markup, disable_web_page_preview=True)
        except TelegramAPIError:
            pass
    await bot.send_message(uid, screens.plan_screen(lang, pid), reply_markup=markup, disable_web_page_preview=True)


@router.callback_query(F.data.startswith("promo:ask:"))
async def cb_promo_ask(cb: CallbackQuery, state: FSMContext):
    """«🏷 Промокод» на карточке тарифа → просим прислать код сообщением."""
    uid, lang = cb.from_user.id, L(cb.from_user.id)
    pid = cb.data.split(":", 2)[2]
    if pid not in PLAN_BY_ID:
        return await cb.answer()
    await state.set_state(PromoStates.enter)
    await state.update_data(plan_id=pid, card_msg_id=cb.message.message_id)
    await edit(cb, texts.t(lang, "promo_enter_prompt"), kb.promo_enter(lang))


@router.callback_query(F.data.startswith("promo:clear:"))
async def cb_promo_clear(cb: CallbackQuery):
    """Кнопка с уже выбранным промокодом — нажатие убирает его."""
    uid, lang = cb.from_user.id, L(cb.from_user.id)
    pid = cb.data.split(":", 2)[2]
    _pending_promo.pop(uid, None)
    try:
        await cb.message.edit_text(screens.plan_screen(lang, pid), reply_markup=kb.plan_confirm(lang, pid, None),
                                   disable_web_page_preview=True)
    except Exception:  # noqa: BLE001
        pass
    await cb.answer(texts.t(lang, "promo_cleared"))


@router.callback_query(F.data == "promo:cancel", StateFilter(PromoStates.enter))
async def cb_promo_cancel(cb: CallbackQuery, state: FSMContext, bot: Bot):
    data = await state.get_data()
    await state.clear()
    await _back_to_plan(bot, cb.from_user.id, L(cb.from_user.id), data.get("plan_id"), data.get("card_msg_id"))




@router.callback_query(F.data.startswith("check:"))
async def cb_check(cb: CallbackQuery, bot: Bot):
    oid = _int(cb.data.split(":", 1)[1])
    if oid is None:
        return await cb.answer()
    lang = L(cb.from_user.id)
    order = db.get_order(oid)
    if not order or order["user_id"] != cb.from_user.id:
        return await cb.answer("—", show_alert=True)
    if order["status"] == "issued":
        return await cb.answer("✅" if lang != "ru" else "Оплата уже получена ✅")
    if order["status"] == "paid":
        if remnawave.enabled():
            await cb.answer("🔄" if lang != "ru" else "Повторяем выдачу доступа…")
            service.schedule(service.on_payment_paid(bot, oid, order["payment_id"]))
            await edit(cb, texts.t(lang, "paid_wait_key", oid=oid))
            return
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
    oid = _int(cb.data.split(":", 1)[1])
    if oid is None:
        return await cb.answer()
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
async def cb_help(cb: CallbackQuery, bot: Bot):
    if gated(cb.from_user.id):
        return await deny(bot, cb.from_user.id, L(cb.from_user.id), cb)
    await cb.answer()
    await show_help(bot, cb.from_user.id, L(cb.from_user.id))


@router.callback_query(F.data == "devices")
async def cb_devices(cb: CallbackQuery, bot: Bot):
    if gated(cb.from_user.id):
        return await deny(bot, cb.from_user.id, L(cb.from_user.id), cb)
    await cb.answer()
    await show_devices(bot, cb.from_user.id, L(cb.from_user.id))


@router.callback_query(F.data == "invite")
async def cb_invite(cb: CallbackQuery, bot: Bot):
    if gated(cb.from_user.id):
        return await deny(bot, cb.from_user.id, L(cb.from_user.id), cb)
    await cb.answer()
    await show_invite(bot, cb.from_user.id, L(cb.from_user.id))


@router.callback_query(F.data == "support")
async def cb_support(cb: CallbackQuery, bot: Bot):
    await cb.answer()
    await bot.send_message(cb.from_user.id, texts.t(L(cb.from_user.id), "support"), disable_web_page_preview=True)


@router.callback_query(F.data == "about")
async def cb_about(cb: CallbackQuery, bot: Bot):
    await cb.answer()
    lang = L(cb.from_user.id)
    await bot.send_message(cb.from_user.id, screens.about_text(lang), reply_markup=kb.about(lang),
                           disable_web_page_preview=True)


@router.callback_query(F.data.in_(("cabinet", "my")))
async def cb_cabinet(cb: CallbackQuery, bot: Bot):
    await cb.answer()
    lang = L(cb.from_user.id)
    if cb.data == "my" or not CABINET_URL:
        await show_my(bot, cb.from_user.id, lang)
    else:
        await show_cabinet(bot, cb.from_user.id, lang)


@router.callback_query(F.data == "lang")
async def cb_lang_screen(cb: CallbackQuery, bot: Bot):
    await cb.answer()
    await bot.send_message(cb.from_user.id, screens.lang_screen(L(cb.from_user.id)), reply_markup=kb.lang_select())
