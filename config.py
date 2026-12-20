# -*- coding: utf-8 -*-
"""Настройки бота. Секреты (токен, ID админов, ключи RollyPay) — в файле .env (см. .env.example)."""
import json
import os
from dataclasses import dataclass
from pathlib import Path

def _load_env_file() -> None:
    """Читает .env рядом с config.py (python-dotenv, если установлен, иначе простой парсер). На Render переменные уже в окружении."""
    env_path = Path(__file__).with_name(".env")
    if not env_path.exists():
        return
    try:
        from dotenv import load_dotenv
        load_dotenv(env_path)
        return
    except ImportError:
        pass
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        os.environ.setdefault(k, v)


_load_env_file()


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _ids(name: str) -> set[int]:
    return {int(x) for x in _env(name).replace(";", ",").split(",") if x.strip().isdigit()}


# ── Telegram ──
BOT_TOKEN = _env("BOT_TOKEN")
ADMIN_IDS = _ids("ADMIN_IDS")                 # вы и ваш друг: "123456789,987654321"
# Первый, кто нажмёт /start при пустом ADMIN_IDS, становится админом (удобно при первом запуске)
BOOTSTRAP_ADMIN = _env("BOOTSTRAP_ADMIN") == "1"
_ADMINS_FILE = Path(__file__).with_name("admins.json")


def load_admins() -> None:
    """Админы, добавленные командой /addadmin или при первом запуске, переживают перезапуск."""
    if _ADMINS_FILE.exists():
        try:
            ADMIN_IDS.update(int(x) for x in json.loads(_ADMINS_FILE.read_text()).get("ids", []))
        except Exception:  # noqa: BLE001
            pass


def add_admin(uid: int) -> None:
    ADMIN_IDS.add(int(uid))
    try:
        _ADMINS_FILE.write_text(json.dumps({"ids": sorted(ADMIN_IDS)}))
    except OSError:
        pass
    try:  # в облаке (Hugging Face) файла admins.json после перезапуска не будет — храним в БД
        import db
        db.add_admin(int(uid))
    except Exception:  # noqa: BLE001
        pass


load_admins()
BOT_USERNAME = _env("BOT_USERNAME").lstrip("@")   # для реферальных ссылок; если пусто — подтянется автоматически

# ── Бренд ──
BRAND = _env("BRAND", "ZunoVPN")
CABINET_URL = _env("CABINET_URL")             # личный кабинет (необязательно; если пусто — кнопки не будет)
SUPPORT_CONTACT = _env("SUPPORT_CONTACT")  # не используется в текстах: поддержка — внутри бота
SUPPORT_HOURS = _env("SUPPORT_HOURS", "10:00–23:00 (МСК)")
DEVICES_DEFAULT = 1                 # fallback tariff/device count is Basic; known Premium plans define 3
DEVICES_MAX = 5                    # максимум устройств для Basic и Premium с доп. слотами
DEVICE_ADDON_PRICE = 49            # фиксированная цена за +1 устройство на Basic/Premium
DEVICE_ADDON_ID = "dev1"                                      # служебный «тариф» для докупки устройства
CURRENCY = "₽"
STARS_PRICE_B30 = int(_env("STARS_PRICE_B30", "59"))
STARS_PRICE_B60 = int(_env("STARS_PRICE_B60", "99"))
STARS_PRICE_B90 = int(_env("STARS_PRICE_B90", "129"))
STARS_PRICE_P30 = int(_env("STARS_PRICE_P30", "99"))
STARS_PRICE_P60 = int(_env("STARS_PRICE_P60", "179"))
STARS_PRICE_P90 = int(_env("STARS_PRICE_P90", "249"))
STARS_DEVICE_ADDON_PRICE = int(_env("STARS_DEVICE_ADDON_PRICE", "39"))
STARS_PRICE_BY_PLAN = {
    "b30": STARS_PRICE_B30, "b60": STARS_PRICE_B60, "b90": STARS_PRICE_B90,
    "p30": STARS_PRICE_P30, "p60": STARS_PRICE_P60, "p90": STARS_PRICE_P90,
}
LANG_DEFAULT = _env("LANG_DEFAULT", "ru")
LANGS = {"ru": "🇷🇺 Русский", "en": "🇬🇧 English"}

