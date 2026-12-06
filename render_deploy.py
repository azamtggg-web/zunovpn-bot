# -*- coding: utf-8 -*-
"""Деплой бота на Render (бесплатный план Free, без карты, 24/7).

Запуск (из папки vpn_bot):  python3 render_deploy.py rnd_ВАШ_КЛЮЧ_API
Код берётся из приватного репозитория GitHub (CODE_REPO ниже); секреты — только в переменных окружения Render.
Секреты читаются из локального .env (BOT_TOKEN, настройки) и HF_DATA_REPO/HF_DATA_TOKEN.
"""
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.render.com"
ROOT = Path(__file__).parent
SERVICE_NAME = "zunovpn-bot"
CODE_REPO = "https://github.com/azamtggg-web/zunovpn-bot"
PASSTHROUGH = ["BOT_TOKEN", "ADMIN_IDS", "BOOTSTRAP_ADMIN", "BRAND", "SUPPORT_CONTACT", "SUPPORT_HOURS",
               "DEVICES_DEFAULT", "DEVICES_MAX", "DEVICE_ADDON_PRICE", "LANG_DEFAULT", "REMIND_DAYS_BEFORE",
               "DISPLAY_TZ", "REFERRAL_BONUS_DAYS", "PAYMENT_TITLE", "PAYMENT_DETAILS", "CABINET_URL",
               "ROLLY_API_URL", "ROLLY_API_KEY", "ROLLY_SIGNING_SECRET", "ROLLY_TEST", "WEBHOOK_PATH",
               "HF_DATA_REPO", "HF_DATA_TOKEN", "KEEPALIVE_INTERVAL", "PYTHONUNBUFFERED",
               "MARZBAN_URL", "MARZBAN_ADMIN", "MARZBAN_PASS", "MARZBAN_INBOUND",
               "PUBLIC_URL", "LEGAL_OPERATOR", "LEGAL_BOT", "LEGAL_EMAIL", "LEGAL_VERSION", "ADMIN_API_SECRET"]
FINAL = {"live", "build_failed", "update_failed", "pre_deploy_failed", "canceled", "deactivated"}


def read_env() -> dict:
    env = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


class Render:
    def __init__(self, key: str):
        self.key = key

    def call(self, method: str, path: str, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(API + path, data=data, method=method, headers={
            "Authorization": f"Bearer {self.key}", "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            txt = e.read().decode(errors="ignore")
            raise SystemExit(f"❌ Render API {method} {path} → HTTP {e.code}: {txt[:600]}")

    def owner(self) -> dict:
        owners = self.call("GET", "/v1/owners?limit=20")
        entries = []
        for o in owners:
            entries.append(o.get("owner") or o)
            for t in o.get("teams") or []:
                entries.append(t)
        workspaces = [e for e in entries if e.get("type") in ("workspace", "team")]
        return (workspaces or entries)[0]

    def find_service(self, owner_id: str):
        res = self.call("GET", f"/v1/services?name={SERVICE_NAME}&ownerId={owner_id}&limit=5")
        for item in res:
            svc = item.get("service") or item
            if svc.get("name") == SERVICE_NAME:
                return svc
        return None

    def create(self, owner_id: str, env: dict) -> dict:
        payload = {
            "type": "web_service",
            "name": SERVICE_NAME,
            "ownerId": owner_id,
            "repo": CODE_REPO,
            "branch": "main",
            "autoDeployTrigger": "off",
            "envVars": [{"key": k, "value": v} for k, v in env.items()],
            "serviceDetails": {
                "runtime": "python",
                "envSpecificDetails": {
                    "buildCommand": "pip install -r requirements.txt",
                    "startCommand": "python3 bot.py",
                },
                "plan": "free",
                "region": "frankfurt",
                "numInstances": 1,
                "healthCheckPath": "/health",
                "pullRequestPreviewsEnabled": "no",
            },
        }
        return self.call("POST", "/v1/services", payload)

    def set_env(self, svc_id: str, env: dict) -> None:
        for k, v in env.items():
            self.call("PUT", f"/v1/services/{svc_id}/env-vars/{k}", {"value": v})

    def deploy(self, svc_id: str) -> str:
        res = self.call("POST", f"/v1/services/{svc_id}/deploys", {"clearCache": "do_not_clear"})
        for k in ("deployId", "id"):
            if res.get(k):
                return res[k]
        if isinstance(res.get("deploy"), dict) and res["deploy"].get("id"):
            return res["deploy"]["id"]
        # Render иногда отвечает пустым телом (204) — деплой при этом создаётся: берём самый новый из списка
        time.sleep(4)
        for item in self.call("GET", f"/v1/services/{svc_id}/deploys?limit=1"):
            d = item.get("deploy") or item
            return d["id"]
        raise SystemExit(f"❌ Неожиданный ответ Render на запуск деплоя: {str(res)[:300]}")

    def deploy_status(self, svc_id: str, dep_id: str) -> str:
        res = self.call("GET", f"/v1/services/{svc_id}/deploys/{dep_id}")
        return (res.get("deploy") or res)["status"]

    def service_url(self, svc_id: str) -> str:
        svc = self.call("GET", f"/v1/services/{svc_id}")
        svc = svc.get("service") or svc
        return svc["serviceDetails"]["url"]

    def logs(self, owner_id: str, svc_id: str, n: int = 40) -> list[str]:
        res = self.call("GET", f"/v1/logs?ownerId={owner_id}&resource={svc_id}&limit={n}&direction=backward")
        return [l.get("message", "") for l in res.get("logs", [])]


def main() -> None:
    if len(sys.argv) < 2 or not sys.argv[1].startswith("rnd_"):
        print("Использование: python3 render_deploy.py rnd_КЛЮЧ_API   (Render → Account Settings → API Keys)")
        sys.exit(1)
    r = Render(sys.argv[1])
    env = read_env()
    env["PYTHONUNBUFFERED"] = "1"
    if not env.get("ADMIN_IDS"):
        raise SystemExit("❌ В .env нет ADMIN_IDS")
    secrets = {k: env[k] for k in PASSTHROUGH if env.get(k) not in (None, "")}

    owner = r.owner()
    print(f"→ Render workspace: {owner.get('name')} ({owner.get('id')})")
    svc = r.find_service(owner["id"])
    if svc:
        print(f"→ Сервис уже существует: {svc['id']} — обновляю переменные и перезапускаю")
        r.set_env(svc["id"], secrets)
    else:
        res = r.create(owner["id"], secrets)
        svc = res["service"]
        print(f"→ Сервис создан: {svc['id']}  ({svc.get('dashboardUrl', '')})")
    svc_id = svc["id"]
    dep = r.deploy(svc_id)
    print(f"→ Деплой {dep} запущен, ждём сборку (2–5 мин)…")
    t0 = time.time()
    status = ""
    while time.time() - t0 < 540:
        time.sleep(10)
        status = r.deploy_status(svc_id, dep)
        print(f"   {int(time.time() - t0):3d}s  {status}")
        if status in FINAL:
            break
    if status != "live":
        print("❌ Деплой не поднялся. Последние строки лога:")
        for line in r.logs(owner["id"], svc_id)[-25:]:
            print("   |", line[:200])
        raise SystemExit(1)
    url = r.service_url(svc_id)
    print(f"✅ Сервис live: {url}")
    (ROOT / "render_url.txt").write_text(url, encoding="utf-8")


if __name__ == "__main__":
    main()
