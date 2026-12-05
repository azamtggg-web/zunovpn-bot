# Где живёт бот ZunoVPN (деплой 05.12.2026)

| Что | Где |
|---|---|
| Сервер бота (24/7, бесплатно) | Render, сервис `zunovpn-bot` → https://zunovpn-bot.onrender.com · дашборд: https://dashboard.render.com/web/srv-dc9tcemk1f9s7382s7jg |
| Код | GitHub: https://github.com/azamtggg-web/zunovpn-bot (публичный, без секретов) |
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