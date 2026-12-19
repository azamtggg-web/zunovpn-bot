# -*- coding: utf-8 -*-
"""ZunoVPN — Telegram-бот магазина VPN. Запуск: python bot.py (Render: порт из PORT).
База периодически синхронизируется с приватным Dataset-репозиторием Hugging Face;
встроенный веб-сервер отвечает /health и принимает вебхуки RollyPay (HMAC)."""
import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramUnauthorizedError
from aiogram.types import BotCommandScopeChat, ErrorEvent, Update
from aiohttp.client_exceptions import ClientConnectorError, ClientOSError, ServerDisconnectedError
from commands import ADMIN_CMDS, USER_CMDS
from guard import Guard

import hf_store
hf_store.pull()  # восстановить базу из облака ДО открытия соединения с БД

import config  # noqa: E402
import db  # noqa: E402
import keyboards as kb  # noqa: F401,E402
from handlers import admin, user  # noqa: E402
from reminders import reminder_loop  # noqa: E402
from webhook import start as start_webhook, stop as stop_webhook  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bot")


async def heartbeat() -> None:
    """Раз в минуту пишет строку в лог — видно, жив ли процесс."""
    while True:
        await asyncio.sleep(60)
        log.info("heartbeat: ok")


async def on_startup(bot: Bot) -> None:
    db.init()
    config.ADMIN_IDS.update(db.all_admins())  # админы, добавленные через /addadmin или при первом запуске
    if not config.ADMIN_IDS and config.BOOTSTRAP_ADMIN:
        log.warning("ADMIN_IDS пуст: первый, кто нажмёт /start, станет админом")
    await bot.set_my_commands(USER_CMDS)
    for aid in config.ADMIN_IDS:
        try:
            await bot.set_my_commands(ADMIN_CMDS, scope=BotCommandScopeChat(chat_id=aid))
        except TelegramAPIError as e:
            log.warning("admin %s: %s", aid, e)

    await start_webhook(bot)  # всегда: /health для облака + вебхуки RollyPay
    log.info("RollyPay: %s", "авто-оплата включена" if config.ROLLY_ENABLED
             else "не настроен (ROLLY_API_KEY / ROLLY_SIGNING_SECRET) — ручной режим оплаты")
    import remnawave
    log.info("Remnawave: %s", f"автовыдача ключей включена ({config.REMNAWAVE_URL})" if remnawave.enabled()
             else "не настроен — проверьте REMNAWAVE_API_TOKEN, REMNAWAVE_BASIC_SQUAD_UUID и REMNAWAVE_LTE_SQUAD_UUID")
    asyncio.create_task(reminder_loop(bot))
    asyncio.create_task(heartbeat())
    if hf_store.enabled():
        asyncio.create_task(hf_store.push_loop())
        log.info("Hugging Face режим: база синхронизируется с %s", hf_store.DATA_REPO)
    import dashboard
    if dashboard.enabled():
        asyncio.create_task(dashboard.sampler_loop())   # метрики VPN-сервера для живой панели
    import channel
    if channel.enabled():
        asyncio.create_task(channel.watch_loop(bot))   # пост в канал при сбое/восстановлении сервера
        asyncio.create_task(channel.status_loop(bot))   # еженедельный «Статус сервера» (пн 12:00 МСК)
        log.info("Канал: автопостинг включён (%s)", config.CHANNEL_ID)
    asyncio.create_task(hf_store.keepalive_loop())
    me = await bot.me()
    log.info("Бот @%s запущен. Админы: %s", me.username, sorted(config.ADMIN_IDS))


async def on_shutdown(bot: Bot) -> None:
    if hf_store.enabled():
        await asyncio.to_thread(hf_store.push)
    await stop_webhook()
    try:
        await bot.session.close()
    except Exception:  # noqa: BLE001
        pass


async def on_error(event: ErrorEvent, bot: Bot) -> bool:
    log.exception("Ошибка при обработке обновления", exc_info=event.exception)
    upd: Update | None = event.update
    chat_id = None
    if upd and upd.message and upd.message.chat:
        chat_id = upd.message.chat.id
    elif upd and upd.callback_query and upd.callback_query.message:
        chat_id = upd.callback_query.message.chat.id
    if chat_id and chat_id in config.ADMIN_IDS:
        try:
            await bot.send_message(chat_id, f"⚠️ <code>{type(event.exception).__name__}</code>: "
                                            f"{str(event.exception)[:300]}")
        except TelegramAPIError:
            pass
    return True


async def main() -> None:
    if not config.BOT_TOKEN:
        print("❌ Не задан BOT_TOKEN. Заполните .env (или секреты Space).")
        sys.exit(1)
    if not config.ADMIN_IDS and not config.BOOTSTRAP_ADMIN:
        print("❌ Не задан ADMIN_IDS — укажите свой Telegram ID и ID друга через запятую "
              "или BOOTSTRAP_ADMIN=1 (первый, кто нажмёт /start, станет админом).")
        sys.exit(1)

    # короткий таймаут сессии: после «заморозки» среды бот переподключается за ~30 с, а не молчит
    session = AiohttpSession(timeout=20.0)
    bot = Bot(config.BOT_TOKEN, session=session, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.message.outer_middleware(Guard())          # только личка + антиспам
    dp.callback_query.outer_middleware(Guard())
    dp.include_routers(admin.router, user.router)
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)
    dp.errors.register(on_error)

    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    except TelegramUnauthorizedError:
        print("❌ Telegram не принял токен (401). Проверьте BOT_TOKEN — его выдаёт @BotFather.")
    except (ClientConnectorError, ClientOSError, ServerDisconnectedError, TimeoutError) as e:
        print(f"❌ Нет связи с api.telegram.org: {e}")
    finally:
        try:
            await bot.session.close()
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        print("Остановлено.")
