# Где живёт бот ZunoVPN (деплой 05.12.2026)

| Что | Где |
|---|---|
| Сервер бота (24/7, бесплатно) | Render, сервис `zunovpn-bot` → https://zunovpn-bot.onrender.com · дашборд: https://dashboard.render.com/web/srv-dc9tcemk1f9s7382s7jg |
| Код | GitHub: https://github.com/azamtggg-web/zunovpn-bot (без секретов; пока публичный — Render не видит приватную копию, пока его GitHub-приложение не подключено к репозиторию; после подключения → делаем приватным) |
| База данных | Hugging Face Dataset (приватный): https://huggingface.co/datasets/Azik522/zunovpn-data — файл `vpnbot.db`, синхронизация каждые 20 с при изменениях |
| Секреты | Переменные окружения в Render (BOT_TOKEN и т.д.); локально — `.env` (RENDER_API_KEY, GITHUB_TOKEN — только для деплоя, в Render не передаются) |

## Как обновить код на сервере
1. Внести правки в файлах `/home/user/vpn_bot/*.py`, проверить `python3 -m py_compile`.
2. Скопировать изменённые файлы в `/tmp/ghpush/` (клон репозитория), `git commit`, `git push origin main`.
3. Запустить `python3 render_deploy.py <RENDER_API_KEY из .env>` — обновит переменные и перезапустит сервис (1–2 мин).

## Как посмотреть, жив ли бот
- `curl https://zunovpn-bot.onrender.com/health` → `ok`
- Логи: Render → сервис → Logs (строки `heartbeat: ok` раз в минуту = бот работает).

## VPN-сервер (Aeza, Швеция, 05.12.2026)
| Что | Где |
|---|---|
| Сервер | 45.15.144.211 (Ubuntu 24.04, KVM, 1 vCPU / 3.8 ГБ / 10 ГБ, Stockholm). SSH только по ключу `zunovpn_server_key` (пароль root отключён), ufw: 22, 443, 8443 |
| Панель Marzban | https://45.15.144.211.sslip.io:8443/dashboard/ — логин `zuno`, пароль в `.env` (MARZBAN_PASS) и на сервере `/root/.zuno_panel_admin`. Сертификат Let's Encrypt (sslip.io), автообновление — certbot timer + deploy hook (перезапуск Marzban) |
| VPN-протокол | VLESS + Reality (self-steal), порт 443, SNI `45.15.144.211.sslip.io` (свой домен), `dest=127.0.0.1:8444` → nginx-заглушка с тем же LE-сертификатом (**RSA**, Reality не работает с ECDSA), flow `xtls-rprx-vision`; xray 26.11.9 через обёртку `/var/lib/marzban/bin/xray` |
| Конфиг xray | `/var/lib/marzban/xray_config.json` (в контейнере Marzban хранит свою копию в БД; при правке — `docker compose down && up -d` в /opt/marzban; `restart` не перечитывает .env) |
| Ключ клиента | ссылка подписки `https://45.15.144.211.sslip.io:8443/sub/<token>`; пользователь панели `zuno-<telegram_id>`; срок = сроку подписки в боте |
| Управление | `cd /opt/marzban && docker compose {down,up -d,restart,logs -f}`; CLI: `docker exec -it marzban-marzban-1 marzban-cli ...` |
| Скрипты | `srv.py` (SSH-команды), `marzban.py` (API панели), `render_deploy.py` (деплой бота) |

### Камуфляж Reality (self-steal) — 05.12.2026

- SNI = `45.15.144.211.sslip.io`, Reality «крадёт» локальный nginx `127.0.0.1:8444` (сайт-заглушка ZunoVPN, `/var/www/zuno`, конфиг `/etc/nginx/sites-available/zuno`).
- Сертификат Let's Encrypt **RSA-2048** (`certbot certonly --standalone --key-type rsa --rsa-key-size 2048 -d 45.15.144.211.sslip.io`), файлы копируются хуком `/etc/letsencrypt/renewal-hooks/deploy/marzban.sh` в `/var/lib/marzban/certs/` (он же перезапускает контейнер и `systemctl reload nginx`).
- Проверка камуфляжа: `curl -s --resolve 45.15.144.211.sslip.io:443:45.15.144.211 https://45.15.144.211.sslip.io/` → страница ZunoVPN, сертификат валиден.
- Проверка Reality-клиента: access.log `/var/lib/marzban/access.log` (записи `accepted ... [VLESS Reality >> DIRECT] email: N.zuno-<uid>`), ошибки ядра — `/var/lib/marzban/error.log`.
- Почему так: оператор Мегафон резал «чужой» SNI (www.microsoft.com на нашем IP); при self-steal SNI и сертификат свои, фильтрации по несоответствию нет.
- Пользователи панели: flow `xtls-rprx-vision` задаётся через API `proxies: {"vless": {"flow": "xtls-rprx-vision"}}` (бот делает это автоматически при выдаче ключа).

## Безопасность (сделано 05.12.2026)

**Бот (код)**
- `guard.py` — outer-middleware: только личные чаты (группы/каналы игнорируются, бот из них выходит сам), антиспам 4 события/с и 30/мин на пользователя, тексты длиннее 1500 символов отбрасываются.
- Поддержка — внутри бота: любое сообщение пользователя копируется админам, админ отвечает кнопкой «✉️ Ответить» (`/cancel` — отмена). Публичный ник поддержки нигде не показывается (`SUPPORT_CONTACT` не используется).
- Все админские команды/кнопки проверяют `ADMIN_IDS`; разбор callback-данных безопасен (`_int`), HTML экранируется.
- Вебхук RollyPay: всегда проверяется HMAC (`compare_digest`), при выключенном RollyPay отвечает 404; `/health` отдаёт только `ok`.
- `BOOTSTRAP_ADMIN=0` — первый нажавший «/start» админом не станет.
- Токен панели Marzban кэшируется на 1 ч, при 401 — один перелогин.

