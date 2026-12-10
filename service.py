# -*- coding: utf-8 -*-
"""Бизнес-логика: подтверждение оплаты, выдача ключа / докупка устройств, уведомления админов, бонусы."""
import asyncio
import logging
import config
from html import escape

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

import db
import keyboards as kb
import marzban
import screens
import texts
from config import ADMIN_IDS, DEVICES_MAX, DEVICE_ADDON_ID, GB, PLAN_BY_ID, PLANS, PROMO_ENABLED, REFERRAL_BONUS_DAYS, REFERRAL_INVITEE_BONUS_DAYS, TIER_BY_PLAN, plan_data_limit_gb, plan_devices

log = logging.getLogger("service")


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
    """Платёж подтверждён (вебхук RollyPay или ручная проверка). Возвращает False, если заказ уже обработан."""
    order = db.get_order(order_id)
    if not order or order["status"] in ("paid", "issued"):
        return False
    if payment_id:
        db.set_payment_id(order_id, payment_id)
    db.set_order_status(order_id, "paid")
    order = db.get_order(order_id)
    uid, lang = order["user_id"], db.get_lang(order["user_id"])

    # докупка устройства — ключ не нужен, начисляем сразу
    if order["plan_id"] == DEVICE_ADDON_ID:
        await grant_device(bot, uid, order_id, admin_id=0)
        return True

    if marzban.enabled():
        # автовыдача: клиент получает ОДНО сообщение — карточка с ключом и меню под ней
        try:
            await issue_key(bot, uid=uid, plan_id=order["plan_id"], order_id=order_id,
                            key_text=None, key_file_id=None, admin_id=0)
            await notify_admins(bot, "💰 <b>Оплата получена (RollyPay) — ключ выдан автоматически</b>\n"
                                    + order_brief(order, "авто-оплата"))
        except Exception as e:  # noqa: BLE001
            log.exception("auto issue failed")
            await safe_send(bot, uid, texts.t(lang, "paid_wait_key", oid=order_id))
            await notify_admins(bot, f"💰 <b>Оплата получена, но автовыдача не удалась</b> ({e}) — выдайте вручную\n"
                                      + order_brief(order, "авто-оплата"), kb.admin_order(order))
        return True

    # панель не настроена — ключ выдаст админ, предупреждаем клиента
    await safe_send(bot, uid, texts.t(lang, "paid_wait_key", oid=order_id))
    await notify_admins(bot, "💰 <b>Оплата получена (RollyPay)</b>\n" + order_brief(order, "авто-оплата"),
                        kb.admin_order(order))
    return True


def order_is_test(order_id: int) -> bool:
    o = db.get_order(order_id)
    return bool(o and o["via"] == "rollypay_test")


async def on_payment_failed(order_id: int, status: str) -> None:
    """RollyPay: canceled/expired — деньги не получены. Закрываем «висящий» заказ.
    Поздняя оплата (paid после expired) всё равно пройдёт через on_payment_paid: он такие заказы не отбрасывает."""
    order = db.get_order(order_id)
    if not order or order["status"] not in ("new", "awaiting"):
        return
    db.set_order_status(order_id, "expired" if status == "expired" else "canceled")
    log.info("order %s → %s (rollypay)", order_id, status)


async def revoke_user(uid: int) -> bool:
    """Отключить доступ пользователю: удалить из панели Marzban и погасить его подписки.
    True — если ключ в панели был и удалён."""
    revoked = False
    if marzban.enabled():
        name = marzban.username_for(uid)
        try:
            if await marzban.client().get_user(name):
                await marzban.client().remove_user(name)
                revoked = True
        except Exception as e:  # noqa: BLE001
            log.warning("revoke %s: %s", name, e)
    db.deactivate_user_subs(uid)
    return revoked


async def on_payment_reversed(bot: Bot, order_id: int, payment_id: str | None, status: str) -> None:
    """RollyPay: refunded/chargeback по оплаченному платежу — деньги вернули клиенту, доступ гасим.
    Идемпотентно: повторный колбэк по тому же заказу ничего не делает."""
    order = db.get_order(order_id)
    if not order or order["status"] in ("refunded", "chargeback"):
        return
    db.set_order_status(order_id, status)
    uid = order["user_id"]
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


async def grant_device(bot: Bot, uid: int, order_id: int, admin_id: int) -> None:
    devices = db.add_devices(uid, 1, DEVICES_MAX)
    if order_id:
        db.set_order_status(order_id, "issued", admin_id)
    lang = db.get_lang(uid)
    if devices is None:
        await safe_send(bot, uid, texts.t(lang, "no_sub_for_devices"))
        return
    from texts import devices_word
    await safe_send(bot, uid, texts.t(lang, "device_added", devices=devices, dw=devices_word(lang, devices)),
                    reply_markup=kb.main_inline(lang, uid))


