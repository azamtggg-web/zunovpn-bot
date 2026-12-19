# -*- coding: utf-8 -*-
"""Бизнес-логика: подтверждение оплаты, выдача ключа / докупка устройств, уведомления админов, бонусы."""
import asyncio
import logging
from contextlib import asynccontextmanager
import config
from html import escape

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

import db
import keyboards as kb
import remnawave
import screens
import texts
from config import ADMIN_IDS, DEVICES_MAX, DEVICE_ADDON_ID, GB, PLAN_BY_ID, PLANS, PROMO_ENABLED, REFERRAL_BONUS_DAYS, REFERRAL_INVITEE_BONUS_DAYS, plan_allows_device_addons, plan_data_limit_gb, plan_device_limit, plan_devices

log = logging.getLogger("service")

# Дубли RollyPay иногда приходят одновременно. Блокируем повторную обработку одного заказа
# в пределах процесса, не меняя схему SQLite/HF и сохраняя текущий статусный guard.
_paid_order_locks: dict[int, asyncio.Lock] = {}
_paid_order_lock_users: dict[int, int] = {}
_paid_order_lock_guard = asyncio.Lock()
_paid_user_locks: dict[int, asyncio.Lock] = {}
_paid_user_lock_users: dict[int, int] = {}
_paid_user_lock_guard = asyncio.Lock()


@asynccontextmanager
async def _serialize_paid_order(order_id: int):
    async with _paid_order_lock_guard:
        lock = _paid_order_locks.get(order_id)
        if lock is None:
            lock = asyncio.Lock()
            _paid_order_locks[order_id] = lock
            _paid_order_lock_users[order_id] = 0
        _paid_order_lock_users[order_id] += 1
    try:
        async with lock:
            yield
    finally:
        async with _paid_order_lock_guard:
            users = _paid_order_lock_users.get(order_id, 1) - 1
            if users <= 0:
                _paid_order_lock_users.pop(order_id, None)
                _paid_order_locks.pop(order_id, None)
            else:
                _paid_order_lock_users[order_id] = users


@asynccontextmanager
async def _serialize_paid_user(uid: int):
    async with _paid_user_lock_guard:
        lock = _paid_user_locks.get(uid)
        if lock is None:
            lock = asyncio.Lock()
            _paid_user_locks[uid] = lock
            _paid_user_lock_users[uid] = 0
        _paid_user_lock_users[uid] += 1
    try:
        async with lock:
            yield
    finally:
        async with _paid_user_lock_guard:
            users = _paid_user_lock_users.get(uid, 1) - 1
            if users <= 0:
                _paid_user_lock_users.pop(uid, None)
                _paid_user_locks.pop(uid, None)
            else:
                _paid_user_lock_users[uid] = users


async def safe_send(bot: Bot, chat_id: int, text: str, **kwargs) -> bool:
    try:
        await bot.send_message(chat_id, text, disable_web_page_preview=True, **kwargs)
        return True
    except TelegramAPIError as e:
        log.warning("send to %s failed: %s", chat_id, e)
        return False


async def notify_admins(bot: Bot, text: str, reply_markup=None) -> None:
    for aid in ADMIN_IDS:
        try:
            await bot.send_message(aid, text, reply_markup=reply_markup, disable_web_page_preview=True)
        except TelegramAPIError as e:
            log.warning("admin %s unreachable: %s", aid, e)


def order_brief(order, via: str | None = None) -> str:
    """Краткая карточка заказа для админа (RU)."""
    u = db.get_user(order["user_id"])
    ref = ""
    if u and u["ref_by"]:
        referrer = db.get_user(u["ref_by"])
        ref = f"\n👥 Привёл: {screens.user_tag(referrer)} (id <code>{u['ref_by']}</code>)"
    promo = ""
    try:
        if order["promo_code"]:
            promo = f"\n🏷 Промокод <code>{order['promo_code']}</code>: +{int(order['promo_days'] or 0)} дн. к подписке"
    except (IndexError, KeyError):
        pass
    return (f"🛒 <b>Заказ #{order['id']}</b> — {kb.money(order['amount'])}\n"
            f"👤 {screens.user_tag(u)} (id <code>{order['user_id']}</code>)\n"
            f"📦 {screens.plan_title(order['plan_id'], 'ru')}"
            f"{' · ' + via if via else ''}{ref}{promo}")


