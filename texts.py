# -*- coding: utf-8 -*-
"""Все клиентские тексты (RU / EN). Формулировки главного экрана и экрана оплаты — по образцу референса."""
from config import BRAND, DEVICES_DEFAULT, DEVICES_MAX, DEVICE_ADDON_ID, DEVICE_ADDON_PRICE, PLANS, REFERRAL_BONUS_DAYS, REFERRAL_INVITEE_BONUS_DAYS, REFERRAL_CONTEST_DAYS, REFERRAL_CONTEST_WINNERS, REFERRAL_CONTEST_PRIZE_DAYS, \
    SUPPORT_CONTACT, SUPPORT_HOURS


# ── формы множественного числа ──
def plural_ru(n: int, one: str, few: str, many: str) -> str:
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return one
    if 2 <= n10 <= 4 and not (12 <= n100 <= 14):
        return few
    return many


def days_word(lang: str, n: int) -> str:
    return plural_ru(n, "день", "дня", "дней") if lang == "ru" else ("day" if n == 1 else "days")


def devices_word(lang: str, n: int) -> str:
    return plural_ru(n, "устройство", "устройства", "устройств") if lang == "ru" else ("device" if n == 1 else "devices")


T = {
    # ── главный экран ──
    "header": {"ru": "🌐 <b>{BRAND}</b>", "en": "🌐 <b>{BRAND}</b>"},
    "status_active": {"ru": "⚠️ Статус: ✅ <b>Подписка активна</b>", "en": "⚠️ Status: ✅ <b>Subscription active</b>"},
    "status_none": {"ru": "⚠️ Статус: ⛔ <b>Нет подписки</b>", "en": "⚠️ Status: ⛔ <b>No subscription</b>"},
    "status_expired": {"ru": "⚠️ Статус: ❌ <b>Подписка истекла</b>", "en": "⚠️ Status: ❌ <b>Subscription expired</b>"},
    "expired_line": {"ru": "✨ Подписка истекла · {expires}", "en": "✨ Subscription expired · {expires}"},
    "note_expired": {"ru": "💳 Продли — доступ вернётся сразу", "en": "💳 Renew — access is restored instantly"},
    "hint_none": {"ru": "💳 Выбери тариф — ключ появится сразу", "en": "💳 Pick a plan — your key appears instantly"},
    "id_line": {"ru": '🆔 ID: <a href="tg://user?id={uid}">{uid}</a>', "en": '🆔 ID: <a href="tg://user?id={uid}">{uid}</a>'},
    "plan_line": {"ru": "✨ Тариф «{plan}» · {devices} {dw}", "en": "✨ {plan} plan · {devices} {dw}"},
    "expiry_line": {"ru": "📅 До <b>{expires}</b> · осталось {days} {dd}", "en": "📅 Until <b>{expires}</b> · {days} {dd} left"},
    "note_active": {"ru": "🔁 Продли заранее — доступ не прервётся", "en": "🔁 Renew in advance — no interruption"},
    "note_none": {"ru": "✨ Безлимитный трафик · высокая скорость", "en": "✨ Unlimited traffic · high speed"},
    "support_line": {"ru": "🛟 Поддержка {SUPPORT_HOURS}", "en": "🛟 Support {SUPPORT_HOURS}"},
    "cabinet_line": {"ru": "🌐 Личный кабинет: <a href=\"{url}\">{host}</a> ↗",
                     "en": "🌐 Dashboard: <a href=\"{url}\">{host}</a> ↗"},
    "star": {"ru": "⭐ {BRAND}", "en": "⭐ {BRAND}"},
    "key_header": {"ru": "🔑 ВАШ КЛЮЧ ↓", "en": "🔑 YOUR KEY ↓"},
    "no_sub_hint": {"ru": "👉 Чтобы получить ключ, нажмите <b>«💳 Купить подписку»</b> ниже — это займет минуту:",
                     "en": "👉 To get your key, tap <b>“💳 Buy subscription”</b> below — it takes a minute:"},
    "intro_title": {"ru": "<b>Что умеет этот бот?</b>", "en": "<b>What can this bot do?</b>"},
    "intro_try": {"ru": "🚀 Попробуйте {BRAND}!", "en": "🚀 Try {BRAND}!"},
    "intro_feat1": {"ru": "🌍 Безлимитный трафик и высокая скорость", "en": "🌍 Unlimited traffic and high speed"},
    "intro_feat2": {"ru": "💻 Windows, Android, iOS и другие платформы", "en": "💻 Windows, Android, iOS and other platforms"},
    "intro_feat3": {"ru": "🔑 Один ключ — на все ваши устройства", "en": "🔑 One key — for all your devices"},
    "intro_support": {"ru": "🛟 Поддержка {SUPPORT_HOURS}", "en": "🛟 Support {SUPPORT_HOURS}"},
    # ── оплата ──
    "plans_title": {"ru": "⚡ <b>Покупка подписки {BRAND}</b>", "en": "⚡ <b>Get {BRAND} subscription</b>"},
    "plans_what": {"ru": "Что вы получаете:", "en": "What you get:"},
    "plans_feat4": {"ru": "🔐 Шифрование Reality — современные стандарты безопасности.",
                    "en": "🔐 Reality encryption — modern security standards."},
    "plans_choose_level": {"ru": "⬇️ <b>Выберите уровень подписки:</b>", "en": "⬇️ <b>Choose your subscription level:</b>"},
    "tier_basic_btn": {"ru": "⚡ Базовая", "en": "⚡ Basic"},
    "tier_premium_btn": {"ru": "⭐ Premium", "en": "⭐ Premium"},
    "tier_basic_title": {"ru": "⚡ <b>Базовая подписка</b>", "en": "⚡ <b>Basic subscription</b>"},
    "tier_basic_feat1": {"ru": "♾ Безлимитный трафик", "en": "♾ Unlimited traffic"},
    "tier_basic_feat2": {"ru": "⚠️ Но не более {gb} ГБ в день", "en": "⚠️ But no more than {gb} GB per day"},
    "tier_basic_feat3": {"ru": "🔁 Лимит сбрасывается каждые сутки", "en": "🔁 The limit resets every 24 hours"},
    "tier_premium_title": {"ru": "⭐ <b>Premium подписка</b>", "en": "⭐ <b>Premium subscription</b>"},
    "tier_premium_feat1": {"ru": "♾ Безлимит без дневного лимита", "en": "♾ Unlimited, no daily cap"},
    "tier_premium_feat2": {"ru": "🚀 Максимальная скорость на сервере", "en": "🚀 Maximum server speed"},
    "tier_premium_feat3": {"ru": "🌍 Стабильная скорость в любое время", "en": "🌍 Stable speed at any time"},
    "tier_premium_feat4": {"ru": "📡 LTE-локации для устойчивого подключения и обхода глушилок", "en": "📡 LTE locations for resilient connectivity when networks are throttled or disrupted"},
    "tier_basic_traffic": {"ru": "📶 Трафик: <b>{gb} ГБ</b> за каждый месяц подписки", "en": "📶 Traffic: <b>{gb} GB</b> for every month"},
    "tier_basic_limits": {"ru": "📊 {rows}", "en": "📊 {rows}"},
    "tier_basic_total": {"ru": "📏 Лимит общий на весь срок — не сбрасывается", "en": "📏 The cap covers the whole period — no resets"},
    "tier_devices": {"ru": "📱 Устройств в тарифе: <b>{dev}</b>.",
                     "en": "📱 Devices included: <b>{dev}</b>."},
    "tier_devices_addon": {"ru": "➕ На Basic и Premium можно докупить слот за <b>{price}</b> — всего до <b>{max}</b> устройств.",
                            "en": "➕ Basic and Premium can add a slot for <b>{price}</b> — up to <b>{max}</b> devices total."},
    "tier_choose": {"ru": "⬇️ <b>Выберите срок подписки:</b>", "en": "⬇️ <b>Choose your subscription period:</b>"},
    "channel_gate": {
        "ru": ("📢 <b>Подпишитесь на наш канал</b>\n\n"
               "Это обязательное условие работы бота — там публикуются новости сервиса, акции "
               "и статус серверов.\n\n"
               "1️⃣ Нажмите «📢 Подписаться» ниже\n"
               "2️⃣ Вернитесь сюда и нажмите «✅ Я подписался»"),
        "en": ("📢 <b>Subscribe to our channel</b>\n\n"
               "It's required to use the bot — service news, promos and server status are posted there.\n\n"
               "1️⃣ Tap “📢 Subscribe” below\n"
               "2️⃣ Come back and tap “✅ I subscribed”"),
    },
    "channel_sub_btn": {"ru": "📢 Подписаться", "en": "📢 Subscribe"},
    "channel_check_btn": {"ru": "✅ Я подписался", "en": "✅ I subscribed"},
    "channel_still": {"ru": "Пока не вижу подписки. Нажмите «📢 Подписаться», затем вернитесь и попробуйте снова.",
                      "en": "I don't see your subscription yet. Tap “Subscribe”, then come back and try again."},
    "channel_back_to_pay": {
        "ru": "↩️ Возвращаем вас к оплате — нажмите «Оплатить» ещё раз:",
        "en": "↩️ Back to checkout — tap “Pay” once more:",
    },
    "channel_thanks": {"ru": "🎉 Спасибо! Все разделы открыты.", "en": "🎉 Thanks! All sections unlocked."},
    "trial_channel_gate": {
        "ru": "📢 <b>Подпишитесь на канал, чтобы получить бесплатный trial.</b>\n\nПосле подписки нажмите «✅ Проверить подписку». Это условие относится только к пробному периоду; меню, покупки и остальные функции доступны без проверки.",
        "en": "📢 <b>Subscribe to the channel to claim the free trial.</b>\n\nAfter joining, tap “✅ Check subscription”. This requirement applies only to the trial; the menu, purchases and other features work without this check.",
    },
    "trial_channel_not_member": {
        "ru": "Подписку пока не удалось подтвердить. Вступите в канал и нажмите «✅ Проверить подписку» ещё раз.",
        "en": "We could not confirm your membership yet. Join the channel, then tap “✅ Check subscription” again.",
    },
    "trial_channel_unavailable": {
        "ru": "⚠️ Сейчас не удалось проверить подписку на канал. Пробный доступ не выдан. Попробуйте позже или напишите в поддержку — остальные функции бота работают.",
        "en": "⚠️ We could not verify channel membership right now, so no trial was issued. Try again later or contact support; the rest of the bot still works.",
    },
    "trial_not_available": {
        "ru": "Пробный доступ недоступен: он выдаётся один раз и только пользователям без оплаченных подписок.",
        "en": "The trial is unavailable: it is one-time and reserved for users with no paid subscription history.",
    },
    "trial_service_unavailable": {
        "ru": "⚠️ Автовыдача пробного доступа временно недоступна. Попробуйте позже или напишите в поддержку.",
        "en": "⚠️ Trial provisioning is temporarily unavailable. Try again later or contact support.",
    },
    "trial_issue_error": {
        "ru": "⚠️ Пробный доступ пока не удалось настроить. Заявка сохранена — попробуйте ещё раз позже или напишите в поддержку.",
        "en": "⚠️ We could not set up the trial yet. Your request is saved; try again later or contact support.",
    },
    "trial_ready": {
        "ru": ("🎁 <b>Пробный доступ активирован!</b>\n\n"
               "⏳ Срок: <b>2 дня</b> · 📶 Трафик: <b>3 ГБ всего</b> · 📱 Устройство: <b>1</b>\n"
               "📅 Действует до: <b>{expires}</b>\n\n"
               "🔌 <b>Как подключить через Happ:</b> установите Happ → нажмите «+» → добавьте подписку по ссылке ниже → включите подключение.\n\n"
               "🔑 Ваша ссылка:\n<code>{url}</code>"),
        "en": ("🎁 <b>Your free trial is active!</b>\n\n"
               "⏳ Duration: <b>2 days</b> · 📶 Traffic: <b>3 GB total</b> · 📱 Devices: <b>1</b>\n"
               "📅 Valid until: <b>{expires}</b>\n\n"
               "🔌 <b>Connect with Happ:</b> install Happ → tap “+” → add a subscription using the link below → connect.\n\n"
               "🔑 Your link:\n<code>{url}</code>"),
    },
    "trial_reminder_connected": {
        "ru": "🎁 Прошло 2 часа с начала пробного доступа. Удалось подключиться через Happ? Если нужна помощь, нажмите «Как подключить» или напишите в поддержку.",
        "en": "🎁 It has been 2 hours since your trial started. Were you able to connect with Happ? Tap “How to connect” or contact support if you need help.",
    },
    "trial_reminder_before_end": {
        "ru": "⏳ До окончания пробного доступа осталось около 6 часов. Чтобы продолжить пользоваться VPN без перерыва, выберите Basic или Premium.",
        "en": "⏳ Your trial ends in about 6 hours. Choose Basic or Premium to keep using the VPN without interruption.",
    },
    "trial_reminder_expired": {
        "ru": "⌛ Пробный доступ закончился. Продлите VPN на Basic или Premium. И не забудьте: за каждого нового пользователя, который впервые запустит бота по вашей ссылке, пригласившему начисляется <b>+5 дней</b>.",
        "en": "⌛ Your free trial has ended. Renew with Basic or Premium. Remember: invite a new user to start the bot through your link and the inviter gets <b>+5 days</b>.",
    },
    "trial_connected_thanks": {
        "ru": "Здорово! Если подключение пропадёт — инструкция и поддержка всегда доступны в меню.",
        "en": "Great! If your connection stops working, the setup guide and support are always in the menu.",
    },
    "partners": {
        "ru": ("🤝 <b>Сотрудничество с ZunoVPN</b>\n\n"
               "Рассматриваем рекламные размещения и обзоры, взаимные публикации, партнёрские и реферальные форматы.\n\n"
               "Чтобы обсудить предложение, пришлите:\n"
               "• ссылку на канал, блог или площадку;\n"
               "• тематику и описание аудитории;\n"
               "• охваты/просмотры и географию;\n"
               "• желаемый формат, сроки и условия.\n\n"
               "Нажмите кнопку ниже — сообщение менеджеру будет заполнено заранее."),
        "en": ("🤝 <b>Partner with ZunoVPN</b>\n\n"
               "We consider ad placements and reviews, cross-promotion, and partner or referral formats.\n\n"
               "Please include:\n"
               "• a link to your channel, blog or platform;\n"
               "• its topic and audience profile;\n"
               "• reach/views and geography;\n"
               "• your preferred format, timing and terms.\n\n"
               "Tap the button below to open a pre-filled message to our manager."),
    },
    "need_sub_alert": {"ru": "🔒 Раздел доступен при активной подписке", "en": "🔒 This section requires an active subscription"},
    "need_sub": {
        "ru": ("🔒 <b>Раздел доступен при активной подписке</b>\n\n"
               "Выберите тариф — и все возможности откроются сразу после оплаты:\n"
               "📱 управление устройствами · 👥 реферальная программа · 🔁 инструкция по подключению\n\n"
               "👉 Ключ придёт в этот чат автоматически."),
        "en": ("🔒 <b>This section requires an active subscription</b>\n\n"
               "Pick a plan — everything unlocks right after payment:\n"
               "📱 device management · 👥 referral program · 🔁 connection guide\n\n"
               "👉 Your key will arrive in this chat automatically."),
    },
    "ch_outage": {"ru": "🔴 <b>Сбой в работе {BRAND}</b>\n\nСервер временно недоступен. Мы уже разбираемся — о восстановлении сообщим здесь, в канале.\n\nЕсли подключение не работает, просто подождите: ключ и срок подписки сохранятся, потерянное время компенсируем.",
                    "en": "🔴 <b>{BRAND} service disruption</b>\n\nThe server is temporarily unavailable. We are on it — recovery will be announced here.\n\nYour key and subscription remain valid."},
    "ch_recovery": {"ru": "🟢 <b>{BRAND} снова работает</b>\n\nСервер доступен, подключение восстановлено. Приносим извинения за перерыв — если что-то не подключается, напишите в поддержку.",
                    "en": "🟢 <b>{BRAND} is back online</b>\n\nThe server is reachable again. Sorry for the interruption."},
    "about_channel": {"ru": "> 📢 Наш канал: {url}", "en": "> 📢 Our channel: {url}"},
    "channel_btn": {"ru": "📢 Канал", "en": "📢 Channel"},
    "traffic_limited": {"ru": "лимит <b>{gb} ГБ</b> на весь срок", "en": "cap of <b>{gb} GB</b> for the whole period"},
    "traffic_unlimited": {"ru": "без ограничений", "en": "unlimited"},
    "plans_quote": {"ru": "<b>Выберите тариф и срок; число устройств зависит от тарифа.</b>",
                    "en": "<b>Choose a plan and period; device limits depend on the plan.</b>"},
    "plans_feat1": {"ru": "🚀 Безлимитный трафик и высокая скорость.", "en": "🚀 Unlimited traffic and high speed."},
    "plans_feat2": {"ru": "📱 Устройства: 1 на «Базовой», до 3 на «Premium» — ключ один на все.", "en": "📱 Devices: 1 on Basic, up to 3 on Premium — one key for all."},
    "plans_feat3": {"ru": "🌍 Работает на всех устройствах: телефон, ноутбук, ТВ.", "en": "🌍 Works on every device: phone, laptop, TV."},
    "plan_from": {"ru": "от {price}", "en": "from {price}"},
    "plan_view": {
        "ru": ("{badge}<b>{title}</b>\n\n⏳ Срок: <b>{days} {dd}</b>\n📱 Устройств включено: <b>{devices}</b>\n"
               "♾ Трафик: {traffic}{save}\n💰 Стоимость: <b>{price}</b>\n\n"
               "Выберите способ оплаты ниже: рублями через Rolly Pay/перевод или Telegram Stars. "
               "После подтверждения платежа ключ придёт сюда автоматически."),
        "en": ("{badge}<b>{title}</b>\n\n⏳ Period: <b>{days} {dd}</b>\n📱 Devices included: <b>{devices}</b>\n"
               "♾ Traffic: {traffic}{save}\n💰 Price: <b>{price}</b>\n\n"
               "Choose a payment method below: RUB via Rolly Pay/bank transfer, or Telegram Stars. "
               "Your key will arrive here automatically after payment is confirmed."),
    },
    "plan_save": {"ru": "\n💰 Экономия {note}", "en": "\n💰 Save {note}"},
    "pay_url_screen": {
        "ru": ("🧾 <b>Заказ #{oid}</b>\n📦 {title} · <b>{price}</b>\n\nНажмите кнопку ниже, чтобы открыть страницу оплаты.\n"
               "💳 Доступны СБП, криптовалюта, Crypto Bot и xRocket. Оплата проходит на защищённой странице Rolly Pay.\n\n"
               "<i>После оплаты нажмите «Проверить оплату», если ключ не пришел в течение минуты.</i>"),
        "en": ("🧾 <b>Order #{oid}</b>\n📦 {title} · <b>{price}</b>\n\nTap the button below to open the payment page.\n"
               "💳 Available methods: SBP, cryptocurrency, Crypto Bot, and xRocket. Payment is processed securely on Rolly Pay.\n\n"
               "<i>If the key hasn’t arrived within a minute, tap “Check payment”.</i>"),
    },
    "manual_pay_screen": {
        "ru": ("🧾 <b>Заказ #{oid}</b>\n📦 {title} · <b>{price}</b>\n\n<b>{ptitle}</b>:\n<code>{pdetails}</code>\n\n"
               "⚠️ В комментарии к переводу укажите номер заказа: <b>#{oid}</b>\n\n"
               "После оплаты нажмите «Я оплатил» — мы проверим платеж и пришлем ключ (обычно в течение 10–15 минут)."),
        "en": ("🧾 <b>Order #{oid}</b>\n📦 {title} · <b>{price}</b>\n\n<b>{ptitle}</b>:\n<code>{pdetails}</code>\n\n"
               "⚠️ Put the order number in the payment comment: <b>#{oid}</b>\n\n"
               "After paying, tap “I’ve paid” — we’ll verify the payment and send your key (usually within 10–15 minutes)."),
    },
    "paid_thanks": {
        "ru": "✅ <b>Заявка #{oid} принята!</b>\n\nМы проверяем оплату и пришлем ключ сюда — обычно в течение 10–15 минут.",
        "en": "✅ <b>Request #{oid} received!</b>\n\nWe’re verifying the payment and will send your key here — usually within 10–15 minutes.",
    },
    "paid_wait_key": {
        "ru": "✅ <b>Оплата получена!</b>\n\nЗаказ <b>#{oid}</b> подтверждён. Бот автоматически создаёт/обновляет подписку в Remnawave и пришлёт готовую ссылку сюда. Поддержка уведомлена о задержке.",
        "en": "✅ <b>Payment received!</b>\n\nOrder <b>#{oid}</b> confirmed. The bot is automatically creating/updating your Remnawave subscription and will send the ready link here. Support has been notified about the delay.",
    },
    "check_pending": {
        "ru": "⏳ Платеж пока не найден (статус: <code>{status}</code>). Если вы оплатили — подождите 1–2 минуты и нажмите «Проверить оплату» еще раз.",
        "en": "⏳ Payment not found yet (status: <code>{status}</code>). If you’ve paid, wait 1–2 minutes and tap “Check payment” again.",
    },
    "order_rejected": {
        "ru": "❌ <b>По заказу #{oid}</b>\n\nПлатеж не найден. Если деньги списаны — напишите нам в поддержку (кнопка «🎧 Поддержка» в меню), разберемся.",
        "en": "❌ <b>Order #{oid}</b>\n\nPayment not found. If the money was charged — message us (the “🎧 Support” button in the menu), we’ll sort it out.",
    },
    "pay_error": {
        "ru": "⚠️ Не удалось создать платеж. Попробуйте еще раз через минуту или напишите в поддержку.",
        "en": "⚠️ Couldn’t create the payment. Try again in a minute or contact support.",
    },
    "stars_invoice_error": {
        "ru": "⚠️ Не удалось открыть счёт Telegram Stars. Попробуйте ещё раз или напишите в поддержку.",
        "en": "⚠️ Could not create the Telegram Stars invoice. Try again or contact support.",
    },
    "stars_payment_received": {
        "ru": "⭐ Платёж в Telegram Stars получен. Сейчас оформим доступ и пришлём ссылку в этот чат.",
        "en": "⭐ Telegram Stars payment received. We are setting up your access and will send the link here.",
    },
    "stars_payment_review": {
        "ru": "⭐ Платёж получен, но заказ не удалось автоматически сопоставить. Поддержка уведомлена и проверит оплату.",
        "en": "⭐ Payment received, but the order could not be matched automatically. Support has been notified to review it.",
    },
    "stars_payment_extra": {
        "ru": "⚠️ Похоже, по одному счёту прошёл повторный платёж. Доступ не начислялся повторно; поддержка уведомлена для проверки возврата.",
        "en": "⚠️ A duplicate payment may have been made for one invoice. Access was not granted twice; support has been notified to review a refund.",
    },
    "sub_revoked": {
        "ru": "⛔ <b>Доступ приостановлен</b>\n\nБанк вернул платёж по заказу <b>#{oid}</b> ({what}). Если это ошибка — напишите в поддержку, разберёмся.",
        "en": "⛔ <b>Access suspended</b>\n\nThe bank returned the payment for order <b>#{oid}</b> ({what}). If this is a mistake, contact support.",
    },
    # ── выдача ──
    "key_delivered": {
        "ru": ("🎉 <b>Оплата подтверждена - доступ открыт!</b>\n\n📦 Тариф: <b>{plan}</b>\n📅 Действует до: <b>{expires}</b>\n"
               "📱 Устройств: <b>{devices}</b>\n\n⭐ {BRAND}\n\n<b>ВАШ КЛЮЧ ↓</b>"),
        "en": ("🎉 <b>Payment confirmed — access granted!</b>\n\n📦 Plan: <b>{plan}</b>\n📅 Valid until: <b>{expires}</b>\n"
               "📱 Devices: <b>{devices}</b>\n\n⭐ {BRAND}\n\n<b>YOUR KEY ↓</b>"),
    },
    "key_connect_hint": {
        "ru": "🔌 Как подключиться — кнопка «🔁 Подключиться» в меню ниже.",
        "en": "🔌 How to connect — tap “🔁 Connect” in the menu below.",
    },
    "key_hy2": {
        "ru": ("⚡ <b>Premium — запасной канал Hysteria2 · 🇳🇱 Нидерланды</b> (UDP, выручает, если основной канал не отвечает):\n"
               "<code>{link}</code>\n"
               "Добавьте его в приложение (Hiddify / v2rayNG) отдельной конфигурацией."),
        "en": ("⚡ <b>Premium — backup Hysteria2 channel · 🇳🇱 Netherlands</b> (UDP; helps if the main channel stops responding):\n"
               "<code>{link}</code>\n"
               "Add it in the app (Hiddify / v2rayNG) as a separate profile."),
    },
    "key_hy2_de": {
        "ru": ("⚡ <b>Premium — запасной канал Hysteria2 · 🇩🇪 Германия</b> (UDP):\n"
               "<code>{link}</code>\n"
               "Добавьте его в приложение отдельной конфигурацией."),
        "en": ("⚡ <b>Premium — backup Hysteria2 channel · 🇩🇪 Germany</b> (UDP):\n"
               "<code>{link}</code>\n"
               "Add it in the app as a separate profile."),
    },
    "key_hy2_short": {
        "ru": "⚡ Hysteria2 — Нидерланды (Premium):",
        "en": "⚡ Hysteria2 — Netherlands (Premium):",
    },
    "key_hy2_de_short": {
        "ru": "⚡ Hysteria2 — Германия (Premium):",
        "en": "⚡ Hysteria2 — Germany (Premium):",
    },
    "key_delivered_file": {
        "ru": ("🎉 <b>Оплата подтверждена - доступ открыт!</b>\n\n📦 Тариф: <b>{plan}</b>\n📅 Действует до: <b>{expires}</b>\n"
               "📱 Устройств: <b>{devices}</b>\n\n📎 Файл конфигурации - во вложении. Откройте его в приложении (Hiddify / WireGuard).\n\n"
               "🔌 Как подключить - кнопка «Подключиться» в меню.\n⭐ {BRAND}"),
        "en": ("🎉 <b>Payment confirmed — access granted!</b>\n\n📦 Plan: <b>{plan}</b>\n📅 Valid until: <b>{expires}</b>\n"
               "📱 Devices: <b>{devices}</b>\n\n📎 Config file is attached. Open it in the app (Hiddify / WireGuard).\n\n"
               "🔌 How to connect — tap “How to connect” in the menu.\n⭐ {BRAND}"),
    },
    "device_added": {
        "ru": "📱 <b>+1 устройство подключено!</b>\n\nТеперь ваш ключ работает на <b>{devices}</b> {dw} одновременно.\n⭐ {BRAND}",
        "en": "📱 <b>+1 device added!</b>\n\nYour key now works on <b>{devices}</b> {dw} at the same time.\n⭐ {BRAND}",
    },
    "device_sync_failed": {
        "ru": "✅ Оплата за дополнительное устройство получена. Обновление доступа задержалось — поддержка уже уведомлена.",
        "en": "✅ Payment for the extra device was received. The access update is delayed — support has been notified.",
    },
    "no_sub_for_devices": {
        "ru": "⛔ Нет активной подписки Basic/Premium. Сначала оформите подписку.",
        "en": "⛔ No active Basic/Premium subscription. Purchase a subscription first.",
    },
    "device_addon_premium_only": {
        "ru": "⛔ Дополнительные слоты доступны только на активной подписке Basic или Premium.",
        "en": "⛔ Extra slots are available only on an active Basic or Premium subscription.",
    },
    "trial_device_addon_blocked": {
        "ru": "📱 В пробном доступе разрешено 1 устройство. Докупка слотов доступна после перехода на Basic или Premium.",
        "en": "📱 The trial includes 1 device. Extra slots are available after switching to Basic or Premium.",
    },
    "device_addon_payment_review": {
        "ru": "⚠️ Дополнительный слот не начислен. Поддержка уведомлена и проверит оплаченный заказ.",
        "en": "⚠️ The extra slot was not added. Support has been notified to review the paid order.",
    },
    "devices_max": {"ru": "ℹ️ На вашем тарифе уже максимум устройств (<b>{max}</b>).",
                    "en": "ℹ️ Your plan already has the maximum number of devices (<b>{max}</b>)."},
    "referral_signup_bonus_existing": {
        "ru": "🎁 <b>Вам начислено +{days} {dd} за нового друга!</b>\nВаш активный тариф сохранён и продлён до <b>{expires}</b>.\n\n🔑 Ваша готовая ссылка:\n<code>{url}</code>",
        "en": "🎁 <b>+{days} {dd} for a new friend!</b>\nYour active plan is unchanged and now runs until <b>{expires}</b>.\n\n🔑 Your ready-to-use link:\n<code>{url}</code>",
    },
    "referral_signup_bonus_new": {
        "ru": "🎁 <b>Вам начислено +{days} {dd} за нового друга!</b>\nАктивной подписки не было — создана базовая подписка Basic на {days} {dd}, действует до <b>{expires}</b>. Устройство: 1.\n\n🔑 Ваша готовая ссылка:\n<code>{url}</code>",
        "en": "🎁 <b>+{days} {dd} for a new friend!</b>\nYou had no active subscription, so a Basic subscription was created for {days} {dd}, until <b>{expires}</b>. Devices: 1.\n\n🔑 Your ready-to-use link:\n<code>{url}</code>",
    },
    "referral_signup_sync_failed": {
        "ru": "🎁 +{days} {dd} за нового друга уже начислены. Синхронизация доступа задержалась — поддержка уведомлена.",
        "en": "🎁 +{days} {dd} for your new friend has been credited. Access synchronization is delayed — support has been notified.",
    },
    "referral_contest_prize_existing": {
        "ru": "🏆 <b>Вы в топ-{winners} реферального конкурса!</b>\nВаш приз — Premium на {days} {dd}: тариф повышен до Premium, срок увеличен на {days} {dd}. Лимит устройств — не меньше 3; уже оплаченные дополнительные слоты сохранены. Доступ действует до <b>{expires}</b>.\n\n🔑 Ваша ссылка:\n<code>{url}</code>",
        "en": "🏆 <b>You placed in the referral contest top {winners}!</b>\nYour prize is {days} {dd} of Premium: your plan is now Premium and its expiry has been extended by {days} {dd}. The device limit is at least 3; any paid extra slots are preserved. Access is valid until <b>{expires}</b>.\n\n🔑 Your link:\n<code>{url}</code>",
    },
    "referral_contest_prize_new": {
        "ru": "🏆 <b>Вы в топ-{winners} реферального конкурса!</b>\nВаш приз — подписка Premium на {days} {dd}, действует до <b>{expires}</b>, 3 устройства.\n\n🔑 Ваша готовая ссылка:\n<code>{url}</code>",
        "en": "🏆 <b>You placed in the referral contest top {winners}!</b>\nYour prize is a Premium subscription for {days} {dd}, valid until <b>{expires}</b>, with 3 devices.\n\n🔑 Your ready-to-use link:\n<code>{url}</code>",
    },
    "referral_contest_prize_sync_failed": {
        "ru": "🏆 Приз конкурса — Premium на {days} {dd} — начислен. Синхронизация доступа задержалась; поддержка уведомлена.",
        "en": "🏆 Your Premium contest prize for {days} {dd} was credited. Access synchronization is delayed — support has been notified.",
    },
    # ── рефералка: бонус приглашённому + подсказка «делиться в личке» ──
    "ref_invitee_bonus": {
        "ru": "🎁 <b>Вам +{days} {dd} в подарок</b>\nВы пришли по приглашению друга — спасибо, что выбрали {BRAND}.\nНовый срок действия: <b>{expires}</b>",
        "en": "🎁 <b>+{days} {dd} as a gift</b>\nYou joined via a friend’s invitation — thanks for choosing {BRAND}.\nNew expiry date: <b>{expires}</b>",
    },
    "invite_bonus_friend": {
        "ru": f" Другу — <b>+{REFERRAL_INVITEE_BONUS_DAYS} {plural_ru(REFERRAL_INVITEE_BONUS_DAYS, 'день', 'дня', 'дней')}</b> к первой покупке.",
        "en": f" Your friend gets <b>+{REFERRAL_INVITEE_BONUS_DAYS} {days_word('en', REFERRAL_INVITEE_BONUS_DAYS)}</b> on their first purchase.",
    },
    "invite_share_hint": {
        "ru": "\n> 💌 Делитесь ссылкой в личных сообщениях с теми, кого знаете, — так удобнее и вам, и им.",
        "en": "\n> 💌 Share the link in private messages with people you know — it works best for both sides.",
    },
    # ── промокоды ──
    "promo_btn": {"ru": "🏷 Промокод", "en": "🏷 Promo code"},
    "promo_btn_set": {"ru": "🏷 {code}: +{days} {dd} · убрать", "en": "🏷 {code}: +{days} {dd} · remove"},
    "promo_enter_prompt": {
        "ru": "🏷 <b>Промокод</b>\n\nОтправьте код одним сообщением — бонусные дни прибавятся к подписке после оплаты.\n\n/cancel — отмена.",
        "en": "🏷 <b>Promo code</b>\n\nSend the code in one message — bonus days are added to your subscription after payment.\n\n/cancel — cancel.",
    },
    "promo_bad_not_found": {"ru": "Такого промокода нет. Проверьте написание и попробуйте ещё раз.",
                            "en": "No such promo code. Check the spelling and try again."},
    "promo_bad_inactive": {"ru": "Этот промокод больше не действует.", "en": "This promo code is no longer active."},
    "promo_bad_expired": {"ru": "Срок действия промокода истёк.", "en": "This promo code has expired."},
    "promo_bad_exhausted": {"ru": "Лимит активаций этого промокода исчерпан.", "en": "This promo code has reached its activation limit."},
    "promo_bad_used": {"ru": "Вы уже использовали этот промокод.", "en": "You have already used this promo code."},
    "promo_applied": {"ru": "🏷 <b>Промокод {code} применён</b>\n🎁 К подписке добавлено <b>+{days} {dd}</b>",
                      "en": "🏷 <b>Promo code {code} applied</b>\n🎁 <b>+{days} {dd}</b> added to your subscription"},
    "promo_line": {"ru": "\n🏷 Промокод <b>{code}</b>: +{days} {dd} в подарок",
                   "en": "\n🏷 Promo code <b>{code}</b>: +{days} {dd} as a gift"},
    "promo_cleared": {"ru": "Промокод убран.", "en": "Promo code removed."},
    "promo_cancel_prompt": {"ru": "← Отмена", "en": "← Cancel"},
    # ── напоминания ──
    "expires_soon": {
        "ru": "⏳ <b>{BRAND}: доступ заканчивается {expires}</b>\nОсталось <b>{days} {dd}.</b> Чтобы не остаться без интернета — продлите подписку заранее: меню → «💳 Купить подписку».",
        "en": "⏳ <b>{BRAND}: your access ends on {expires}</b>\n<b>{days} {dd}</b> left. Renew in advance so you don’t lose access: menu → “💳 Buy subscription”.",
    },
    "expired": {
        "ru": "⛔ <b>Доступ приостановлен</b>\nСрок подписки истек. Вернуть доступ можно за минуту: меню → «💳 Купить подписку». Ключ и настройки останутся прежними.",
        "en": "⛔ <b>Access paused</b>\nYour subscription has expired. Restore access in a minute: menu → “💳 Buy subscription”. Your key and settings stay the same.",
    },
    # ── разделы меню ──
    "help": {
        "ru": ("🔌 <b>Как подключиться</b>\n\n<b>1.</b> Установите приложение:\n  • <b>Android</b> - Hiddify или v2rayNG\n"
               "  • <b>iPhone</b> - Hiddify или Streisand\n  • <b>Windows / macOS</b> - Hiddify, v2rayN или V2Box\n\n"
               "<b>2.</b> Скопируйте ваш ключ (кнопка 📋 рядом с сообщением с ключом) и вставьте в приложение: «+» → <i>Добавить из буфера обмена</i>.\n\n"
               "<b>3.</b> Нажмите <b>Подключить</b>. Готово - соединение защищено.\n\n"
               "⚠️ Ключ персональный: не передавайте его другим, иначе он будет сброшен.\n"
               "Если что-то не получается - нажмите «🎧 Поддержка» в меню и напишите нам, поможем с настройкой."),
        "en": ("🔌 <b>How to connect</b>\n\n<b>1.</b> Install the app:\n  • <b>Android</b> — Hiddify or v2rayNG\n"
               "  • <b>iPhone</b> — Hiddify or Streisand\n  • <b>Windows / macOS</b> — Hiddify, v2rayN or V2Box\n\n"
               "<b>2.</b> Copy your key (the 📋 button next to the key message) and add it in the app: “+” → <i>Add from clipboard</i>.\n\n"
               "<b>3.</b> Tap <b>Connect</b>. Done — your connection is protected.\n\n"
               "⚠️ Your key is personal: don’t share it, or it will be reset.\n"
               "If something doesn’t work, tap “🎧 Support” in the menu and message us — we’ll help you set it up."),
    },
    "support": {
        "ru": f"🎧 <b>Поддержка</b>\n\nНапишите ваш вопрос прямо здесь — одним сообщением. Ответ придёт в этот же чат.\n"
              f"🕒 Часы работы: {SUPPORT_HOURS}\n\n"
              "💡 Если не работает VPN — укажите оператора связи и приложение (например: Мегафон + Hiddify на iPhone).",
        "en": f"🎧 <b>Support</b>\n\nJust type your question here — one message. We’ll reply in this chat.\n"
              f"🕒 Hours: {SUPPORT_HOURS}\n\n"
              "💡 For VPN issues, tell us your carrier and the app (e.g. Megafon + Hiddify on iPhone).",
    },
    "consent": {
        "ru": ("📄 <b>Документы сервиса</b>\n\n"
               "Перед началом ознакомьтесь с условиями:\n"
               "• <b>Публичная оферта</b> — договор на оказание услуг (тарифы, оплата, возврат)\n"
               "• <b>Политика конфиденциальности</b> — какие данные мы обрабатываем и как их защищаем\n\n"
               "Нажимая «Принять и продолжить», вы подтверждаете, что вам есть 18 лет, и принимаете условия Оферты и Политики."),
        "en": ("📄 <b>Service documents</b>\n\n"
               "Please review the terms before you start:\n"
               "• <b>Terms of Service (Offer)</b> — the services agreement (plans, payment, refunds)\n"
               "• <b>Privacy Policy</b> — what data we process and how we protect it\n\n"
               "By tapping “Accept and continue” you confirm that you are 18 or older and accept the Terms and the Privacy Policy."),
    },
    "consent_ok": {"ru": "✅ Условия приняты. Приятного использования!", "en": "✅ Terms accepted. Enjoy!"},
    "legal_note": {"ru": "📋 Оформляя и оплачивая заказ, вы принимаете условия публичной оферты.",
                   "en": "📋 By placing and paying for an order you accept the Terms of Service (Offer)."},
    "support_got": {
        "ru": "✅ Сообщение передано в поддержку — ответ придёт сюда же.",
        "en": "✅ Message sent to support — we’ll reply here.",
    },
    "about": {
        "ru": (f"🌴 <b>О сервисе {BRAND}</b>\n\n> ⚡ <b>Высокая скорость</b> и стабильное соединение без ограничений по трафику.\n"
               f"> 🔒 <b>Современное шифрование</b> - ваши данные под защитой.\n"
               f"> 📲 Работает на <b>iOS, Android, Windows, macOS</b> и роутерах.\n"
               f"> 🔄 Включено: <b>1 устройство на Basic, 3 на Premium</b>; на обоих тарифах можно докупить до 5 всего.\n"
               f"> 🛟 Поддержка отвечает лично, без ботов-автоответов.\n> 📄 Работаем по публичной оферте: условия и политика конфиденциальности — кнопки под этим текстом.\n\n⭐ <b>{BRAND}</b> - включил и пользуешься."),
        "en": (f"🌴 <b>About {BRAND}</b>\n\n> ⚡ <b>High speed</b> and a stable connection with unlimited traffic.\n"
               f"> 🔒 <b>Modern encryption</b> — your data stays protected.\n"
               f"> 📲 Works on <b>iOS, Android, Windows, macOS</b> and routers.\n"
               f"> 🔄 Devices included: <b>1 on Basic, 3 on Premium</b>; both plans can add slots up to 5 total.\n"
               f"> 🛟 Real human support, no auto-replies.\n> 📄 We operate under public Terms of Service; documents — buttons below this text.\n\n⭐ <b>{BRAND}</b> — connect and forget."),
    },
    "devices": {
        "ru": ("📱 <b>Устройства подписки</b>\n\n> 📦 Текущий лимит устройств: <b>{devices}</b>.\n"
               f"> 💻 На Basic и Premium можно докупить до <b>{DEVICES_MAX}</b> всего.\n"
               "> 🔑 Одна ссылка подписки для всех устройств — установите приложение и импортируйте её.\n\n"
               f"➕ Докупить 1 устройство — <b>{{price}}</b>"),
        "en": ("📱 <b>Subscription devices</b>\n\n> 📦 Current device limit: <b>{devices}</b>.\n"
               f"> 💻 Both Basic and Premium can add slots up to <b>{DEVICES_MAX}</b> total.\n"
               "> 🔑 One subscription link for all devices — install the app and import it.\n\n"
               f"➕ Add 1 device — <b>{{price}}</b>"),
    },
    "cabinet": {"ru": "👤 <b>Личный кабинет</b>\n\n🌐 <a href=\"{url}\">{host}</a>\n\nТам можно управлять подпиской и устройствами.",
                "en": "👤 <b>Dashboard</b>\n\n🌐 <a href=\"{url}\">{host}</a>\n\nManage your subscription and devices there."},
    "lang_screen": {"ru": "🌐 <b>Язык / Language</b>\n\nВыберите язык интерфейса:\n<i>Choose your interface language:</i>",
                    "en": "🌐 <b>Language / Язык</b>\n\n<i>Выберите язык интерфейса:</i>\nChoose your interface language:"},
    "invite": {
        "ru": ("👥 <b>Пригласить друга</b>\n\n> 🔗 Ваша ссылка:\n<code>{url}</code>\n\n"
               "> 👥 Приглашено: <b>{n}</b> · купили подписку: <b>{n_paid}</b>{bonus}\n\n"
               "Отправьте ссылку другу - он получит быстрый и удобный VPN, а вы бонус."),
        "en": ("👥 <b>Invite a friend</b>\n\n> 🔗 Your link:\n<code>{url}</code>\n\n"
               "> 👥 Invited: <b>{n}</b> · bought a subscription: <b>{n_paid}</b>{bonus}\n\n"
               "Send the link to a friend — they get a fast and convenient VPN, you get a bonus."),
    },
    "invite_bonus": {
        "ru": f"\n🎁 За каждого нового пользователя, впервые запустившего бота по вашей ссылке, — <b>+{REFERRAL_BONUS_DAYS} "
              f"{plural_ru(REFERRAL_BONUS_DAYS, 'день', 'дня', 'дней')}</b> сразу. Если у вас нет активной подписки, будет создан Basic.",
        "en": f"\n🎁 Get <b>+{REFERRAL_BONUS_DAYS} {days_word('en', REFERRAL_BONUS_DAYS)}</b> as soon as a new user starts the bot through your link. If you have no active plan, a Basic subscription is created.",
    },
    "referral_contest_active": {
        "ru": f"\n🏆 Идёт {REFERRAL_CONTEST_DAYS}-дневная акция: топ-{REFERRAL_CONTEST_WINNERS} по новым регистрациям получат по 3 месяца Premium VPN ({REFERRAL_CONTEST_PRIZE_DAYS} дней). Ваш результат: <b>{{n}}</b>. Завершение: <b>{{end}}</b>.",
        "en": f"\n🏆 The {REFERRAL_CONTEST_DAYS}-day contest is live: the top {REFERRAL_CONTEST_WINNERS} by new registrations win 3 months ({REFERRAL_CONTEST_PRIZE_DAYS} days) of Premium VPN each. Your count: <b>{{n}}</b>. Ends: <b>{{end}}</b>.",
    },
    "referral_contest_ending": {
        "ru": "\n🏆 Приём участников завершён, подводим итоги. Победители получат по 3 месяца Premium VPN.",
        "en": "\n🏆 Entries are closed; contest results are being finalized. Winners get 3 months of Premium VPN each.",
    },
    "referral_contest_finished": {
        "ru": "\n🏆 Реферальный конкурс завершён. Спасибо за участие!",
        "en": "\n🏆 The referral contest has ended. Thanks for participating!",
    },
    "my": {
        "ru": ("📱 <b>Моя подписка</b>\n\n> 📦 Тариф: <b>{plan}</b>\n> 📅 Действует до: <b>{expires}</b> (осталось {days} {dd})\n"
               "> 📱 Устройств: <b>{devices}</b>\n> ♾ Трафик: безлимит"),
        "en": ("📱 <b>My subscription</b>\n\n> 📦 Plan: <b>{plan}</b>\n> 📱 Valid until: <b>{expires}</b> ({days} {dd} left)\n"
               "> 📱 Devices: <b>{devices}</b>\n> ♾ Traffic: unlimited"),
    },
    "my_expired": {"ru": "📱 <b>Моя подписка</b>\n\n> ⛔ Подписка истекла {expires}.\n> 🔑 Ключ и настройки сохранятся - просто продлите доступ.",
                   "en": "📱 <b>My subscription</b>\n\n> ⛔ Subscription expired on {expires}.\n> 🔑 Your key and settings are kept — just renew."},
    "my_none": {"ru": "📱 <b>Моя подписка</b>\n\n> ⛔ Активной подписки нет.\n> Выберите тариф - и ключ появится здесь.",
                "en": "📱 <b>My subscription</b>\n\n> ⛔ No active subscription.\n> Choose a plan — your key will appear here."},
}