async def refresh_key(uid: int) -> None:
    """Сверяет сохранённую ссылку подписки с панелью: после переезда/пересоздания пользователя
    в панели старая ссылка даёт 404 — заменяем на актуальную (UUID при этом не меняется)."""
    if not marzban.enabled():
        return
    sub = db.get_active_sub(uid)
    if not sub or not sub["key_text"] or sub["key_file_id"]:
        return
    try:
        muser = await marzban.client().get_user(marzban.username_for(uid))
    except Exception as e:  # noqa: BLE001
        log.warning("refresh_key %s: %s", uid, e)
        return
    if not muser:
        return
    url = muser.get("subscription_url") or ""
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
        if hy2:   # Premium: Hysteria2 в Нидерландах (в подписку Marzban не входит)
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
    # устройств — сколько положено уровню тарифа; докупленные ранее сохраняются при продлении/смене уровня
    new_dev = plan_devices(plan.id)
    cur = db.get_active_sub(uid)
    if cur:
        addons = max(0, cur["devices"] - plan_devices(cur["plan_id"]))
        new_dev = min(DEVICES_MAX, new_dev + addons)
    # промокод из заказа: бонусные дни прибавляем к сроку сразу (цена заказа не меняется)
    promo_code, promo_days = _order_promo(uid, order_id)
    sub = db.create_or_extend_sub(uid, plan.id, plan.days + promo_days, new_dev, order_id, key_text, key_file_id)
    if order_id:
        db.set_order_status(order_id, "issued", admin_id)
    if promo_code:
        db.promo_use(promo_code, uid, order_id)
    if marzban.enabled() and not key_file_id and not key_text:
        sub = await _panel_provision(uid, sub)
    await deliver_key(bot, uid, lang, sub)
    if promo_code:
        await safe_send(bot, uid, texts.t(lang, "promo_applied", code=promo_code, days=promo_days,
                                         dd=texts.days_word(lang, promo_days)))
    # меню уже прикреплено к карточке ключа (deliver_key) — отдельного сообщения не нужно
    await _referral_bonus(bot, uid, order_id, plan.id)


def hysteria2_link(username: str, muser: dict, *, host: str | None = None,
                   port: str | None = None, sni: str | None = None) -> str | None:
    """hysteria2://<user>:<uuid>@host:port/?sni=… — пароль = UUID пользователя панели.
    Если параметры локации не переданы, используется основной (NL) узел."""
    host = config.HYSTERIA2_HOST if host is None else host
    port = config.HYSTERIA2_PORT if port is None else port
    sni = config.HYSTERIA2_SNI if sni is None else sni
    if not host or not muser:
        return None
    uuid = (((muser.get("proxies") or {}).get("vless") or {}).get("id")) or ""
    if not uuid:
        return None
    sni_query = f"?sni={sni}" if sni else ""
    return f"hysteria2://{username}:{uuid}@{host}:{port}/{sni_query}"


async def _sync_hy2(uid: int, sub, muser: dict, limit_gb: int):
    """Premium (безлимит) получает ссылки Hysteria2 для NL и DE; Basic — ни одной."""
    username = marzban.username_for(uid)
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


async def _panel_provision(uid: int, sub):
    """Создаёт пользователя VPN в Marzban (или продлевает срок) и сохраняет ссылку подписки как ключ."""
    m = marzban.client()
    username = marzban.username_for(uid)
    expire_ts = int(db.parse(sub["expires_at"]).timestamp())
    limit_gb = plan_data_limit_gb(sub["plan_id"])
    limit_bytes = limit_gb * GB
    reset = "no_reset"   # лимит общий на весь срок, счётчик обнуляем при каждой выдаче/продлении
    muser = await m.get_user(username)
    if muser is None:
        days = max(1, screens.days_left(sub["expires_at"]))
        muser = await m.create_user(username, days, note=f"tg:{uid}",
                                    data_limit_bytes=limit_bytes, reset_strategy=reset)
        url = muser.get("subscription_url") or ""
        if not url:
            raise RuntimeError("панель не вернула ссылку подписки")
        db.set_sub_key(uid, url)
        sub = db.get_active_sub(uid)
    elif not sub["key_text"]:
        db.set_sub_key(uid, muser.get("subscription_url") or "")
        sub = db.get_active_sub(uid)
    if int(muser.get("data_limit") or 0) != limit_bytes or muser.get("data_limit_reset_strategy") != reset:
        # тариф изменился (Базовая ↔ Premium) — переносим лимит в панель и снимаем блокировку
        await m.set_limits(username, limit_bytes, reset, activate=(muser.get("status") == "limited"))
    if limit_gb:
        # оплачен новый срок — обнуляем израсходованный трафик, иначе лимит «съест» прошлый период
        try:
            await m.reset_usage(username)
        except Exception as e:  # noqa: BLE001
            log.warning("reset_usage %s: %s", username, e)
    await m.set_expire(username, expire_ts)   # срок в панели = сроку подписки в боте (с учётом продлений)
    return await _sync_hy2(uid, sub, muser, limit_gb)   # Premium → ссылка Hysteria2, Basic → убрать