async def on_manual_paid(bot: Bot, order_id: int) -> None:
    """Клиент нажал «Я оплатил» (ручной режим) — показываем админам на подтверждение."""
    db.set_order_status(order_id, "awaiting")
    order = db.get_order(order_id)
    if order:
        await notify_admins(bot, "⏳ <b>Ждёт подтверждения оплаты</b>\n" + order_brief(order, "ручная оплата"),
                            kb.admin_order(order))


async def on_payment_paid(bot: Bot, order_id: int, payment_id: str | None = None) -> bool:
    """Подтвердить оплату идемпотентно и повторить автовыдачу, если прошлый вызов завершился ошибкой."""
    async with _serialize_paid_order(order_id):
        order = db.get_order(order_id)
        if not order or order["status"] in ("issued", "refunded", "chargeback", "rejected"):
            return False
        uid = int(order["user_id"])
        # Две разные покупки одного клиента тоже сериализуются: одна точная дата подписки не затрёт другую.
        async with _serialize_paid_user(uid):
            order = db.get_order(order_id)
            if not order or order["status"] in ("issued", "refunded", "chargeback", "rejected"):
                return False
            retry = order["status"] == "paid"
            if retry and not remnawave.enabled():
                # В ручном режиме повторный webhook не должен снова слать то же уведомление.
                return False
            if payment_id:
                db.set_payment_id(order_id, payment_id)
            if not retry:
                db.set_order_status(order_id, "paid")
            order = db.get_order(order_id)
            uid, lang = int(order["user_id"]), db.get_lang(order["user_id"])

            # Докупка устройства — локальный маркер заказа защищает от повторного начисления.
            if order["plan_id"] == DEVICE_ADDON_ID:
                return await grant_device(bot, uid, order_id, admin_id=0)

            if remnawave.enabled():
                # При сбое заказ остаётся paid; повторный вебхук сверит панель с SQLite без повторного продления.
                try:
                    await issue_key(bot, uid=uid, plan_id=order["plan_id"], order_id=order_id,
                                    key_text=None, key_file_id=None, admin_id=0)
                    await notify_admins(bot, "💰 <b>Оплата получена (RollyPay) — ключ выдан автоматически</b>\n"
                                            + order_brief(db.get_order(order_id), "авто-оплата"))
                except Exception as e:  # noqa: BLE001
                    log.exception("auto issue failed")
                    await safe_send(bot, uid, texts.t(lang, "paid_wait_key", oid=order_id))
                    await notify_admins(bot, f"💰 <b>Оплата получена, но автовыдача не удалась</b> ({e}) — проверьте выдачу\n"
                                              + order_brief(db.get_order(order_id), "авто-оплата"),
                                        kb.admin_order(db.get_order(order_id)))
                return True

            # Панель не настроена — ключ выдаст админ, предупреждаем клиента.
            await safe_send(bot, uid, texts.t(lang, "paid_wait_key", oid=order_id))
            await notify_admins(bot, "💰 <b>Оплата получена (RollyPay)</b>\n" + order_brief(order, "авто-оплата"),
                                kb.admin_order(order))
            return True


def order_is_test(order_id: int) -> bool:
    o = db.get_order(order_id)
    return bool(o and o["via"] == "rollypay_test")


async def on_payment_failed(order_id: int, status: str) -> None:
    """RollyPay: canceled/expired — закрываем заказ; сериализация не даст позднему событию затереть paid."""
    async with _serialize_paid_order(order_id):
        order = db.get_order(order_id)
        if not order or order["status"] not in ("new", "awaiting"):
            return
        db.set_order_status(order_id, "expired" if status == "expired" else "canceled")
        log.info("order %s → %s (rollypay)", order_id, status)