# ── RollyPay ──
ROLLY_API_URL = _env("ROLLY_API_URL", "https://rollypay.io")
ROLLY_API_KEY = _env("ROLLY_API_KEY")
ROLLY_SIGNING_SECRET = _env("ROLLY_SIGNING_SECRET")
ROLLY_TEST = _env("ROLLY_TEST") in ("1", "true", "yes")   # 1 = ВСЕ платежи sandbox (только отладка); точечно — /paytest
ROLLY_ENABLED = bool(ROLLY_API_KEY and ROLLY_SIGNING_SECRET)
ROLLY_SUCCESS_URL = _env("ROLLY_SUCCESS_URL") or (f"https://t.me/{BOT_USERNAME}" if BOT_USERNAME else "")   # куда вернуть клиента после оплаты

# Веб-сервер для приёма вебхуков RollyPay (нужен публичный HTTPS — см. README)
WEBHOOK_HOST = _env("WEBHOOK_HOST", "0.0.0.0")
# ── Remnawave API v3 (автовыдача ключей) ──
REMNAWAVE_URL = _env("REMNAWAVE_URL", "https://panel.dhost.cfd").rstrip("/")
REMNAWAVE_API_TOKEN = _env("REMNAWAVE_API_TOKEN")
# Отдельные внутренние сквады: Basic -> basic, Premium -> LTE (обход глушилок).
# UUID не секреты; значения по умолчанию — сквады, настроенные владельцем в Remnawave.
REMNAWAVE_BASIC_SQUAD_UUID = _env(
    "REMNAWAVE_BASIC_SQUAD_UUID", "71da428d-5a19-420a-8741-95e9e8b5c2e4"
)
REMNAWAVE_LTE_SQUAD_UUID = _env(
    "REMNAWAVE_LTE_SQUAD_UUID", "ce7b2ba1-1b84-4fb5-ae11-5110279e111c"
)
# Hysteria2 (UDP) — запасные Premium-каналы в нескольких локациях.
HYSTERIA2_HOST = _env("HYSTERIA2_HOST", "")                   # Нидерланды
HYSTERIA2_PORT = _env("HYSTERIA2_PORT", "443")
HYSTERIA2_SNI = _env("HYSTERIA2_SNI", "")
HYSTERIA2_DE_HOST = _env("HYSTERIA2_DE_HOST", "")             # Германия; пусто — не выдавать ссылку
HYSTERIA2_DE_PORT = _env("HYSTERIA2_DE_PORT", "443")
HYSTERIA2_DE_SNI = _env("HYSTERIA2_DE_SNI", "")

# порт веб-сервера: Render передаёт $PORT, HF Spaces ждёт 7860, локально 8080
WEBHOOK_PORT = int(_env("WEBHOOK_PORT") or os.getenv("PORT") or ("7860" if os.getenv("SPACE_ID") else "8080"))
WEBHOOK_PATH = _env("WEBHOOK_PATH", "/rollypay/webhook")

# ── Ручная оплата (запасной режим, если RollyPay не настроен) ──
PAYMENT_TITLE = _env("PAYMENT_TITLE", "Оплата переводом")
PAYMENT_DETAILS = _env("PAYMENT_DETAILS", "карта 0000 0000 0000 0000, получатель Иван И.И.")

