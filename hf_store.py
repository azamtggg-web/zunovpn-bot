# -*- coding: utf-8 -*-
"""Режим Hugging Face Spaces: база синхронизируется в приватный Dataset-репозиторий,
а самопинг не даёт контейнеру уснуть (Spaces засыпают через 48 ч без входящих запросов)."""
import asyncio
import logging
import os
import sqlite3
import tempfile
from pathlib import Path

log = logging.getLogger("hf")

try:  # настройки из .env нужны сразу: pull() вызывается до импорта config
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

HF_MODE = bool(os.getenv("SPACE_ID"))
DATA_REPO = os.getenv("HF_DATA_REPO", "").strip()
DATA_TOKEN = os.getenv("HF_DATA_TOKEN", "").strip()
DB_PATH = Path(__file__).with_name("vpnbot.db")
UPLOAD_INTERVAL = int(os.getenv("HF_UPLOAD_INTERVAL", "20"))


def enabled() -> bool:
    """Синхронизация базы включена, если заданы репозиторий и токен (Render, Hugging Face, любой хостинг)."""
    return bool(DATA_REPO and DATA_TOKEN)


def public_url() -> str | None:
    """Публичный адрес приложения: Render → RENDER_EXTERNAL_URL, HF Spaces → SPACE_HOST, иначе KEEPALIVE_URL."""
    for name in ("KEEPALIVE_URL", "RENDER_EXTERNAL_URL"):
        v = os.getenv(name, "").strip()
        if v:
            return v if v.startswith("http") else f"https://{v}"
    host = os.getenv("SPACE_HOST", "").strip()
    return f"https://{host}" if host else None


def pull() -> None:
    """Скачивает актуальную базу из Dataset-репозитория ДО открытия соединения с БД."""
    if not enabled():
        return
    try:
        from huggingface_hub import hf_hub_download
        path = hf_hub_download(repo_id=DATA_REPO, filename="vpnbot.db", repo_type="dataset",
                               token=DATA_TOKEN, local_dir=tempfile.mkdtemp(prefix="zuno_"))
        if path and Path(path).exists():
            DB_PATH.write_bytes(Path(path).read_bytes())
            log.info("База восстановлена из %s", DATA_REPO)
    except Exception as e:  # noqa: BLE001 — первый запуск: базы в репозитории ещё нет
        log.info("База в репозитории не найдена (%s) — начинаем с пустой", type(e).__name__)


def push() -> None:
    """Снимок базы (через SQLite backup API — безопасно во время записи) → в репозиторий."""
    if not enabled() or not DB_PATH.exists():
        return
    try:
        from huggingface_hub import HfApi
        tmp = Path(tempfile.mkdtemp(prefix="zuno_push_")) / "vpnbot.db"
        src = sqlite3.connect(DB_PATH)
        dst = sqlite3.connect(tmp)
        with dst:
            src.backup(dst)
        src.close()
        dst.close()
        HfApi(token=DATA_TOKEN).upload_file(path_or_fileobj=str(tmp), path_in_repo="vpnbot.db",
                                            repo_id=DATA_REPO, repo_type="dataset",
                                            commit_message="db sync")
    except Exception as e:  # noqa: BLE001
        log.warning("push базы не удался: %s", e)


async def push_loop() -> None:
    import db
    while True:
        await asyncio.sleep(UPLOAD_INTERVAL)
        if db.take_dirty():
            await asyncio.to_thread(push)


KEEPALIVE_INTERVAL = int(os.getenv("KEEPALIVE_INTERVAL", "600"))


async def keepalive_loop() -> None:
    """Дёргаем собственный публичный URL каждые 10 минут — сервис считается активным и не засыпает
    (Render усыпляет через 15 мин без входящих запросов, HF Spaces — через 48 ч)."""
    url = public_url()
    if not url:
        return
    log.info("keepalive включён: %s каждые %s c", url, KEEPALIVE_INTERVAL)
    import aiohttp
    while True:
        await asyncio.sleep(KEEPALIVE_INTERVAL)
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as s:
                async with s.get(f"{url}/health") as r:
                    log.info("keepalive → %s", r.status)
        except Exception as e:  # noqa: BLE001
            log.warning("keepalive failed: %s", e)