async def revoke_user(uid: int) -> bool:
    """Отключить доступ пользователю: удалить из панели Remnawave и погасить его подписки.
    True — если ключ в панели был и удалён."""
    revoked = False
    if remnawave.enabled():
        username = remnawave.username_for(uid)
        try:
            user = await remnawave.client().get_user(username)
            if user and user.get("id") is not None:
                await remnawave.client().remove_user(int(user["id"]))
                revoked = True
        except Exception as e:  # noqa: BLE001
            log.warning("revoke %s: %s", username, e)
    db.deactivate_user_subs(uid)
    return revoked


async def on_payment_reversed(bot: Bot, order_id: int, payment_id: str | None, status: str) -> None:
    """RollyPay: refunded/chargeback — сериализуем с выдачей, меняем статус и гасим доступ."""
    async with _serialize_paid_order(order_id):
        order = db.get_order(order_id)
        if not order or order["status"] in ("refunded", "chargeback"):
            return
        uid = int(order["user_id"])
        async with _serialize_paid_user(uid):
            order = db.get_order(order_id)
            if not order or order["status"] in ("refunded", "chargeback"):
                return
            db.set_order_status(order_id, status)
            what = "чарджбек" if status == "chargeback" else "возврат"
            sub = db.get_latest_sub(uid)
            if sub and sub["order_id"] == order_id:
                revoked = await revoke_user(uid)
                await safe_send(bot, uid, texts.t(db.get_lang(uid), "sub_revoked", oid=order_id, what=what))
                tail = ("доступ отключён автоматически" if revoked
                        else f"в панели ключа не было; при необходимости /revoke {uid}")
            else:
                tail = f"подписка привязана к другому заказу — проверьте вручную (/revoke {uid})"
            await notify_admins(bot, f"🚫 <b>Возврат средств по заказу #{order_id}</b> ({what}, RollyPay)\n"
                                    + order_brief(order, status) + "\n" + tail)


async def _reject_device_addon(bot: Bot, uid: int, order_id: int | None, admin_id: int,
                               *, user_key: str, reason: str, **fmt) -> bool:
    """Отказать невалидной докупке; оплаченный заказ закрыть и поставить админам на проверку/возврат."""
    lang = db.get_lang(uid)
    if order_id:
        db.set_order_status(order_id, "rejected", admin_id)
        order = db.get_order(order_id)
        if order:
            await notify_admins(
                bot,
                f"⚠️ <b>Оплаченный add-on устройства не выдан</b> ({reason}). "
                "Нужна ручная проверка/возврат.\n" + order_brief(order, "add-on отклонён"),
            )
        await safe_send(bot, uid, texts.t(lang, "device_addon_payment_review"))
    else:
        await safe_send(bot, uid, texts.t(lang, user_key, **fmt))
    return False


async def _sync_device_panel(bot: Bot, uid: int, lang: str, sub, expected_devices: int) -> bool:
    """Сверить device limit и тарифный squad в панели; вернуть True при сбое."""
    current_sub = db.get_active_sub(uid) or sub
    previous_key = current_sub["key_text"]
    try:
        current_sub = await _panel_provision(uid, current_sub)
        if current_sub and current_sub["key_text"] and current_sub["key_text"] != previous_key:
            await deliver_key(bot, uid, lang, current_sub)
        return False
    except Exception as e:  # noqa: BLE001
        log.exception("device grant sync/delivery failed for %s", uid)
        await notify_admins(bot, f"⚠️ Не удалось синхронизировать Remnawave hwidDeviceLimit={expected_devices} "
                                f"или отправить обновлённую ссылку для клиента <code>{uid}</code>: {e}")
        return True


