# -*- coding: utf-8 -*-
"""Меню команд бота (кнопка «/» слева от поля ввода)."""
from aiogram.types import BotCommand

USER_CMDS = [
    BotCommand(command="start", description="Главное меню"),
    BotCommand(command="my", description="Моя подписка и ключ"),
    BotCommand(command="help", description="Как подключиться"),
    BotCommand(command="devices", description="Устройства"),
    BotCommand(command="invite", description="Пригласить друга"),
    BotCommand(command="support", description="Поддержка"),
    BotCommand(command="about", description="О сервисе"),
    BotCommand(command="partners", description="Сотрудничество"),
    BotCommand(command="offer", description="Публичная оферта (условия)"),
    BotCommand(command="privacy", description="Политика конфиденциальности"),
    BotCommand(command="lang", description="Language / Язык"),
]
ADMIN_CMDS = USER_CMDS + [
    BotCommand(command="admin", description="Панель администратора"),
    BotCommand(command="orders", description="Заказы в работе"),
    BotCommand(command="stats", description="Статистика"),
    BotCommand(command="users", description="Последние пользователи"),
    BotCommand(command="refcontest", description="Реферальный конкурс"),
    BotCommand(command="grant", description="Выдать доступ вручную"),
    BotCommand(command="addadmin", description="Добавить админа"),
    BotCommand(command="broadcast", description="Рассылка"),
    BotCommand(command="postready", description="Готовые посты в канал"),
    BotCommand(command="statuspost", description="Статус сервера в канал"),
    BotCommand(command="promos", description="Промокоды"),
    BotCommand(command="delorder", description="Удалить заказ без ключа"),
    BotCommand(command="cancel", description="Отменить действие"),
]
