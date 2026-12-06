# -*- coding: utf-8 -*-
"""Юридические документы сервиса: публичная оферта (договор), политика конфиденциальности (152-ФЗ),
условия возврата. Один источник текста → два формата: сообщения в Telegram (HTML, части ≤ 3500 символов)
и веб-страницы /legal/<doc> на встроенном веб-сервере бота.

Разметка исходника: «# » — заголовок, «## » — раздел, «- » — пункт списка, остальные строки — абзацы.
Плейсхолдеры: {brand} {operator} {bot} {email} {url} {date} {version}.
"""
from html import escape

from config import BRAND, LEGAL_BOT, LEGAL_EMAIL, LEGAL_OPERATOR, LEGAL_VERSION, PUBLIC_URL

EFFECTIVE_DATE = "06.12.2026"

OFFER_RU = """# Публичная оферта сервиса {brand}
Редакция {version} от {date}. Договор возмездного оказания услуг (ст. 437 ГК РФ).

## 1. Общие положения
1.1. Настоящий документ — официальное предложение (публичная оферта) Исполнителя заключить договор возмездного оказания услуг с любым лицом, которое примет его условия (далее — Пользователь). Акцептом признаётся нажатие кнопки «Принять и продолжить» в боте, оформление и (или) оплата заказа, использование ключа доступа. С момента акцепта договор считается заключённым (ст. 438 ГК РФ).
1.2. Исполнитель — сервис {brand} (оператор: {operator}). Связь с Исполнителем — через службу поддержки в Telegram-боте @{bot} (кнопка «🎧 Поддержка»){email_part}.
1.3. Пользователь подтверждает, что достиг 18 лет, обладает полной дееспособностью и действует в личных некоммерческих целях.
1.4. Оферта действует с даты публикации до отзыва. Исполнитель вправе изменять Оферту; новая редакция вступает в силу с момента публикации в боте и на странице {url}/legal/offer и применяется к отношениям сторон, возникшим после её публикации.

## 2. Предмет договора
2.1. Исполнитель предоставляет Пользователю доступ к сервису {brand} — услугам защищённого сетевого соединения (шифрованный канал между устройствами Пользователя и серверами Исполнителя) в объёме выбранного тарифа, а Пользователь оплачивает эти услуги.
2.2. Услуга предоставляется в виде ключа доступа (подписки), который подключается в совместимых приложениях (Hiddify, v2rayNG, v2Box, Streisand и др.) на устройствах Пользователя. Число одновременно подключаемых устройств определяется тарифом.
2.3. Сервис не является программой для ЭВМ, распространяемой по лицензии: приложения Пользователь использует по лицензиям их правообладателей. Исполнитель не предоставляет доступ к каким-либо информационным ресурсам, не размещает и не распространяет контент, не осуществляет рассылок.
2.4. Услуги направлены на обеспечение конфиденциальности и защиты передаваемых данных. Исполнитель не гарантирует доступность отдельных интернет-ресурсов, скорость на конкретном участке сети и бесперебойность работы, если это обусловлено действиями третьих лиц (операторов связи, регуляторов, разработчиков приложений, оборудования Пользователя).

## 3. Тарифы и порядок расчётов
3.1. Стоимость и сроки действия тарифов указываются в боте до оформления заказа. Цены — в рублях РФ.
3.2. Оплата производится в безналичном порядке способами, предложенными при оформлении заказа (платёжный сервис либо реквизиты, указанные в боте). Услуга считается оплаченной с момента зачисления средств Исполнителю (получения подтверждения платёжного сервиса).
3.3. Ключ доступа предоставляется автоматически после подтверждения оплаты и отображается в боте. Срок действия услуги исчисляется с момента предоставления ключа.
3.4. Дополнительные опции (увеличение числа устройств) оплачиваются отдельно согласно прейскуранту; стоимость и срок указываются перед оплатой.

## 4. Порядок оказания услуг
4.1. Для получения услуги Пользователь регистрируется в боте (идентификатор Telegram), принимает условия Оферты и Политики конфиденциальности, оплачивает заказ. Исполнитель формирует ключ доступа с учётом тарифа.
4.2. Услуга считается оказанной надлежащим образом с момента предоставления работоспособного ключа доступа в соответствии с тарифом. Претензии к качеству направляются через поддержку в боте в течение срока действия ключа.
4.3. Технические требования: совместимое приложение и устройство, подключение к сети Интернет. Инструкция по подключению — в боте (кнопка «🔁 Подключиться»).
4.4. Напоминания об окончании срока действия и иные служебные сообщения направляются в боте.

## 5. Возврат денежных средств
5.1. До момента предоставления ключа доступа Пользователь вправе отказаться от услуги; уплаченные средства возвращаются в полном объёме.
5.2. После предоставления ключа возврат производится, если услуга не была фактически оказана (ключ не работал по причинам на стороне Исполнителя, что подтверждено поддержкой), — в полном объёме; в остальных случаях — на условиях законодательства РФ, в том числе ст. 32 Закона РФ «О защите прав потребителей».
5.3. Заявление о возврате направляется через поддержку в боте с указанием идентификатора Пользователя и способа оплаты. Возврат производится тем же способом, которым была произведена оплата, в срок до 10 календарных дней с момента получения заявления и подтверждения основания.
5.4. При отказе от услуги после начала её оказания возврат осуществляется за вычетом фактически понесённых Исполнителем расходов, связанных с исполнением договора.
5.5. Средства возвращаются только лицу, оплатившему услугу. Исполнитель не несёт ответственности за сроки зачисления средств банком или платёжным сервисом Пользователя.

## 6. Права и обязанности Пользователя
6.1. Использовать сервис исключительно в личных некоммерческих целях и в соответствии с законодательством государства, на территории которого Пользователь находится.
6.2. Не использовать сервис для нарушения законодательства или прав третьих лиц, в том числе для: противоправного оборота товаров и информации, мошенничества, распространения запрещённого контента (включая любой контент с участием несовершеннолетних), атак на информационные системы (несанкционированный доступ, DDoS, сканирование, фишинг), рассылки нежелательных сообщений (спам), вмешательства в работу сетей и сервисов третьих лиц.
6.3. Не передавать ключ доступа третьим лицам (кроме использования на собственных устройствах в пределах тарифа) и не распространять его.
6.4. Соблюдать инструкции поддержки и своевременно сообщать о проблемах с работой сервиса.
6.5. Пользователь несёт ответственность за все действия, совершённые с использованием его ключа доступа.

## 7. Права и обязанности Исполнителя
7.1. Предоставить услугу в соответствии с тарифом и поддерживать работоспособность сервиса, за исключением плановых работ и обстоятельств, указанных в п. 2.4.
7.2. Оказывать поддержку в часы, указанные в боте.
7.3. При нарушении Пользователем раздела 6 Исполнитель вправе приостановить оказание услуг или отказаться от договора, уведомив Пользователя через бота.
7.4. Исполнитель не читает и не сохраняет содержание трафика Пользователя; обрабатывает только технические данные в объёме, указанном в Политике конфиденциальности.
7.5. Исполнитель вправе привлекать третьих лиц (хостинг-провайдеров, платёжные сервисы) для исполнения договора.

## 8. Интеллектуальные права
8.1. Материалы бота, наименование и оформление сервиса принадлежат Исполнителю; копирование и распространение без согласия не допускаются.

## 9. Ответственность сторон
9.1. За неисполнение обязательств стороны несут ответственность в соответствии с законодательством РФ.
9.2. Исполнитель не несёт ответственность за невозможность использования сервиса по причинам, зависящим от операторов связи, регуляторов, разработчиков сторонних приложений, устройств Пользователя, а также за действия Пользователя, нарушающие закон или условия Оферты.
9.3. Совокупная ответственность Исполнителя ограничена суммой, фактически уплаченной Пользователем за период, в котором возникло нарушение. Ничто в Оферте не ограничивает права потребителя, предусмотренные законом.

## 10. Обстоятельства непреодолимой силы
10.1. Стороны освобождаются от ответственности за неисполнение обязательств, вызванное обстоятельствами непреодолимой силы (стихийные бедствия, военные действия, акты государственных органов, аварийы сетей связи и т. п.), при условии уведомления другой стороны.

## 11. Срок действия и расторжение
11.1. Договор действует с момента акцепта до полного исполнения сторонами обязательств либо до расторжения.
11.2. Пользователь вправе отказаться от договора в любое время в порядке раздела 5. Исполнитель вправе отказаться от договора в случаях раздела 7.3.

## 12. Порядок разрешения споров
12.1. Досудебный (претензионный) порядок: претензия направляется через поддержку в боте; срок ответа — до 10 рабочих дней.
12.2. При недостижении согласия спор передаётся в суд в соответствии с законодательством РФ (для потребителей — по правилам подсудности, установленным законом).

## 13. Прочие условия
13.1. Оферта опубликована по адресу {url}/legal/offer и в боте (кнопка «📄 Оферта»).
13.2. Недействительность отдельного пункта не влечёт недействительности остальных пунктов и Оферты в целом.
13.3. Пользователь ознакомлен и согласен с Политикой конфиденциальности ({url}/legal/privacy).
13.4. Контакты: Telegram-бот @{bot}, раздел «🎧 Поддержка»."""