**Render / GitHub / Hugging Face**
- GitHub-репозиторий: issues/wiki/projects выключены; приватность — после того как Render получит доступ (см. «Что остаётся на владельце»). В истории нет `.env`, БД и секретов (проверено grep по `git log -p`).
- HF-датасеты `zunovpn-data` (БД) и `zunovpn-bot-code` (устаревшая копия кода) — приватные.
- Секреты — только в env Render и локальном `.env` (в git не попадает, копирование в репо — по явному списку файлов).

**VPN-сервер (Aeza)**
- SSH: только ключ (`zunovpn_server_key`), пароль root отключён; `MaxAuthTries 3`, без X11/agent/tcp-forwarding; ufw `limit 22/tcp` + fail2ban (3 попытки → бан 1 ч).
- ufw: открыты только 22 (limit), 443 (Reality), 8443 (панель). Панель Marzban слушает `127.0.0.1:8445`, наружу — только nginx (TLS, `server: nginx`, `/docs`, `/redoc`, `/openapi.json` → 404, лимиты: логин 10/мин, API 120/мин, подписки 30/мин с IP; перебор → 429).
- `JWT_SECRET_KEY` панели пересоздан; пароль админа панели — 24 случайных символа.
- Автообновления безопасности Ubuntu (unattended-upgrades), без авто-перезагрузки.
- Ежедневный бэкап 03:30 UTC: `/var/backups/zuno/backup-<дата>.tar.gz` (БД Marzban, .env, xray_config, сертификаты, конфиги nginx/sshd/fail2ban, authorized_keys), хранится 14 дней, права 600.
- Камуфляж Reality: свой домен `45.15.144.211.sslip.io` + RSA-сертификат + nginx-заглушка ZunoVPN (см. выше).
- Имя профиля в приложении — «ZunoVPN» (без ID и «Marz»).

**Что остаётся на владельце**
- Revoke токена бота в @BotFather (токен ранее пересылался в чате) → новый токен в Render env `BOT_TOKEN` и в `.env`.
- GitHub → Settings → Applications → Render (GitHub App) → Configure → отметить `zunovpn-bot` → Save. После этого репозиторий можно сделать приватным (иначе Render не может его скачать — проверено: деплой падает с 404).
- Hugging Face → Settings → Profile → убрать настоящее имя в поле Name.
- @BotFather → @ZunooVPN_bot → Bot Settings → Allow Groups → Turn groups off (бот и так выходит из групп сам).

## Юридические документы (сделано 06.12.2026)

- Источник текстов — `legal.py` (оферта + политика конфиденциальности, RU/EN, редакция `LEGAL_VERSION`, дата `EFFECTIVE_DATE`). Плейсхолдеры `{brand} {operator} {bot} {email} {url} {date} {version}` заполняются из `config.py` (`LEGAL_OPERATOR` — по умолчанию бренд, `LEGAL_BOT`, `LEGAL_EMAIL`, `PUBLIC_URL`).
- Публикация: веб-страницы `https://zunovpn-bot.onrender.com/legal/offer` и `/legal/privacy` (переключение языка `?lang=en`), индекс `/legal`; в боте — кнопки «📄 Оферта» / «🔒 Конфиденциальность» (главное меню, команды `/offer`, `/privacy`) — текст приходит частями в чат + кнопка «Открыть в браузере».
- Принятие условий: при `/start` (один раз на редакцию) экран «Документы» → «✅ Принять и продолжить»; факт фиксируется в БД (`users.consent_at`, `users.doc_version`). На экране тарифа и у кнопки оплаты — пометка и ссылка на оферту (акцепт при оплате).
- Тексты нейтральны (без обещаний «доступа к заблокированному»), услуга описана как «защищённое сетевое соединение»; возврат — отдельный раздел оферты.
- При изменении текстов поднять `LEGAL_VERSION` (env Render + локально) — пользователи снова увидят экран принятия.
- Это шаблоны, а не юридическая консультация. Для полной формы по 152-ФЗ владелец при желании указывает реквизиты (ИП/самозанятый) в `LEGAL_OPERATOR`/`LEGAL_EMAIL` и подаёт уведомление в Роскомнадзор как оператор ПДн.

## Сброс тестовых ключей (06.12.2026)

- Команда админа `/wipe` (с подтверждением) или служебный `POST https://zunovpn-bot.onrender.com/admin/wipe` с заголовком `X-Admin-Secret: <ADMIN_API_SECRET из .env>`: удаляет всех пользователей панели Marzban (`zuno-<uid>`), все подписки и заказы в статусах «выдан/отклонён». Пользователи бота и заказы «ожидает оплаты» остаются.
- 06.12.2026 выполнен сброс: удалено 4 подписки, 8 заказов, 3 пользователя панели (ключи `zuno-7323376210`, `zuno-8621883705`, `zuno-170…653`). Остался только заказ №7 «ожидает оплаты».
- Секрет `ADMIN_API_SECRET` хранится в `.env` и в env Render; при смене — `PUT /v1/services/{id}/env-vars/ADMIN_API_SECRET` + деплой.