# ── Прочее ──
REMIND_DAYS_BEFORE = int(_env("REMIND_DAYS_BEFORE", "3"))
DISPLAY_TZ = _env("DISPLAY_TZ", "Europe/Moscow")
TRIAL_PLAN_ID = "trial48"            # отдельный ID, не путать с 5-дневным referral grant "trial"
TRIAL_DURATION_HOURS = 48
TRIAL_DATA_LIMIT_GB = 3
TRIAL_DEVICE_LIMIT = 1
TRIAL_REMINDER_AFTER_HOURS = 2
TRIAL_REMINDER_BEFORE_HOURS = 6
REQUIRED_CHANNEL_ID = _env("REQUIRED_CHANNEL_ID")
REQUIRED_CHANNEL_URL = _env("REQUIRED_CHANNEL_URL")
PARTNERS_USERNAME = _env("PARTNERS_USERNAME", "SupporrtZonaVpn").lstrip("@") or "SupporrtZonaVpn"
REFERRAL_BONUS_DAYS = 5   # пригласившему — один раз сразу при первом /start нового пользователя по ссылке
# Приглашённому — +REFERRAL_INVITEE_BONUS_DAYS к первой оплаченной подписке (0 — выключить)
REFERRAL_INVITEE_BONUS_DAYS = int(_env("REFERRAL_INVITEE_BONUS_DAYS", "3"))
REFERRAL_CONTEST_DAYS = 11  # старт 20 декабря, итоги 31 декабря при ручном запуске в то же время
REFERRAL_CONTEST_WINNERS = 3
REFERRAL_CONTEST_PRIZE_DAYS = 90
REFERRAL_CONTEST_PRIZE_PLAN_ID = "p90"  # Premium · 90 days
REFERRAL_CONTEST_PRIZE_DEVICES = 3

# ── Промокоды (бонусные дни к подписке; цена заказа не меняется) ──
PROMO_ENABLED = _env("PROMO_ENABLED", "1") == "1"
PROMO_CODE_MAX_LEN = 24

# ── Автопост «Статус сервера» в канал: день недели (0 = понедельник) и час по DISPLAY_TZ ──
STATUS_WEEKDAY = int(_env("STATUS_WEEKDAY", "0"))
STATUS_HOUR = int(_env("STATUS_HOUR", "12"))
VPN_LOCATION = _env("VPN_LOCATION")          # подпись локации сервера в статусе (пусто — не показывать)


@dataclass(frozen=True)
class Plan:
    id: str
    title: str
    days: int
    price: int
    note: str = ""
    badge: str = ""
    tier: str = ""          # "basic" | "premium" — уровень подписки (лимит трафика и число устройств)
    data_limit_gb: int | None = None   # лимит трафика на весь срок; None — брать из уровня (0 = безлимит)


@dataclass(frozen=True)
class Tier:
    """Уровень подписки: дневной лимит трафика (0 — безлимит), способ его сброса и число устройств."""
    id: str
    emoji: str
    data_limit_gb: int
    reset_strategy: str     # day | no_reset (значения панели)
    devices: int = 3        # сколько устройств входит в этот уровень


# ── Тарифы: меняйте цены/сроки прямо здесь ──
PLANS: list[Plan] = [
    Plan("b30", "Базовая · 30 дней", 30, 69, tier="basic", data_limit_gb=20),
    Plan("b60", "Базовая · 60 дней", 60, 119, tier="basic", data_limit_gb=40),
    Plan("b90", "Базовая · 90 дней", 90, 149, tier="basic", data_limit_gb=60),
    Plan("p30", "Premium · 30 дней", 30, 119, badge="⭐", tier="premium"),
    Plan("p60", "Premium · 60 дней", 60, 209, badge="⭐", tier="premium"),
    Plan("p90", "Premium · 90 дней", 90, 299, badge="⭐", tier="premium"),
]
PLAN_TITLE_EN = {"b30": "Basic · 30 days", "b60": "Basic · 60 days", "b90": "Basic · 90 days",
                 "p30": "Premium · 30 days", "p60": "Premium · 60 days", "p90": "Premium · 90 days"}
PLAN_BY_ID = {p.id: p for p in PLANS}