PRIVACY_RU = """# Политика обработки персональных данных сервиса {brand}
Редакция {version} от {date}. Разработана в соответствии с Федеральным законом от 27.07.2006 № 152-ФЗ «О персональных данных».

## 1. Общие положения
1.1. Политика определяет порядок обработки персональных данных (далее — ПДн) и меры по обеспечению их безопасности, реализуемые Оператором.
1.2. Оператор — сервис {brand} ({operator}). Контакт: поддержка в Telegram-боте @{bot}{email_part}.
1.3. Политика опубликована по адресу {url}/legal/privacy и в боте (кнопка «🔒 Конфиденциальность»).
1.4. Используя бот и сервис, Пользователь свободно, своей волей и в своём интересе даёт согласие на обработку ПДн на условиях Политики (ст. 6, 9 152-ФЗ). Согласие может быть отозвано запросом через поддержку; отзыв влечёт прекращение обслуживания и удаление ПДн, за исключением случаев, когда обработка требуется законом (например, для исполнения обязанностей по уплате налогов и ведению учёта).

## 2. Какие данные обрабатываются
2.1. Данные профиля Telegram, доступные боту: идентификатор (Telegram ID), имя пользователя (username), отображаемое имя, язык интерфейса.
2.2. Данные заказов: номер и сумма заказа, тариф, дата и статус оплаты, идентификатор платежа в платёжном сервисе. Номера карт и банковские реквизиты Пользователя Оператором не хранятся — платежи проводятся платёжным сервисом на его стороне.
2.3. Данные оказания услуги: идентификатор ключа доступа, срок действия, количество устройств; технические данные соединений с серверами сервиса — IP-адрес устройства, даты и время подключений, объём переданного трафика, версия клиентского приложения. Содержание трафика Пользователя не записывается, не анализируется и не передаётся третьим лицам.
2.4. Переписка со службой поддержки в боте.

## 3. Цели обработки
- заключение и исполнение договора: создание ключа доступа, продление, расчёты;
- информирование о статусе заказов, напоминания об окончании срока действия;
- поддержка Пользователей, рассмотрение претензий и запросов;
- исполнение обязанностей, предусмотренных законодательством (учёт, ответы на запросы уполномоченных органов).

## 4. Правовые основания обработки
- согласие Пользователя (п. 1 ч. 1 ст. 6, ст. 9 152-ФЗ);
- исполнение договора, стороной которого является Пользователь (п. 5 ч. 1 ст. 6 152-ФЗ);
- исполнение обязанностей Оператора, предусмотренных законом (п. 2 ч. 1 ст. 6 152-ФЗ).

## 5. Порядок обработки, хранения и защиты
5.1. Обработка ведётся с использованием средств автоматизации. Базы данных размещаются на защищённых серверах Оператора и провайдеров облачной инфраструктуры (Европейский союз, США, Швеция); при передаче данных используется шифрование (TLS), доступ имеют только уполномоченные лица Оператора.
5.2. В связи с размещением инфраструктуры за пределами Российской Федерации ПДн могут передаваться трансгранично; Оператор обеспечивает их конфиденциальность и защиту при такой передаче в соответствии со ст. 12 152-ФЗ.
5.3. Сроки хранения: данные заказов — 5 лет; данные оказания услуги — в течение срока действия ключа доступа плюс 12 месяцев; переписка — 12 месяцев; данные профиля Telegram — до отзыва согласия или удаления учётной записи. По истечении сроков данные удаляются или обезличиваются.
5.4. Оператор принимает необходимые организационные и технические меры для защиты ПДн от неправомерного или случайного доступа, уничтожения, изменения, блокирования, копирования, распространения (ст. 19 152-ФЗ).

## 6. Передача данных третьим лицам
6.1. Платёжный сервис — в объёме, необходимом для проведения платежа и возврата средств.
6.2. Провайдеры инфраструктуры (хостинг, облачные хранилища, мессенджер Telegram) — в объёме, необходимом для работы сервиса, при условии обеспечения конфиденциальности.
6.3. Государственные органы — по мотивированным запросам в случаях, предусмотренных законом.
6.4. Оператор не продаёт ПДн и не передаёт их третьим лицам в рекламных целях.

## 7. Права Пользователя
- получать сведения об обработке своих ПДн и их копию;
- требовать уточнения, блокирования или удаления ПДн;
- отозвать согласие на обработку;
- обжаловать действия Оператора в уполномоченный орган по защите прав субъектов ПДн или в судебном порядке.
Запросы направляются через поддержку в боте; срок ответа — 10 рабочих дней с момента получения запроса.

## 8. Cookies и аналогичные технологии
Бот и веб-страницы документов не используют cookies, не собирают данные о посещениях и не содержат сторонних счётчиков.

## 9. Изменение Политики
Актуальная редакция всегда доступна по адресу, указанному в п. 1.3, и в боте. При существенных изменениях Пользователь уведомляется через бота."""

