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
def _referral_post() -> str:
    """Пост про рефералку — цифры берутся из config, чтобы текст не расходился с ботом."""
    import texts
    fr = config.REFERRAL_BONUS_DAYS
    to = config.REFERRAL_INVITEE_BONUS_DAYS
    who = f"вам прибавится <b>+{fr} {texts.days_word('ru', fr)}</b>"
    if to > 0:
        who += f", а <b>другу — +{to} {texts.days_word('ru', to)}</b> к его первой покупке"
    return ("🎁 <b>Пригласите друга — и получите бонус</b>\n\n"
            f"Когда друг оформит подписку по вашей ссылке, {who}.\n\n"
            "💎 Приглашений не ограничено: приводите сколько угодно — бонус за каждого.\n\n"
            "💌 Ссылка — в разделе «👥 Пригласить» в боте. Делитесь ею в личных сообщениях "
            "с теми, кого знаете: так удобнее и вам, и им.\n\n"
            "👉 @ZunooVPN_bot → «👥 Пригласить»")


# Формулировки — только о свойствах канала (скорость, шифрование, лимиты, цена): без «обхода блокировок»,
# названий заблокированных сервисов и обещаний «невидимости» трафика (реклама VPN в РФ ограничена с 01.09.2025).
READY_POSTS: dict[str, tuple[str, str]] = {
    # закреп уже опубликован: https://t.me/zunovpn_news/5 (туториалы — посты 6–11); текст = как в канале
    # закреп = один большой пост с навигацией и всеми инструкциями; опубликован: https://t.me/zunovpn_news/13
    "pin": ("📌 Навигация + все инструкции (один пост)", (
        "🌐 <b>ZunoVPN — всё о сервисе в одном посте</b>\n"
        "\n"
        "⚡ От 69 ₽ в месяц · на «Premium» — без ограничений по трафику\n"
        "🔑 Ключ выдаётся сразу в Telegram — без сайтов и регистраций\n"
        "🔐 Протокол VLESS Reality · шифрование TLS 1.3\n"
        "📱 1 устройство на «Базовой», 3 на «Premium» — можно докупить\n"
        "🎧 Подключение и поддержка: @ZunooVPN_bot\n"
        "\n"
        "📚 <b>Навигация</b>\n"
        "🔌 Как подключиться за минуту\n"
        "🛠 Не подключается? 5 шагов\n"
        "📺 VPN на телевизоре\n"
        "🔐 Почему соединение быстрое\n"
        "⚡ Сколько скорости отнимает VPN\n"
        "☕ Публичный Wi-Fi: зачем шифровать\n"
        "\n"
        "━━━━━━━━━━━━━━\n"
        "<b>🔌 Как подключиться за минуту</b>\n"
        "\n"
        "1️⃣ Откройте @ZunooVPN_bot и нажмите «🔁 Подключиться»\n"
        "2️⃣ Скопируйте ключ — он уже ждёт в карточке подписки\n"
        "3️⃣ Установите приложение (Google Play / App Store):\n"
        "   • <b>Android</b> — Hiddify или v2rayNG\n"
        "   • <b>iPhone</b> — Hiddify, Streisand или v2Box\n"
        "   • <b>Windows / macOS</b> — Hiddify, v2rayN (Windows) или V2Box (Mac)\n"
        "4️⃣ В приложении: «+» → «Добавить из буфера» → <b>Подключить</b>. Готово 🌍\n"
        "\n"
        "💡 Ключ один на все устройства, которые входят в ваш тариф, — просто вставьте его в приложение на каждом.\n"
        "\n"
        "━━━━━━━━━━━━━━\n"
        "<b>🛠 Не подключается? Проверьте по порядку</b>\n"
        "\n"
        "1️⃣ Ключ скопирован целиком — без пробелов в начале и в конце\n"
        "2️⃣ Приложение обновлено до последней версии\n"
        "3️⃣ Включён только один VPN — два одновременно конфликтуют\n"
        "4️⃣ Выключите и включите VPN заново\n"
        "5️⃣ Перезагрузите телефон — помогает в половине случаев\n"
        "\n"
        "Не помогло? Напишите в @ZunooVPN_bot — отвечаем лично, без ботов-автоответов. Приложите скриншот экрана подключения — так разберёмся быстрее.\n"
        "\n"
        "━━━━━━━━━━━━━━\n"
        "<b>📺 VPN на телевизоре — 3 минуты</b>\n"
        "\n"
        "<b>Android TV</b>: установите Hiddify из магазина приложений телевизора → «Добавить из буфера» → Подключить.\n"
        "<b>Другие ТВ</b> (Samsung Tizen, LG webOS): если нужного приложения нет — настройте VPN на роутере или раздайте интернет с компьютера, на котором VPN уже включён.\n"
        "\n"
        "🔑 Ключ один на все устройства тарифа — просто вставьте его ещё раз.\n"
        "\n"
        "━━━━━━━━━━━━━━\n"
        "<b>🔐 Почему соединение быстрое и защищённое</b>\n"
        "\n"
        "Протокол <b>VLESS Reality</b> с шифрованием <b>TLS 1.3</b> — современный стандарт:\n"
        "• 🔒 данные защищены так же, как при оплате в онлайн-банке\n"
        "• ⚡ шифрование почти не отнимает скорость\n"
        "• 🌍 стабильный канал без лишних переподключений\n"
        "\n"
        "Никаких компромиссов между скоростью и безопасностью.\n"
        "\n"
        "━━━━━━━━━━━━━━\n"
        "<b>⚡ Сколько скорости отнимает VPN?</b>\n"
        "\n"
        "Почти нисколько. VLESS Reality не тратит ресурс на лишние уровни: шифрование идёт «нативно», как в обычном HTTPS.\n"
        "• стриминг в 4K — без буферизации\n"
        "• загрузка файлов — полная скорость вашего канала\n"
        "• звонки и игры — стабильный пинг\n"
        "\n"
        "━━━━━━━━━━━━━━\n"
        "<b>☕ Публичный Wi-Fi: зачем шифровать</b>\n"
        "\n"
        "В открытой сети кафе или аэропорта трафик между вашим устройством и роутером могут перехватить: пароли, сообщения, данные карт идут «по воздуху».\n"
        "VPN шифрует этот канал — перехватчик видит только нечитаемый поток данных.\n"
        "🔐 Включите VPN один раз — и забудьте.\n"
        "\n"
        "━━━━━━━━━━━━━━\n"
        "\n"
        "📡 Статус серверов — каждый понедельник. Обновления и акции — в этом канале.\n"
        "👉 Подключение: @ZunooVPN_bot"
    )),
    "welcome": ("🪪 Карточка как в боте", (
        "🌐 <b>ZunoVPN</b>\n\n"
        "<blockquote expandable>⚠️ Статус: ✅ <b>Сервис работает</b></blockquote>\n"
        "<blockquote expandable>⚡ От 69 ₽ в месяц · на «Premium» — безлимит\n"
        "🔐 Современное шифрование — трафик защищён\n"
        "📱 До 3 устройств на одном ключе\n"
        "🌍 Стабильная скорость в любое время\n"
        "⭐ ZunoVPN</blockquote>\n\n"
        "👉 Подключение занимает минуту: @ZunooVPN_bot\n"
        "🔔 Подпишитесь — здесь новости, акции и статус серверов."
    )),
    "launch": ("🚀 Запуск сервиса", (
        "🚀 <b>ZunoVPN запущен!</b>\n\n"
        "Защищённое соединение для телефона, ноутбука и телевизора — за минуту и без регистрации.\n\n"
        "Что внутри:\n"
        "⚡ От 69 ₽ в месяц, на «Premium» — без ограничений по трафику\n"
        "🔐 Шифрование Reality — современные стандарты безопасности\n"
        "📱 До 3 устройств на одном ключе\n"
        "🌍 Стабильная скорость в любое время\n\n"
        "👉 Подключение занимает минуту: @ZunooVPN_bot\n"
        "🔔 Подпишитесь на канал — здесь будут новости, акции и статус серверов."
    )),
    "tariffs": ("💳 Тарифы", (
        "💳 <b>Тарифы ZunoVPN</b>\n\n"
        "⚡ <b>Базовая</b> — 20 ГБ за каждый месяц (30 дн. — 20 ГБ, 60 дн. — 40 ГБ, 90 дн. — 60 ГБ)\n"
        "30 дней — 69 ₽ · 60 дней — 119 ₽ · 90 дней — 149 ₽\n\n"
        "⭐ <b>Premium</b> — без ограничений по трафику, максимальная скорость\n"
        "30 дней — 119 ₽ · 60 дней — 209 ₽ · 90 дней — 299 ₽\n\n"
        "📱 Устройств: 1 на «Базовой» и 3 на «Premium» — ключ один на все.\n"
        "🔁 Продление прибавляется к текущему сроку, а не сжигает остаток.\n\n"
        "👉 Оформить: @ZunooVPN_bot"
    )),
    "connect": ("🔌 Как подключить", (   # опубликован: t.me/zunovpn_news/6
        "🔌 <b>Как подключиться за минуту</b>\n\n"
        "1️⃣ Откройте @ZunooVPN_bot и нажмите «🔁 Подключиться»\n"
        "2️⃣ Скопируйте ключ — он уже ждёт в карточке подписки\n"
        "3️⃣ Установите приложение (Google Play / App Store):\n"
        "   • <b>Android</b> — Hiddify или v2rayNG\n"
        "   • <b>iPhone</b> — Hiddify, Streisand или v2Box\n"
        "   • <b>Windows / macOS</b> — Hiddify, v2rayN (Windows) или V2Box (Mac)\n"
        "4️⃣ В приложении: «+» → «Добавить из буфера» → <b>Подключить</b>. Готово 🌍\n\n"
        "💡 Ключ один на все устройства, которые входят в ваш тариф, — просто вставьте его в приложение на каждом.\n\n"
        "Не запускается? Напишите в поддержку прямо в боте — помогаем быстро.\n\n#инструкция"
    )),
    "referral": ("🎁 Пригласи друга", _referral_post()),
    "fix": ("🛠 Не подключается? 5 шагов", (   # опубликован: t.me/zunovpn_news/7
        "🛠 <b>Не подключается? Проверьте по порядку</b>\n\n"
        "1️⃣ Ключ скопирован целиком — без пробелов в начале и в конце\n"
        "2️⃣ Приложение обновлено до последней версии\n"
        "3️⃣ Включён только один VPN — два одновременно конфликтуют\n"
        "4️⃣ Выключите и включите VPN заново\n"
        "5️⃣ Перезагрузите телефон — помогает в половине случаев\n\n"
        "Не помогло? Напишите в @ZunooVPN_bot — отвечаем лично, без ботов-автоответов. "
        "Приложите скриншот экрана подключения: так разберёмся быстрее.\n\n#инструкция"
    )),
    "reality": ("🔐 Почему соединение быстрое", (   # опубликован: t.me/zunovpn_news/9
        "🔐 <b>Почему соединение быстрое и защищённое</b>\n\n"
        "Мы используем протокол <b>VLESS Reality</b> с шифрованием <b>TLS 1.3</b> — это современный стандарт:\n\n"
        "• 🔒 данные защищены так же, как при оплате в онлайн-банке\n"
        "• ⚡ шифрование почти не отнимает скорость\n"
        "• 🌍 стабильный канал без лишних переподключений\n\n"
        "Никаких компромиссов между скоростью и безопасностью.\n\n👉 @ZunooVPN_bot\n\n#база_знаний"
    )),
    "wifi": ("☕ Публичный Wi-Fi", (   # опубликован: t.me/zunovpn_news/11
        "☕ <b>Пользуетесь Wi-Fi в кафе и аэропорту?</b>\n\n"
        "Открытая сеть означает, что трафик между вашим устройством и роутером могут перехватить. "
        "Пароли, сообщения, данные карт — всё это идёт «по воздуху».\n\n"
        "VPN шифрует этот канал: перехватчик видит только нечитаемый поток данных.\n\n"
        "🔐 Включите VPN один раз — и забудьте.\n👉 @ZunooVPN_bot\n\n#база_знаний"
    )),
    "speed": ("⚡ Сколько скорости отнимает VPN", (   # опубликован: t.me/zunovpn_news/10
        "⚡ <b>Сколько скорости отнимает VPN?</b>\n\nУ нас — почти нисколько.\n\n"
        "Протокол VLESS Reality не тратит ресурс на лишние уровни: шифрование идёт «нативно», как в обычном HTTPS. Поэтому:\n\n"
        "📊 <b>Что это значит для вас</b>\n"
        "• стриминг в 4K — без буферизации\n"
        "• загрузка файлов — полная скорость вашего канала\n"
        "• звонки и игры — стабильный пинг\n\n👉 Проверьте сами: @ZunooVPN_bot\n\n#база_знаний"
    )),
    "tv": ("📺 VPN на телевизоре", (   # опубликован: t.me/zunovpn_news/8
        "📺 <b>VPN на телевизоре — 3 минуты</b>\n\n"
        "<b>Android TV</b>: установите <b>Hiddify</b> из магазина приложений телевизора → «Добавить из буфера» → Подключить.\n\n"
        "<b>Другие ТВ</b> (Samsung Tizen, LG webOS): если нужного приложения нет — настройте VPN на роутере "
        "или раздайте интернет с компьютера, на котором VPN уже включён.\n\n"
        "🔑 Ключ один на все устройства тарифа — просто вставьте его ещё раз.\n\n👉 @ZunooVPN_bot\n\n#инструкция"
    )),
    "status": ("📡 Статус сервера (статичный)", (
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


async def trial_membership(bot: Bot, uid: int) -> bool | None:
    """Trial-only membership check: True/False, or None on missing config/API errors (fail closed safely)."""
    channel_id = str(config.REQUIRED_CHANNEL_ID or "").strip()
    if not channel_id:
        log.error("trial membership check unavailable: REQUIRED_CHANNEL_ID is not configured")
        return None
    try:
        member = await bot.get_chat_member(channel_id, int(uid))
    except Exception as exc:  # Telegram/network errors must never break other bot functions
        log.warning("trial getChatMember failed for user %s in %s: %s", uid, channel_id, exc)
        return None
    status = str(getattr(member, "status", "")).lower()
    if status in {"member", "administrator", "creator"}:
        return True
    if status == "restricted":
        return bool(getattr(member, "is_member", False))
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
# доступность с прошлого «Статуса» (в памяти процесса) и дата последнего сбоя (в БД — переживает перезапуск)
_avail: dict[str, int] = {"ok": 0, "total": 0, "outages": 0}
_KV_LAST_OUTAGE = "last_outage_at"
_KV_TRACKING_SINCE = "status_tracking_since"


async def watch_loop(bot: Bot, interval: int = 60) -> None:
    """Раз в минуту смотрит, доступен ли VPN-сервер (данные берёт из семплера панели).
    Пишет в канал только при смене состояния — спама не будет. Попутно копит статистику доступности
    для еженедельного поста «Статус сервера»."""
    prev = None
    while True:
        await asyncio.sleep(interval)
        try:
            ok = dashboard.last_server_ok()
            if ok is None:
                continue
            _avail["total"] += 1
            _avail["ok"] += 1 if ok else 0
            if prev is not None and ok != prev:
                import texts
                if ok:
                    await post(bot, texts.t("ru", "ch_recovery"))
                else:
                    _avail["outages"] += 1
                    try:
                        db.kv_set(_KV_LAST_OUTAGE, db.iso(db.utcnow()))
                    except Exception as e:  # noqa: BLE001
                        log.warning("kv last_outage: %s", e)
                    await post(bot, texts.t("ru", "ch_outage"))
            prev = ok
        except Exception as e:
            log.warning("watch_loop: %s", e)


# ── еженедельный автопост «Статус сервера» ──────────────────────────────────
def _human_bytes(n) -> str:
    n = float(n or 0)
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if abs(n) < 1024:
            return f"{int(n)} {unit}" if unit == "Б" else f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024
    return f"{n:.1f} ПБ"


def status_text(st: dict) -> str:
    """Текст поста по собранным метрикам (чистая функция — удобно для тестов). '' — сервер недоступен.
    Формулировки нейтральные: цифры и факты, без ссылок и обещаний."""
    if not st.get("ok"):
        return ""
    import texts
    lines = [f"📡 <b>Статус {config.BRAND}</b>", ""]
    avail = st.get("avail")
    if avail and avail[1] >= 30:            # меньше 30 замеров (~полчаса) — цифра не показательна
        pct = avail[0] * 100 / avail[1]
        flag = "🟢" if pct >= 99 else ("🟡" if pct >= 95 else "🔴")
        note = "сбоев не зафиксировано" if not st.get("outages") else f"сбоев: {st['outages']}"
        lines.append(f"{flag} Доступность за неделю: <b>{pct:.1f} %</b> ({note})".replace(".", ","))
    else:
        lines.append("🟢 Доступность: <b>сервер на связи</b>")
    d = st.get("days_without_outage")
    if d is not None:
        lines.append(f"⏱ Без сбоев: <b>{d} {texts.days_word('ru', d)}</b>")
    if st.get("cpu") is not None:
        lines.append(f"⚡ Загрузка процессора: <b>{float(st['cpu']):.1f} %</b>".replace(".", ","))
    if st.get("mem_total"):
        lines.append(f"💾 Память: <b>{_human_bytes(st['mem_used'])}</b> из {_human_bytes(st['mem_total'])}")
    if st.get("online") is not None:
        lines.append(f"👥 Сейчас онлайн: <b>{int(st['online'])}</b>")
    if config.VPN_LOCATION:
        lines.append(f"📍 Сервер: {config.VPN_LOCATION} · VLESS Reality")
    lines += ["", "Всё работает штатно. Если у вас что-то не подключается — напишите нам в боте, отвечаем лично."]
    return "\n".join(lines)


async def collect_status() -> str:
    """Снимок метрик Remnawave + счётчики доступности → текст поста ('' — сервер недоступен)."""
    try:
        v = await dashboard._vpn(full=False)
    except Exception as e:  # noqa: BLE001
        log.warning("collect_status: %s", e)
        return ""
    if not v.get("ok"):
        return ""
    now = db.utcnow()
    tracking = db.kv_get(_KV_TRACKING_SINCE)
    if not tracking:
        db.kv_set(_KV_TRACKING_SINCE, db.iso(now))
        tracking = db.iso(now)
    since = db.parse(db.kv_get(_KV_LAST_OUTAGE) or tracking)
    st = dict(ok=True,
              avail=(_avail["ok"], _avail["total"]) if _avail["total"] else None,
              outages=_avail["outages"],
              days_without_outage=max(0, (now - since).days),
              cpu=v.get("cpu"), mem_used=v.get("mem_used"), mem_total=v.get("mem_total"),
              online=v.get("online"))
    return status_text(st)


def reset_avail() -> None:
    _avail.update(ok=0, total=0, outages=0)


async def status_loop(bot: Bot, weekday: int | None = None, hour: int | None = None) -> None:
    """Публикует «Статус сервера» раз в неделю: по умолчанию понедельник 12:00 по DISPLAY_TZ (STATUS_WEEKDAY/STATUS_HOUR)."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    weekday = config.STATUS_WEEKDAY if weekday is None else weekday
    hour = config.STATUS_HOUR if hour is None else hour
    try:
        tz = ZoneInfo(config.DISPLAY_TZ)
    except Exception:  # noqa: BLE001 — нет базы часовых поясов — считаем по МСК
        from datetime import timezone as _tz
        tz = _tz(timedelta(hours=3))
    while True:
        try:
            now = datetime.now(tz)
            target = (now + timedelta(days=1)).replace(hour=hour, minute=0, second=0, microsecond=0)
            while target.weekday() != weekday:
                target += timedelta(days=1)
            log.info("status_loop: следующий пост статуса %s", target.strftime("%d.%m.%Y %H:%M %Z"))
            wait = (target - datetime.now(tz)).total_seconds()
            while wait > 0:
                await asyncio.sleep(min(wait, 3600))
                wait -= 3600
            text = await collect_status()
            if text:
                if await post(bot, text):
                    reset_avail()
            else:
                log.warning("status_loop: сервер недоступен — статус не публикуем")
        except Exception as e:  # noqa: BLE001
            log.warning("status_loop: %s", e)
            await asyncio.sleep(60)