async def grant_device(bot: Bot, uid: int, order_id: int | None, admin_id: int) -> bool:
    """Добавить слот только Premium (3→5), атомарно в SQLite и затем синхронизировать панель."""
    lang = db.get_lang(uid)
    current_sub = db.get_active_sub(uid)
    if not current_sub:
        return await _reject_device_addon(
            bot, uid, order_id, admin_id, user_key="no_sub_for_devices",
            reason="нет активной подписки",
        )

    previous_devices = int(current_sub["devices"])
    normalized_devices = plan_device_limit(current_sub["plan_id"], previous_devices)
    normalized_now = normalized_devices != previous_devices
    if normalized_now:
        db.set_active_sub_devices(uid, normalized_devices)
        current_sub = db.get_active_sub(uid) or current_sub

    if not plan_allows_device_addons(current_sub["plan_id"]):
        if normalized_now and remnawave.enabled():
            await _sync_device_panel(bot, uid, lang, current_sub, normalized_devices)
        return await _reject_device_addon(
            bot, uid, order_id, admin_id, user_key="device_addon_premium_only",
            reason=f"add-on доступен только Premium (текущий plan_id={current_sub['plan_id']})",
        )

    addon_already_applied = bool(order_id and db.kv_get(f"device_addon_order:{int(order_id)}"))
    if int(current_sub["devices"]) >= DEVICES_MAX and not addon_already_applied:
        if normalized_now and remnawave.enabled():
            await _sync_device_panel(bot, uid, lang, current_sub, normalized_devices)
        return await _reject_device_addon(
            bot, uid, order_id, admin_id, user_key="devices_max",
            reason=f"достигнут максимум {DEVICES_MAX}", max=DEVICES_MAX,
        )

    devices = (db.add_devices_once(uid, order_id, 1, DEVICES_MAX) if order_id
               else db.add_devices(uid, 1, DEVICES_MAX))
    if devices is None:
        return await _reject_device_addon(
            bot, uid, order_id, admin_id, user_key="no_sub_for_devices",
            reason="подписка завершилась до начисления add-on",
        )

    panel_sync_failed = False
    if remnawave.enabled():
        panel_sync_failed = await _sync_device_panel(bot, uid, lang, current_sub, devices)

    from texts import devices_word
    if panel_sync_failed:
        text = texts.t(lang, "device_sync_failed")
    else:
        if order_id:
            db.set_order_status(order_id, "issued", admin_id)
        text = texts.t(lang, "device_added", devices=devices, dw=devices_word(lang, devices))
    await safe_send(bot, uid, text, reply_markup=kb.main_inline(lang, uid))
    return not panel_sync_failed


async def refresh_key(uid: int) -> None:
    """Обновить subscriptionUrl; при первом обращении перенести активного клиента со старой панели."""
    if not remnawave.enabled():
        return
    sub = db.get_active_sub(uid)
    if not sub or sub["key_file_id"]:
        return
    username = remnawave.username_for(uid)
    try:
        muser = await remnawave.client().get_user(username)
        if muser is None:
            # Лениво переносим активную подписку: старый key_text в HF остаётся до тех пор,
            # пока клиент не откроет «Мой ключ» или не продлит тариф.
            await _panel_provision(uid, sub)
            return
    except Exception as e:  # noqa: BLE001
        log.warning("refresh_key %s: %s", uid, e)
        return
    url = muser.get("subscriptionUrl") or ""
    if url and url != sub["key_text"]:
        db.set_sub_key(uid, url)
        log.info("refresh_key %s: ссылка подписки обновлена", uid)
    # Подхватываем новые локационные ссылки Hysteria2 у уже существующих Premium-подписок.
    await _sync_hy2(uid, sub, muser, plan_data_limit_gb(sub["plan_id"]))