OFFER_EN = """# {brand} Terms of Service (Public Offer)
Version {version}, effective {date}. A paid services agreement.

## 1. General
1.1. This document is an official offer of the Provider to conclude a paid services agreement with anyone who accepts its terms (the "User"). Acceptance means: tapping "Accept and continue" in the bot, placing and/or paying for an order, or using an access key. From the moment of acceptance the agreement is concluded.
1.2. Provider — the {brand} service (operator: {operator}). Contact: support inside Telegram bot @{bot}{email_part}.
1.3. The User confirms they are 18 or older, legally capable and acting for personal, non-commercial purposes.
1.4. The Provider may amend these Terms; the new version takes effect once published in the bot and at {url}/legal/offer.

## 2. Subject
2.1. The Provider grants the User access to the {brand} service — secure encrypted network connections between the User's devices and the Provider's servers — within the chosen plan; the User pays for the service.
2.2. The service is delivered as an access key (subscription) used in compatible client apps (Hiddify, v2rayNG, v2Box, Streisand etc.) on the User's devices. The number of simultaneous devices is defined by the plan.
2.3. The service is not licensed software; client apps are used under their own licenses. The Provider does not provide access to any particular content or resources and does not distribute content.
2.4. The services aim at confidentiality and protection of transmitted data. The Provider does not guarantee availability of particular websites, speed on a given network segment or uninterrupted operation where caused by third parties (carriers, regulators, app developers, the User's equipment).

## 3. Plans and payment
3.1. Prices and terms are shown in the bot before checkout. Prices are in Russian rubles.
3.2. Payment is made by the methods offered at checkout (payment service or details shown in the bot). The service is considered paid once the funds are received by the Provider.
3.3. The access key is provided automatically after payment confirmation and shown in the bot. The service term starts when the key is provided.
3.4. Add-ons (extra devices) are paid separately as shown before payment.

## 4. Service delivery
4.1. To receive the service the User registers in the bot, accepts these Terms and the Privacy Policy and pays for the order.
4.2. The service is deemed properly rendered once a working key is provided according to the plan. Quality claims are submitted via bot support during the key's validity period.
4.3. Requirements: a compatible app and device, Internet access. Setup instructions are in the bot ("🔁 Connect").

## 5. Refunds
5.1. Before the key is provided the User may cancel; the full amount is refunded.
5.2. After the key is provided, a full refund is made if the service was not actually rendered (the key did not work for reasons on the Provider's side, confirmed by support); otherwise refunds follow applicable law.
5.3. Refund requests are submitted via bot support with the user ID and payment method. Refunds are made to the original payment method within 10 calendar days after the request and the ground are confirmed.
5.4. If the User cancels after the service has started, the refund is made minus the Provider's actual expenses.
5.5. Funds are returned only to the person who paid. The Provider is not responsible for the crediting times of the User's bank or payment service.

## 6. User obligations
6.1. Use the service only for personal, non-commercial purposes and in compliance with the laws of the User's country.
6.2. Do not use the service to break the law or infringe third-party rights, including: unlawful trade, fraud, distribution of prohibited content (including any content involving minors), attacks on information systems (unauthorized access, DDoS, scanning, phishing), spam, interference with third-party networks and services.
6.3. Do not share or distribute the access key (except on the User's own devices within the plan).
6.4. Follow support instructions and report service problems promptly.
6.5. The User is responsible for all actions performed with their access key.

## 7. Provider rights and obligations
7.1. Provide the service according to the plan and maintain its operation, except scheduled maintenance and circumstances in clause 2.4.
7.2. Provide support during the hours stated in the bot.
7.3. If the User breaches section 6, the Provider may suspend the service or terminate the agreement, notifying the User via the bot.
7.4. The Provider does not read or store the content of the User's traffic; only technical data described in the Privacy Policy is processed.
7.5. The Provider may engage third parties (hosting providers, payment services) to perform the agreement.

## 8. Intellectual property
Materials of the bot, the service name and design belong to the Provider; copying and distribution without consent are not allowed.

## 9. Liability
9.1. The parties are liable in accordance with applicable law.
9.2. The Provider is not liable for inability to use the service caused by carriers, regulators, third-party app developers, the User's devices, or the User's unlawful actions.
9.3. The Provider's aggregate liability is limited to the amounts actually paid by the User for the period in which the breach occurred. Nothing here limits consumer rights granted by law.

## 10. Force majeure
The parties are not liable for non-performance caused by force majeure (natural disasters, military actions, acts of state authorities, network failures etc.), provided the other party is notified.

## 11. Term and termination
The agreement is effective from acceptance until full performance or termination. The User may terminate at any time under section 5; the Provider may terminate under clause 7.3.

## 12. Disputes
12.1. A claim is submitted via bot support; the response time is up to 10 business days.
12.2. If no agreement is reached, the dispute is brought to court under applicable law.

## 13. Miscellaneous
13.1. These Terms are published at {url}/legal/offer and in the bot ("📄 Terms").
13.2. Invalidity of a clause does not affect the validity of the remaining clauses.
13.3. The User has read and agrees to the Privacy Policy ({url}/legal/privacy).
13.4. Contacts: Telegram bot @{bot}, "🎧 Support" section."""

