# -*- coding: utf-8 -*-
"""Защита бота от флуда и спама (outer-middleware для сообщений и нажатий кнопок):
• работаем только в личных чатах — всё, что приходит из групп/каналов, молча игнорируется (бот из них выходит);
• антиспам: не больше per_sec событий в секунду и per_min в минуту от одного пользователя — лишнее молча отбрасывается;
• слишком длинные тексты (> max_text) не обрабатываются (защита от «текстовых бомб» и нагрузки на поддержку).
"""
import time
from collections import defaultdict, deque
from contextlib import suppress

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery

from config import ADMIN_IDS


class Guard(BaseMiddleware):
    def __init__(self, per_sec: int = 4, per_min: int = 30, max_text: int = 1500):
        self.per_sec, self.per_min, self.max_text = per_sec, per_min, max_text
        self._hits: dict[int, deque] = defaultdict(deque)
        self._last_sweep = time.monotonic()

    def _sweep(self, now: float) -> None:
        if now - self._last_sweep < 600:
            return
        self._last_sweep = now
        for uid in [u for u, q in self._hits.items() if not q or now - q[-1] > 120]:
            self._hits.pop(uid, None)

    async def __call__(self, handler, event, data):
        chat = getattr(event, "chat", None) or getattr(getattr(event, "message", None), "chat", None)
        if chat is not None and getattr(chat, "type", "private") != "private":
            return  # группы/каналы: игнорируем (обработчик my_chat_member из них выходит)
        user = getattr(event, "from_user", None)
        if user is None or user.is_bot:
            return
        if user.id in ADMIN_IDS:  # админы — без лимитов (длинные рассылки и т. п.)
            return await handler(event, data)
        text = getattr(event, "text", None)
        if text is not None and len(text) > self.max_text:
            return

        now = time.monotonic()
        self._sweep(now)
        q = self._hits[user.id]
        while q and now - q[0] > 60:
            q.popleft()
        too_fast = len(q) >= self.per_sec and (now - q[-self.per_sec]) < 1.0
        if len(q) >= self.per_min or too_fast:
            if isinstance(event, CallbackQuery):
                with suppress(Exception):
                    await event.answer()
            return
        q.append(now)
        return await handler(event, data)
