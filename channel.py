# -*- coding: utf-8 -*-
"""Публикация в Telegram-канал бренда.
Канал задаётся в .env: CHANNEL_ID — числовой ID (-100…) или @username канала; пусто — автопостинг выключен.
CHANNEL_LINK — публичная ссылка для кнопки в боте.

Все посты идут через бота от имени канала (или копируются без атрибуции «переслано от»),
поэтому личный аккаунт владельца нигде не светится."""
import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

import config
import dashboard
import db

log = logging.getLogger("channel")

# ── готовые посты: публикуются одной кнопкой через /postready ────────────────
READY_POSTS: dict[str, tuple[str, str]] = {
    "welcome": ("🪪 Карточка как в боте", (
        "🌐 <b>ZunoVPN</b>\n\n"
        "<blockquote expandable>⚠️ Статус: ✅ <b>Сервис работает</b></blockquote>\n"
        "<blockquote expandable>⚡ Безлимитный трафик и высокая скорость\n"
        "🔐 Шифрование Reality — не отличается от обычного HTTPS\n"
        "📱 До 3 устройств на одном ключе\n"
        "🌍 YouTube, TikTok, Telegram — без лагов\n"
        "⭐ ZunoVPN</blockquote>\n\n"
        "👉 Подключение занимает минуту: @ZunooVPN_bot\n"
        "🔔 Подпишитесь — здесь новости, акции и статус серверов."
    )),
    "launch": ("🚀 Запуск сервиса", (
        "🚀 <b>ZunoVPN запущен!</b>\n\n"
        " VPN без ограничений по скорости, который работает на телефоне, ноутбуке и телевизоре.\n\n"
        "Что внутри:\n"
        "⚡ Безлимитный трафик и высокая скорость\n"
        "🔐 Шифрование Reality — трафик не отличается от обычного HTTPS\n"
        "📱 До 3 устройств на одном ключе\n"
        "🌍 YouTube, TikTok, Telegram и любимые сайты — без лагов\n\n"
        "👉 Подключение занимает минуту: @ZunooVPN_bot\n"
        "🔔 Подпишитесь на канал — здесь будут новости, акции и статус серверов."
    )),
    "tariffs": ("💳 Тарифы", (
        "💳 <b>Тарифы ZunoVPN</b>\n\n"
        "⚡ <b>Базовая</b> — 20 ГБ за каждый месяц (30 дн. — 20 ГБ, 60 дн. — 40 ГБ, 90 дн. — 60 ГБ)\n"
        "30 дней — 69 ₽ · 60 дней — 119 ₽ · 90 дней — 149 ₽\n\n"
        "⭐ <b>Premium</b> — без дневного лимита, максимальная скорость\n"
        "30 дней — 119 ₽ · 60 дней — 209 ₽ · 90 дней — 299 ₽\n\n"
        "📱 Устройств: 1 на «Базовой» и 3 на «Premium» — ключ один на все.\n"
        "🔁 Продление прибавляется к текущему сроку, а не сжигает остаток.\n\n"
        "👉 Оформить: @ZunooVPN_bot"
    )),
    "connect": ("🔌 Как подключить", (
        "🔌 <b>Как подключиться за минуту</b>\n\n"
        "1️⃣ Откройте @ZunooVPN_bot и нажмите «🔁 Подключиться»\n"
        "2️⃣ Скопируйте ключ — он уже ждёт в карточке подписки\n"
        "3️⃣ Установите приложение: <b>Hiddify</b> (Android), <b>Streisand</b> или <b>v2Box</b> (iPhone), "
        "<b>v2rayN</b> или <b>Hiddify</b> (Windows/Mac)\n"
        "4️⃣ Нажмите «Добавить из буфера» — и всё, вы в сети 🌍\n\n"
        "💡 Один ключ работает сразу на нескольких устройствах.\n"
        "🎧 Если что-то не запускается — напишите в поддержку прямо в боте, помогаем быстро."
    )),
    "referral": ("🎁 Пригласи друга", (
        "🎁 <b>Пригласите друга — получите +5 дней бесплатно</b>\n\n"
        "Поделитесь своей ссылкой из раздела «👥 Пригласить» в боте.\n"
        "Когда друг оформит подписку, <b>вам прибавится +5 дней</b> к сроку — без ограничений по количеству друзей.\n\n"
        "💡 Бонус начисляется, если у вас есть активная подписка: продлевайте себя бесплатно сколько угодно.\n\n"
        "👉 Ваша ссылка: @ZunooVPN_bot → «👥 Пригласить»"
    )),
    "status": ("📡 Статус сервера", (
        "📡 <b>Статус сервиса</b>\n\n"
        "🟢 Сервер работает штатно, подключение стабильное.\n"
        "⚡ Нагрузка в норме, скорость не режется.\n\n"
        "Если у вас что-то не подключается — сначала проверьте, что ключ скопирован целиком, "
        "а приложение обновлено. Не помогло — пишите в поддержку: @ZunooVPN_bot"
    )),
}