PRIVACY_EN = """# {brand} Privacy Policy
Version {version}, effective {date}.

## 1. General
1.1. This Policy describes how the Operator processes personal data and protects it.
1.2. Operator — the {brand} service ({operator}). Contact: support inside Telegram bot @{bot}{email_part}.
1.3. The Policy is published at {url}/legal/privacy and in the bot ("🔒 Privacy").
1.4. By using the bot and the service the User freely gives consent to the processing of personal data under this Policy. Consent may be withdrawn via support; withdrawal ends the service and leads to deletion of the data, except where retention is required by law (e.g. tax and accounting).

## 2. Data processed
2.1. Telegram profile data available to the bot: Telegram ID, username, display name, interface language.
2.2. Order data: order number and amount, plan, payment date and status, payment service transaction ID. Card numbers and bank details are not stored by the Operator — payments are processed by the payment service.
2.3. Service data: access key identifier, validity period, number of devices; technical connection data — device IP address, connection dates and times, traffic volume, client app version. The content of the User's traffic is not recorded, analysed or disclosed.
2.4. Correspondence with support in the bot.

## 3. Purposes
- concluding and performing the agreement: key creation, renewal, settlements;
- order status notifications and expiry reminders;
- user support, claims and requests;
- compliance with legal obligations (accounting, responses to competent authorities).

## 4. Legal grounds
- the User's consent;
- performance of a contract to which the User is a party;
- compliance with the Operator's legal obligations.

## 5. Processing, storage and security
5.1. Data is processed with automation tools and stored on secured servers of the Operator and cloud infrastructure providers (European Union, USA, Sweden); data in transit is encrypted (TLS); access is limited to authorised persons.
5.2. As the infrastructure is located outside the Russian Federation, data may be transferred across borders; the Operator ensures its confidentiality and protection in such transfers.
5.3. Retention: order data — 5 years; service data — key validity period plus 12 months; support correspondence — 12 months; Telegram profile data — until consent is withdrawn. Afterwards data is deleted or anonymised.
5.4. The Operator applies organisational and technical measures to protect personal data from unlawful or accidental access, destruction, alteration, blocking, copying or distribution.

## 6. Third parties
6.1. Payment service — to the extent necessary to process payments and refunds.
6.2. Infrastructure providers (hosting, cloud storage, Telegram messenger) — to the extent necessary to run the service, under confidentiality.
6.3. State authorities — upon lawful motivated requests.
6.4. The Operator does not sell personal data or share it for advertising.

## 7. User rights
- obtain information about the processing of their data and a copy of it;
- request rectification, blocking or deletion;
- withdraw consent;
- lodge a complaint with a data protection authority or a court.
Requests are submitted via bot support; the response time is 10 business days.

## 8. Cookies
Neither the bot nor the document web pages use cookies, visit analytics or third-party trackers.

## 9. Changes
The current version is always available at the address in clause 1.3 and in the bot; material changes are announced via the bot."""