async def deliver_key(bot: Bot, uid: int, lang: str, sub) -> None:
    await refresh_key(uid)
    sub = db.get_active_sub(uid) or sub
    p = PLAN_BY_ID.get(sub["plan_id"])
    fmt = dict(plan=p.title if p else sub["plan_id"], expires=screens.fmt_date(sub["expires_at"]),
               devices=sub["devices"])
    if sub["key_file_id"]:
        await bot.send_document(uid, sub["key_file_id"], caption=texts.t(lang, "key_delivered_file", **fmt))
    else:
        # одно сообщение: карточка тарифа + ключ + подсказка, под ним — главное меню
        text = texts.t(lang, "key_delivered", **fmt)
        if sub["key_text"]:
            text += f"\n<code>{escape(sub['key_text'])}</code>\n\n" + texts.t(lang, "key_connect_hint")
        hy2 = db.row_get(sub, "hy2_text")
        if hy2:   # Premium: Hysteria2 в Нидерландах (в подписку Remnawave не входит)
            text += "\n\n" + texts.t(lang, "key_hy2", link=escape(hy2))
        hy2_de = db.row_get(sub, "hy2_text_de")
        if hy2_de:
            text += "\n\n" + texts.t(lang, "key_hy2_de", link=escape(hy2_de))
        await bot.send_message(uid, text, disable_web_page_preview=True, reply_markup=kb.main_inline(lang, uid))


def _order_promo(uid: int, order_id: int | None) -> tuple[str | None, int]:
    """(код, бонусные дни) из заказа — если промокоды включены и этот пользователь код ещё не активировал."""
    if not order_id or not PROMO_ENABLED:
        return None, 0
    o = db.get_order(order_id)
    if not o:
        return None, 0
    try:
        code, days = o["promo_code"], int(o["promo_days"] or 0)
    except (IndexError, KeyError):
        return None, 0
    if not code or days <= 0 or db.promo_redeemed(code, uid):
        return None, 0
    return code, days


async def issue_key(bot: Bot, *, uid: int, plan_id: str, order_id: int | None,
                    key_text: str | None, key_file_id: str | None, admin_id: int) -> None:
    """Записывает/продлевает подписку, отправляет ключ клиенту, закрывает заказ, начисляет реферальный бонус."""
    plan = PLAN_BY_ID.get(plan_id)
    if plan is None:      # заказ на старый (удалённый) тариф — выдаём базовый на 30 дней
        plan = PLANS[0]
        log.warning("issue_key: неизвестный план %r, выдан %s", plan_id, plan.id)
    lang = db.get_lang(uid)
    cur = db.get_active_sub(uid)
    order = db.get_order(order_id) if order_id else None
    order_was_issued = bool(order and order["status"] == "issued")

    # Промокод и число устройств фиксируются одновременно с применением заказа; kv-маркер
    # не даёт повторному вебхуку продлить даже после следующей покупки, изменившей subs.order_id.
    promo_code, promo_days = _order_promo(uid, order_id)
    new_dev = plan_device_limit(plan.id)
    # Сохранить купленные add-on слоты можно только при продлении/смене Premium.
    # Переход на Basic всегда жёстко обнуляет лишние устройства до 1.
    if cur and plan_allows_device_addons(plan.id) and plan_allows_device_addons(cur["plan_id"]):
        addons = max(0, int(cur["devices"]) - plan_devices(cur["plan_id"]))
        new_dev = plan_device_limit(plan.id, plan_devices(plan.id) + addons)
    if order_id:
        sub, already_applied = db.create_or_extend_sub_once(
            uid, plan.id, plan.days + promo_days, new_dev, order_id, key_text, key_file_id
        )
    else:
        already_applied = False
        sub = db.create_or_extend_sub(uid, plan.id, plan.days + promo_days, new_dev,
                                      None, key_text, key_file_id)
    if sub is None:
        raise RuntimeError(f"Не удалось найти подписку после применения заказа #{order_id}")
    if promo_code:
        db.promo_use(promo_code, uid, order_id)
    if remnawave.enabled() and not key_file_id and not key_text:
        extend_days = 0 if already_applied else plan.days + promo_days
        sub = await _panel_provision(uid, sub, extend_days=extend_days)
    await deliver_key(bot, uid, lang, sub)
    if order_id:
        db.set_order_status(order_id, "issued", admin_id)
    if promo_code:
        await safe_send(bot, uid, texts.t(lang, "promo_applied", code=promo_code, days=promo_days,
                                         dd=texts.days_word(lang, promo_days)))
    # Меню уже прикреплено к карточке ключа (deliver_key) — отдельного сообщения не нужно.
    # Статус issued ставим до бонуса, чтобы повторный webhook не начислил реферальные дни второй раз.
    if not order_was_issued:
        try:
            await _referral_bonus(bot, uid, order_id, plan.id)
        except Exception:  # noqa: BLE001
            log.exception("referral bonus failed after issuing order %s", order_id)
            await notify_admins(bot, f"⚠️ Ключ по заказу #{order_id} выдан, но начисление реферального бонуса "
                                    "завершилось ошибкой. Проверьте вручную.")


