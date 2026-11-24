"""Zero-dependency Feishu custom bot webhook notifier."""
import json
import os
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"


def normalize_webhook(raw: str) -> str:
    s = raw.strip().strip('"').strip("'")
    if not s:
        return ""
    if s.startswith("http://") or s.startswith("https://"):
        return s
    return f"https://open.feishu.cn/open-apis/bot/v2/hook/{s}"


def load_feishu_webhook() -> str:
    url = os.environ.get("FEISHU_WEBHOOK_URL", "").strip()
    if url:
        return normalize_webhook(url)
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if s.startswith("FEISHU_WEBHOOK_URL=") and not s.startswith("#"):
                return normalize_webhook(s.split("=", 1)[1])
    return ""


def save_feishu_webhook(url: str) -> None:
    clean = normalize_webhook(url)
    lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    updated = [ln for ln in lines if not ln.strip().startswith("FEISHU_WEBHOOK_URL=")]
    if clean:
        updated.append(f"FEISHU_WEBHOOK_URL={clean}")
    ENV_PATH.write_text("\n".join(updated).strip() + "\n", encoding="utf-8")


def send_feishu_text(text: str, webhook_url: str = "") -> tuple[bool, str]:
    target = normalize_webhook(webhook_url) or load_feishu_webhook()
    if not target:
        return False, "未配置飞书 Webhook 地址或 Key"
    try:
        payload = json.dumps({"msg_type": "text", "content": {"text": text}}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(target, data=payload, headers={"Content-Type": "application/json; charset=utf-8"}, method="POST")
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
            if body.get("code", 0) == 0:
                return True, "发送成功"
            return False, f"飞书返回错误: {body.get('msg', body)}"
    except Exception as exc:
        return False, f"发送失败: {exc}"