def t(lang: str, key: str, **kw) -> str:
    base = T[key]["ru" if lang not in T[key] else lang]
    kw.setdefault("BRAND", BRAND)
    kw.setdefault("SUPPORT_CONTACT", SUPPORT_CONTACT)
    kw.setdefault("SUPPORT_HOURS", SUPPORT_HOURS)
    kw.setdefault("DEVICES_DEFAULT", DEVICES_DEFAULT)
    return base.format(**kw)


# ── админские тексты (только RU) ──
SUPPORT_ADMIN_NEW = "✉️ <b>Сообщение в поддержку</b>\nот: {who} · ID <code>{uid}</code> · язык: {lang}"
ADMIN_REPLY_PROMPT = "✍️ Напишите ответ пользователю <code>{uid}</code> одним сообщением.\n/cancel — отмена."
ADMIN_REPLY_SENT = "✅ Ответ отправлен."
ADMIN_TEXT_HINT = ("⚙️ Команды админа: /admin, /orders, /users, /stats, /refcontest, /grant, /broadcast, /ban, /unban, /addadmin.\n"
                   "Чтобы ответить пользователю — кнопка «✉️ Ответить» под его сообщением.")
USER_SUPPORT_PREFIX = f"🎧 <b>Поддержка {BRAND}</b>\n\n"
DEVICE_ADDON_TITLE = f"+1 устройство ({DEVICE_ADDON_PRICE} ₽)"