def hysteria2_link(username: str, muser: dict, *, host: str | None = None,
                   port: str | None = None, sni: str | None = None) -> str | None:
    """hysteria2://<user>:<uuid>@host:port/?sni=… — пароль = UUID пользователя панели.
    Если параметры локации не переданы, используется основной (NL) узел."""
    host = config.HYSTERIA2_HOST if host is None else host
    port = config.HYSTERIA2_PORT if port is None else port
    sni = config.HYSTERIA2_SNI if sni is None else sni
    if not host or not muser:
        return None
    # Remnawave v3 отдаёт UUID VLESS в поле vlessUuid; fallback оставлен для старых тестовых ответов.
    uuid = muser.get("vlessUuid") or (((muser.get("proxies") or {}).get("vless") or {}).get("id")) or ""
    if not uuid:
        return None
    sni_query = f"?sni={sni}" if sni else ""
    return f"hysteria2://{username}:{uuid}@{host}:{port}/{sni_query}"


async def _sync_hy2(uid: int, sub, muser: dict, limit_gb: int):
    """Premium (безлимит) получает ссылки Hysteria2 для NL и DE; Basic — ни одной."""
    username = remnawave.username_for(uid)
    premium = not limit_gb  # мост на каждом узле пускает только data_limit=0
    want_nl = hysteria2_link(username, muser) if premium else None
    want_de = hysteria2_link(username, muser, host=config.HYSTERIA2_DE_HOST,
                             port=config.HYSTERIA2_DE_PORT, sni=config.HYSTERIA2_DE_SNI) if premium else None
    if db.row_get(sub, "hy2_text") != want_nl:
        db.set_sub_hy2(uid, want_nl)
        sub = db.get_active_sub(uid) or sub
    if db.row_get(sub, "hy2_text_de") != want_de:
        db.set_sub_hy2_de(uid, want_de)
        sub = db.get_active_sub(uid) or sub
    return sub