# ── Уровни подписки: лимит трафика и число устройств (реально выставляются в панели) ──
TIERS = {
    "basic": Tier("basic", "⚡", 0, "no_reset", devices=1),     # лимит задаётся per-план (20 ГБ/мес) · 1 устройство
    "premium": Tier("premium", "⭐", 0, "no_reset", devices=3),  # без ограничений · 3 устройства
}
TIER_BY_PLAN = {p.id: TIERS[p.tier] for p in PLANS if p.tier}


def plan_allows_device_addons(plan_id: str) -> bool:
    """Дополнительные слоты доступны на обоих платных тарифах: Basic и Premium."""
    tier = TIER_BY_PLAN.get(str(plan_id))
    return bool(tier and tier.id in {"basic", "premium"})


def plan_devices(plan_id: str) -> int:
    """Базовый лимит плана: неизвестные/legacy IDs безопасно приводятся к Basic (1)."""
    t = TIER_BY_PLAN.get(plan_id)
    return t.devices if t else TIERS["basic"].devices


def plan_device_limit(plan_id: str, stored_devices: int | None = None) -> int:
    """Нормализованный лимит: Basic 1–5, Premium 3–5; неизвестные/legacy IDs → Basic 1."""
    base = plan_devices(plan_id)
    if not plan_allows_device_addons(plan_id):
        return base
    current = base if stored_devices is None else max(base, int(stored_devices))
    return min(DEVICES_MAX, current)


def plan_data_limit_gb(plan_id: str) -> int:
    """Лимит трафика в ГБ (0 — безлимит); referral grant остаётся Basic, 48h trial получает 3 ГБ."""
    normalized = str(plan_id).strip().lower()
    if normalized == TRIAL_PLAN_ID:
        return TRIAL_DATA_LIMIT_GB
    if normalized == "trial":
        return 20
    p = PLAN_BY_ID.get(plan_id)
    if not p:
        return 0
    if p.data_limit_gb is not None:
        return p.data_limit_gb
    t = TIER_BY_PLAN.get(plan_id)
    return t.data_limit_gb if t else 0
GB = 1024 ** 3

# ── юридические документы (оферта, политика конфиденциальности) ──
PUBLIC_URL = _env("PUBLIC_URL", "https://zunovpn-bot.onrender.com")   # адрес веб-сервера бота (страницы /legal/*)
LEGAL_OPERATOR = _env("LEGAL_OPERATOR", BRAND)                        # кто указан оператором в документах (по умолчанию — бренд)
LEGAL_BOT = _env("LEGAL_BOT", "ZunooVPN_bot").lstrip("@")             # контакт в документах: бот поддержки
LEGAL_EMAIL = _env("LEGAL_EMAIL")                                      # доп. контакт (необязательно)
LEGAL_VERSION = _env("LEGAL_VERSION", "1.0")                           # редакция документов: при изменении текста поднять
REQUIRE_CHANNEL_SUB = _env("REQUIRE_CHANNEL_SUB", "0") == "1"      # legacy global gate disabled; REQUIRED_CHANNEL_ID is used only for trial access
GATE_WITHOUT_SUB = _env("GATE_WITHOUT_SUB", "0") == "1"              # 1 — без активной подписки разделы закрыты (0 — всё открыто)
MENU_LAYOUT = _env("MENU_LAYOUT", "napx")                         # napx (как в референсе) | full (все кнопки в главном меню)
CHANNEL_ID = _env("CHANNEL_ID")                                     # ID канала для автопостов (-100… или @username); пусто = выключено
CHANNEL_LINK = _env("CHANNEL_LINK")                                 # публичная ссылка t.me/… для кнопки в боте
DASHBOARD_PASSWORD = _env("DASHBOARD_PASSWORD")                 # пароль живой панели /dashboard (пусто = выключена)
ADMIN_API_SECRET = _env("ADMIN_API_SECRET")                           # секрет для POST /admin/wipe (служебный HTTP-вызов владельца)