ADMIN_HELP = (
    "🛠 <b>Админ-панель</b>\n\n"
    "Команды:\n"
    "/orders — заказы, ждущие обработки\n"
    "/delorder &lt;id&gt; — удалить заказ без ключа\n"
    "/post — опубликовать сообщение в канал (отправьте его боту)\n"
    "/postready — готовые посты для канала одной кнопкой\n"
    "/statuspost — опубликовать «Статус сервера» сейчас · /statuspreview — только показать текст\n"
    "/promo &lt;код&gt; &lt;дней&gt; [лимит] [срок_дней] — создать промокод (бонусные дни к подписке)\n"
    "/promos — список промокодов · /promodel &lt;код&gt; · /promoon &lt;код&gt;\n"
    "/channel — проверить подключение канала\n"
    "/stats — статистика\n"
    "/users — последние пользователи\n"
    "/refcontest start|status|top|finish — 11-дневный конкурс рефералов и призы\n"
    "/grant &lt;user_id&gt; &lt;plan&gt; — выдать доступ вручную (тест/подарок)\n"
    "/paytest [тариф] — тестовый платёж RollyPay (sandbox, без денег)\n"
    "/revoke &lt;user_id&gt; — отключить доступ (удалить из панели, погасить подписки)\n"
    "/broadcast — рассылка всем пользователям\n"
    "/ban &lt;user_id&gt; · /unban &lt;user_id&gt;\n"
    "/cancel — отменить текущее действие\n\n"
    "Тарифы: " + ", ".join(f"<code>{p.id}</code>" for p in PLANS) +
    f", <code>{DEVICE_ADDON_ID}</code> — +1 устройство"
)

ASK_KEY = (
    "🤖 <b>Автовыдача через Remnawave</b>\n\n"
    "Бот автоматически создаёт или обновляет пользователя и отправляет клиенту subscription-ссылку.\n"
    "Ручной ввод ключей отключён. Если панель недоступна, настройте API и повторите автовыдачу."
)