DOCS = {
    "offer": {"ru": OFFER_RU, "en": OFFER_EN, "title": {"ru": "Публичная оферта", "en": "Terms of Service (Offer)"}},
    "privacy": {"ru": PRIVACY_RU, "en": PRIVACY_EN, "title": {"ru": "Политика конфиденциальности", "en": "Privacy Policy"}},
}


def _fill(text: str, lang: str) -> str:
    email_part = ""
    if LEGAL_EMAIL:
        email_part = (f", e-mail: {LEGAL_EMAIL}" if lang == "ru" else f", email: {LEGAL_EMAIL}")
    return (text.replace("{brand}", BRAND).replace("{operator}", LEGAL_OPERATOR).replace("{bot}", LEGAL_BOT)
            .replace("{email_part}", email_part).replace("{url}", PUBLIC_URL.rstrip("/"))
            .replace("{date}", EFFECTIVE_DATE).replace("{version}", LEGAL_VERSION))


def doc_url(doc: str) -> str:
    return f"{PUBLIC_URL.rstrip('/')}/legal/{doc}"


def _blocks(text: str) -> list[tuple[str, str]]:
    """[(kind, line)]: 'h1' | 'h2' | 'li' | 'p'."""
    out = []
    for raw in text.strip().splitlines():
        line = raw.rstrip()
        if not line:
            continue
        if line.startswith("# "):
            out.append(("h1", line[2:].strip()))
        elif line.startswith("## "):
            out.append(("h2", line[3:].strip()))
        elif line.startswith("- "):
            out.append(("li", line[2:].strip()))
        else:
            out.append(("p", line))
    return out