async def _panel_provision(uid: int, sub, extend_days: int = 0):
    """Создать/обновить пользователя Remnawave и сохранить subscriptionUrl в рабочей БД."""
    m = remnawave.client()
    username = remnawave.username_for(uid)
    expire_at = remnawave.as_utc_iso(sub["expires_at"])
    limit_gb = plan_data_limit_gb(sub["plan_id"])
    limit_bytes = limit_gb * GB
    squad_uuid = remnawave.squad_uuid_for_plan(sub["plan_id"])
    # Basic всегда 1; Premium держит базовые 3 и оплаченные add-on слоты, не выше 5.
    stored_devices = int(sub["devices"] or 0)
    device_limit = plan_device_limit(sub["plan_id"], stored_devices)
    if stored_devices != device_limit:
        db.set_active_sub_devices(uid, device_limit)
        sub = db.get_active_sub(uid) or sub
    muser = await m.get_user(username)

    if muser is None:
        muser = await m.create_user(
            username=username,
            expire_at=expire_at,
            traffic_limit_bytes=limit_bytes,
            hwid_device_limit=device_limit,
            telegram_id=uid,
            active_internal_squads=[squad_uuid],
            description=f"tg:{uid}",
        )
        url = muser.get("subscriptionUrl") or ""
        if not url:
            raise RuntimeError("Remnawave не вернула subscriptionUrl")
        db.set_sub_key(uid, url)
        sub = db.get_active_sub(uid) or sub
    else:
        user_id = muser.get("id")
        if user_id is None:
            raise RuntimeError(f"Remnawave не вернула числовой id для {username}")
        user_id = int(user_id)

        # Оплаченный срок продлеваем штатным v3 action; ниже сверяем дату с SQLite,
        # чтобы учесть промокоды, реферальные дни и секунды округления.
        if extend_days > 0:
            await m.extend_user(user_id, extend_days)

        fields = {
            "expireAt": expire_at,
            "trafficLimitBytes": limit_bytes,
            "trafficLimitStrategy": "NO_RESET",
            "hwidDeviceLimit": device_limit,
            # Назначаем строго один сквад по текущему оплаченному тарифу;
            # это также мигрирует старых клиентов и переключает upgrade/downgrade.
            "activeInternalSquads": [squad_uuid],
        }
        if muser.get("telegramId") is None:
            fields["telegramId"] = int(uid)
        if extend_days > 0 or muser.get("status") == "EXPIRED":
            # Оплаченная подписка должна снова работать; EXPIRED при активной SQLite-подписке — миграция даты.
            fields["status"] = "ACTIVE"
        updated = await m.update_user(user_id, fields)
        if isinstance(updated, dict) and updated:
            muser = updated

        if limit_bytes > 0 and extend_days > 0:
            # Basic: новый оплаченный срок получает полный лимит трафика заново.
            try:
                await m.reset_traffic(user_id)
            except Exception as e:  # noqa: BLE001
                log.warning("reset_traffic %s: %s", username, e)

        url = muser.get("subscriptionUrl") or ""
        if not url:
            raise RuntimeError("Remnawave не вернула subscriptionUrl")
        if url != sub["key_text"]:
            db.set_sub_key(uid, url)
            sub = db.get_active_sub(uid) or sub

    return await _sync_hy2(uid, sub, muser, limit_gb)  # Premium → дополнительные Hysteria2-ссылки, Basic → убрать


def _active_paid_sub(uid: int):
    """Return only a live Basic/Premium subscription backed by a recorded paid order.

    Trial/legacy rows, free grants and stale subscriptions do not qualify as a paid referrer.
    """
    sub = db.get_active_sub(uid)
    if not sub:
        return None
    plan_id = str(sub["plan_id"])
    plan = PLAN_BY_ID.get(plan_id)
    order_id = db.row_get(sub, "order_id")
    if not plan or plan.price <= 0 or not order_id:
        return None
    try:
        order = db.get_order(int(order_id))
    except (TypeError, ValueError):
        return None
    if not order:
        return None
    try:
        same_user = int(order["user_id"]) == int(uid)
    except (KeyError, IndexError, TypeError, ValueError):
        same_user = False
    try:
        same_plan = str(order["plan_id"]) == plan_id
        status = order["status"]
        paid_at = order["paid_at"]
    except (KeyError, IndexError, TypeError):
        return None
    if not same_user or not same_plan or status not in ("paid", "issued") or not paid_at:
        return None
    return sub