async def _referral_bonus(bot: Bot, uid: int, order_id: int | None, plan_id: str) -> None:
    """Бонусы после выдачи ключа. Приглашённому — +REFERRAL_INVITEE_BONUS_DAYS к первой оплаченной подписке (один раз);
    пригласившему — +REFERRAL_BONUS_DAYS за каждую покупку друга, если у самого пригласившего есть активная
    подписка (иначе — уведомление админам с подсказкой /grant)."""
    if not order_id:
        return
    u = db.get_user(uid)
    if not (u and u["ref_by"] and u["ref_by"] != uid):
        return
    lang = db.get_lang(uid)
    # 1) приглашённому — один раз, при первой оплате по реферальной ссылке
    if REFERRAL_INVITEE_BONUS_DAYS > 0 and not db.kv_get(f"ref_invitee:{uid}") and db.get_active_sub(uid):
        db.add_days(uid, REFERRAL_INVITEE_BONUS_DAYS)
        db.kv_set(f"ref_invitee:{uid}", db.iso(db.utcnow()))
        sub = db.get_active_sub(uid)
        try:
            await marzban.sync_expire(uid, sub["expires_at"])
        except Exception as e:  # noqa: BLE001
            log.warning("invitee sync_expire: %s", e)
        await safe_send(bot, uid, texts.t(lang, "ref_invitee_bonus", days=REFERRAL_INVITEE_BONUS_DAYS,
                                         dd=texts.days_word(lang, REFERRAL_INVITEE_BONUS_DAYS),
                                         expires=screens.fmt_date(sub["expires_at"])))
    # 2) пригласившему
    if REFERRAL_BONUS_DAYS <= 0:
        return
    if db.get_active_sub(u["ref_by"]):
        db.add_days(u["ref_by"], REFERRAL_BONUS_DAYS)
        ref_sub = db.get_active_sub(u["ref_by"])
        try:
            await marzban.sync_expire(u["ref_by"], ref_sub["expires_at"])
        except Exception as e:  # noqa: BLE001
            log.warning("referral sync_expire: %s", e)
        lang = db.get_lang(u["ref_by"])
        await safe_send(bot, u["ref_by"], texts.t(lang, "referral_bonus", expires=screens.fmt_date(ref_sub["expires_at"])))
    else:
        await notify_admins(bot, f"👥 Реферальный бонус: {screens.user_tag(db.get_user(u['ref_by']))} "
                                 f"(id <code>{u['ref_by']}</code>) привёл платящего клиента, но сам без подписки — "
                                 f"начислите при желании: /grant {u['ref_by']} {plan_id}")


def schedule(coro) -> None:
    """Фоновая задача (используется в вебхуке, чтобы ответить RollyPay быстрее 10 с)."""
    try:
        asyncio.get_running_loop().create_task(coro)
    except RuntimeError:
        asyncio.run(coro)


async def wipe_all_keys(order_statuses: tuple = ("issued", "rejected")) -> dict:
    """Сбросить все выданные ключи (тестовые): удалить пользователей в панели Marzban для каждой подписки,
    затем удалить подписки и закрытые заказы в базе. Пользователи бота остаются."""
    removed_panel = 0
    errors = 0
    if marzban.enabled():
        import db as _db
        for row in _db.all_subs_users():
            name = marzban.username_for(row["user_id"])
            try:
                if await marzban.client().get_user(name):
                    await marzban.client().remove_user(name)
                    removed_panel += 1
            except Exception as e:  # noqa: BLE001
                errors += 1
                log.warning("wipe: панель, %s: %s", name, e)
    res = db.wipe_subs_and_orders(order_statuses)
    res.update({"panel_users_removed": removed_panel, "panel_errors": errors})
    log.warning("WIPE: удалено подписок %s, заказов %s, пользователей панели %s", res["subs"], res["orders"], removed_panel)
    return res