def enabled() -> bool:
    return bool(config.CHANNEL_ID)


def link() -> str:
    return (config.CHANNEL_LINK or "").strip()


async def post(bot: Bot, text: str, **kw) -> bool:
    """Опубликовать текст в канал. Возвращает False, если канал не настроен или бот не админ."""
    if not enabled():
        return False
    try:
        await bot.send_message(config.CHANNEL_ID, text, disable_web_page_preview=True, **kw)
        return True
    except TelegramAPIError as e:
        log.warning("channel post failed: %s", e)
        return False


async def copy(bot: Bot, from_chat_id: int, message_id: int) -> bool:
    """Скопировать сообщение в канал как есть (текст, фото, видео) — без пометки «переслано от»."""
    if not enabled():
        return False
    try:
        await bot.copy_message(chat_id=config.CHANNEL_ID, from_chat_id=from_chat_id, message_id=message_id)
        return True
    except TelegramAPIError as e:
        log.warning("channel copy failed: %s", e)
        return False


async def is_subscribed(bot: Bot, uid: int) -> bool:
    """Подписан ли пользователь на канал. При ошибке API — True (fail-open), чтобы не запереть людей."""
    if not enabled():
        return True
    try:
        m = await bot.get_chat_member(config.CHANNEL_ID, uid)
    except TelegramAPIError as e:
        msg = str(e)
        if "member not found" in msg.lower() or "user not found" in msg.lower():
            return False
        log.warning("getChatMember %s: %s", uid, msg)
        return True
    return m.status in ("member", "administrator", "creator")


async def send_gate(bot: Bot, uid: int, lang: str) -> None:
    """Показать экран «подпишитесь на канал»."""
    import keyboards as kb
    import texts
    await bot.send_message(uid, texts.t(lang, "channel_gate"), reply_markup=kb.channel_gate(lang),
                           disable_web_page_preview=True)


async def require(bot: Bot, uid: int, lang: str, force: bool = False) -> bool:
    """True — можно работать с ботом. Иначе показывает экран подписки и возвращает False.
    Админы проходят всегда; подписка кэшируется в БД (users.channel_ok), чтобы не дёргать API на каждом
    сообщении. force=True — живая перепроверка (используем при входе в покупку: если человек отписался,
    кэш сбрасывается и бот снова просит подписку)."""
    if not config.REQUIRE_CHANNEL_SUB or not enabled() or uid in config.ADMIN_IDS:
        return True
    if not force and db.get_channel_ok(uid):
        return True
    if await is_subscribed(bot, uid):
        db.set_channel_ok(uid, True)
        return True
    db.set_channel_ok(uid, False)
    await send_gate(bot, uid, lang)
    return False


async def chat_info(bot: Bot) -> dict:
    """Проверка канала: название, тип, может ли бот писать. Для /channel."""
    if not enabled():
        return {"ok": False, "reason": "CHANNEL_ID не задан"}
    try:
        chat = await bot.get_chat(config.CHANNEL_ID)
        me = await bot.get_me()
        member = await bot.get_chat_member(config.CHANNEL_ID, me.id)
        can_post = getattr(member, "can_post_messages", False) or getattr(member, "is_chat_creator", False)
        return {"ok": True, "title": chat.title or chat.username or "?", "type": chat.type,
                "bot_status": member.status, "can_post": bool(can_post),
                "invite": getattr(chat, "invite_link", None) or link(), "username": getattr(chat, "username", None)}
    except TelegramAPIError as e:
        return {"ok": False, "reason": str(e)[:160]}


# ── автоматический пост при сбое/восстановлении сервера ─────────────────────
async def watch_loop(bot: Bot, interval: int = 60) -> None:
    """Раз в минуту смотрит, доступен ли VPN-сервер (данные берёт из семплера панели).
    Пишет в канал только при смене состояния — спама не будет."""
    prev = None
    while True:
        await asyncio.sleep(interval)
        try:
            ok = dashboard.last_server_ok()
            if ok is None:
                continue
            if prev is not None and ok != prev:
                import texts
                if ok:
                    await post(bot, texts.t("ru", "ch_recovery"))
                else:
                    await post(bot, texts.t("ru", "ch_outage"))
            prev = ok
        except Exception as e:
            log.warning("watch_loop: %s", e)
