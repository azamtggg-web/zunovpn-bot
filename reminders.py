# -*- coding: utf-8 -*-
"""Фоновые напоминания: за N дней до конца подписки и в момент окончания. Проверка раз в час."""
import asyncio
import logging

from aiogram import Bot

import db
import keyboards as kb
import screens
import texts
from config import REMIND_DAYS_BEFORE
from texts import days_word

log = logging.getLogger("reminders")


async def reminder_loop(bot: Bot) -> None:
    while True:
        try:
            for s in db.subs_expiring_within(REMIND_DAYS_BEFORE):
                lang = db.get_lang(s["user_id"])
                left = screens.days_left(s["expires_at"])
                try:
                    await bot.send_message(
                        s["user_id"],
                        texts.t(lang, "expires_soon", expires=screens.fmt_date(s["expires_at"]),
                                days=left, dd=days_word(lang, left)),
                        reply_markup=kb.renew(lang), disable_web_page_preview=True)
                except Exception as e:  # noqa: BLE001
                    log.warning("remind %s: %s", s["user_id"], e)
                db.mark_reminded(s["id"])
            for s in db.deactivate_expired():
                lang = db.get_lang(s["user_id"])
                try:
                    await bot.send_message(s["user_id"], texts.t(lang, "expired"),
                                           reply_markup=kb.main_inline(lang, s["user_id"]), disable_web_page_preview=True)
                except Exception as e:  # noqa: BLE001
                    log.warning("expired %s: %s", s["user_id"], e)
        except Exception:  # noqa: BLE001
            log.exception("reminder loop error")
        await asyncio.sleep(3600)