def telegram_parts(doc: str, lang: str, limit: int = 3500) -> list[str]:
    """Документ частями для Telegram (HTML). Каждая часть ≤ limit символов."""
    blocks = _blocks(_fill(DOCS[doc][lang if lang in DOCS[doc] else "ru"], lang))
    parts, cur = [], ""
    for kind, text in blocks:
        safe = escape(text)
        piece = {"h1": f"<b>{safe}</b>", "h2": f"\n<b>{safe}</b>", "li": f"• {safe}", "p": safe}[kind]
        piece += "\n"
        if len(cur) + len(piece) > limit and cur:
            parts.append(cur.rstrip())
            cur = piece
        else:
            cur += piece + ("" if kind in ("h1", "h2") else "")
    if cur.strip():
        parts.append(cur.rstrip())
    return parts


def html_page(doc: str, lang: str) -> str:
    """Автономная HTML-страница документа (без внешних ресурсов)."""
    d = DOCS[doc]
    body = []
    for kind, text in _blocks(_fill(d[lang if lang in d else "ru"], lang)):
        safe = escape(text)
        body.append({"h1": f"<h1>{safe}</h1>", "h2": f"<h2>{safe}</h2>",
                     "li": f"<li>{safe}</li>", "p": f"<p>{safe}</p>"}[kind])
    # списки: подряд идущие <li> оборачиваем в <ul>
    html = ""
    in_ul = False
    for b in body:
        if b.startswith("<li>"):
            if not in_ul:
                html += "<ul>"; in_ul = True
            html += b
            continue
        if in_ul:
            html += "</ul>"; in_ul = False
        html += b
    if in_ul:
        html += "</ul>"
    title = escape(d["title"][lang if lang in d["title"] else "ru"])
    other = "en" if lang == "ru" else "ru"
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} — {escape(BRAND)}</title><meta name="robots" content="index,follow">
<style>body{{margin:0;background:#f6f6fa;color:#1b1b2f;font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif;line-height:1.55}}
main{{max-width:760px;margin:0 auto;padding:32px 20px 64px}}h1{{font-size:26px;margin:0 0 6px}}h2{{font-size:19px;margin:28px 0 8px;padding-top:18px;border-top:1px solid #e3e3ee}}
p,li{{font-size:15.5px}}.meta{{color:#6a6a85;font-size:14px;margin-bottom:18px}}.brand{{display:inline-block;font-weight:800;color:#fff;background:#7c5cff;border-radius:8px;padding:2px 10px;margin-bottom:18px}}
a{{color:#5b3df5}}footer{{margin-top:40px;color:#8a8aa3;font-size:13px}}</style></head>
<body><main"><div class="brand">{escape(BRAND)}</div><p class="meta">Редакция {LEGAL_VERSION} · {EFFECTIVE_DATE} · <a href="/legal/{doc}?lang={other}">{'English version' if lang == 'ru' else 'Русская версия'}</a></p>
{html}
<footer>© {escape(BRAND)} · Telegram bot @{escape(LEGAL_BOT)} · <a href="/legal/offer">Offer</a> · <a href="/legal/privacy">Privacy</a> · <a href="/legal">All documents</a></footer>
</main></body></html>"""


def index_page() -> str:
    rows = "".join(f'<li><a href="/legal/{k}"><b>{escape(v["title"]["ru"])}</b> — {escape(v["title"]["en"])}</a></li>' for k, v in DOCS.items())
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Документы — {escape(BRAND)}</title><style>body{{margin:0;background:#f6f6fa;color:#1b1b2f;font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif;line-height:1.55}}
main{{max-width:640px;margin:0 auto;padding:32px 20px}}h1{{font-size:24px}}li{{font-size:16px;margin:10px 0}}.brand{{display:inline-block;font-weight:800;color:#fff;background:#7c5cff;border-radius:8px;padding:2px 10px;margin-bottom:18px}}a{{color:#5b3df5}}</style></head>
<body><main><div class="brand">{escape(BRAND)}</div><h1>Документы сервиса</h1><p>Редакция {LEGAL_VERSION} от {EFFECTIVE_DATE}.</p><ul>{rows}</ul>
<p>Telegram-бот @{escape(LEGAL_BOT)} — раздел «🎧 Поддержка».</p></main></body></html>"""
