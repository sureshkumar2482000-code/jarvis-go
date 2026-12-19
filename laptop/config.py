"""Configuration & Emergency Stop controller for JARVIS 10.0 Ultimate."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
DATA_DIR = BASE_DIR / "data"
LOGS_DIR = BASE_DIR / "logs"

DATA_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)


def load_config() -> Dict[str, Any]:
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def api_token_path() -> Path:
    return DATA_DIR / "api_token.txt"


def get_or_create_api_token() -> str:
    path = api_token_path()
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
        if token:
            return token
    import secrets

    token = secrets.token_urlsafe(24)
    path.write_text(token, encoding="utf-8")
    return token


def save_config(cfg: Dict[str, Any]) -> None:
    with CONFIG_PATH.open("w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def get_stop_flag_path(cfg: Dict[str, Any] | None = None) -> Path:
    cfg = cfg or load_config()
    name = cfg.get("safety", {}).get("emergency_stop_file", "STOP.flag")
    return BASE_DIR / name


def is_emergency_stopped(cfg: Dict[str, Any] | None = None) -> bool:
    return get_stop_flag_path(cfg).exists()


def set_emergency_stop(active: bool, reason: str = "User triggered", cfg: Dict[str, Any] | None = None) -> Dict[str, Any]:
    flag = get_stop_flag_path(cfg)
    if active:
        payload = {
            "stopped": True,
            "reason": reason,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        flag.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return payload
    if flag.exists():
        flag.unlink()
    return {"stopped": False, "reason": reason, "timestamp": datetime.now(timezone.utc).isoformat()}