async def _referral_bonus(bot: Bot, uid: int, order_id: int | None, plan_id: str) -> None:
    """Award referral days only after a real paid plan purchase is issued.

    The invitee gets their one-time bonus; the inviter gets +5 only while holding an active
    paid Basic/Premium subscription. Missing, trial, legacy or free-grant rows are never created
    or extended; the existing admin fallback is retained for ineligible inviters.
    """
    if not order_id:
        return
    purchase = db.get_order(order_id)
    if not purchase:
        return
    try:
        purchase_user = int(purchase["user_id"])
        purchase_plan = str(purchase["plan_id"])
        purchase_status = purchase["status"]
        paid_at = purchase["paid_at"]
    except (KeyError, IndexError, TypeError, ValueError):
        return
    paid_plan = PLAN_BY_ID.get(purchase_plan)
    if (purchase_user != int(uid) or purchase_plan != str(plan_id) or not paid_plan
            or paid_plan.price <= 0 or purchase_status != "issued" or not paid_at):
        return

    u = db.get_user(uid)
    if not (u and u["ref_by"] and u["ref_by"] != uid):
        return
    lang = db.get_lang(uid)
    # 1) приглашённому — один раз после первой реальной покупки по реферальной ссылке.
    if REFERRAL_INVITEE_BONUS_DAYS > 0 and not db.kv_get(f"ref_invitee:{uid}") and db.get_active_sub(uid):
        db.add_days(uid, REFERRAL_INVITEE_BONUS_DAYS)
        db.kv_set(f"ref_invitee:{uid}", db.iso(db.utcnow()))
        sub = db.get_active_sub(uid)
        try:
            if remnawave.enabled():
                # Full provisioning also creates a missing panel user and sets the purchased tier's squad.
                await _panel_provision(uid, sub)
        except Exception as e:  # noqa: BLE001
            log.warning("invitee referral subscription sync: %s", e)
        await safe_send(bot, uid, texts.t(lang, "ref_invitee_bonus", days=REFERRAL_INVITEE_BONUS_DAYS,
                                         dd=texts.days_word(lang, REFERRAL_INVITEE_BONUS_DAYS),
                                         expires=screens.fmt_date(sub["expires_at"])))
    # 2) пригласившему — только за фактически оплаченную подписку друга и при активном платном сроке.
    if REFERRAL_BONUS_DAYS <= 0:
        return
    referrer_uid = int(u["ref_by"])
    ref_sub = _active_paid_sub(referrer_uid)
    if ref_sub:
        db.add_days(referrer_uid, REFERRAL_BONUS_DAYS)
        ref_sub = db.get_active_sub(referrer_uid)  # may expire between eligibility check and update
    if ref_sub:
        try:
            if remnawave.enabled():
                # Local subscription tariff determines Basic vs LTE; provisioning cannot create a new sub.
                await _panel_provision(referrer_uid, ref_sub)
        except Exception as e:  # noqa: BLE001
            log.warning("referrer subscription sync: %s", e)
        lang = db.get_lang(referrer_uid)
        await safe_send(bot, referrer_uid, texts.t(lang, "referral_bonus", expires=screens.fmt_date(ref_sub["expires_at"])))
    else:
        await notify_admins(bot, f"👥 Реферальный бонус: {screens.user_tag(db.get_user(referrer_uid))} "
                                 f"(id <code>{referrer_uid}</code>) привёл платящего клиента, но у пригласившего "
                                 f"нет активной платной подписки — начислите при желании: /grant {referrer_uid} {plan_id}")


def schedule(coro) -> None:
    """Фоновая задача (используется в вебхуке, чтобы ответить RollyPay быстрее 10 с)."""
    try:
        asyncio.get_running_loop().create_task(coro)
    except RuntimeError:
        asyncio.run(coro)


async def wipe_all_keys(order_statuses: tuple = ("issued", "rejected")) -> dict:
    """Сбросить все выданные ключи (тестовые): удалить пользователей в панели Remnawave для каждой подписки,
    затем удалить подписки и закрытые заказы в базе. Пользователи бота остаются."""
    removed_panel = 0
    errors = 0
    if remnawave.enabled():
        import db as _db
        for row in _db.all_subs_users():
            username = remnawave.username_for(row["user_id"])
            try:
                user = await remnawave.client().get_user(username)
                if user and user.get("id") is not None:
                    await remnawave.client().remove_user(int(user["id"]))
                    removed_panel += 1
            except Exception as e:  # noqa: BLE001
                errors += 1
                log.warning("wipe: панель, %s: %s", username, e)
    res = db.wipe_subs_and_orders(order_statuses)
    res.update({"panel_users_removed": removed_panel, "panel_errors": errors})
    log.warning("WIPE: удалено подписок %s, заказов %s, пользователей панели %s", res["subs"], res["orders"], removed_panel)
    return res
