"""Structured JSONL decision logger and runtime logger for JARVIS 10.0."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from config import LOGS_DIR

DECISIONS_LOG = LOGS_DIR / "decisions.jsonl"
RUNTIME_LOG = LOGS_DIR / "jarvis.log"


def _setup_runtime_logger() -> logging.Logger:
    logger = logging.getLogger("jarvis10")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    fh = logging.FileHandler(RUNTIME_LOG, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    logger.addHandler(fh)
    return logger


runtime_logger = _setup_runtime_logger()


class DecisionLogger:
    """Appends every agent decision, safety gate check, and action to logs/decisions.jsonl."""

    def __init__(self, path: Path = DECISIONS_LOG) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def log(
        self,
        component: str,
        action: str,
        status: str,
        details: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "component": component,
            "action": action,
            "status": status,
            "details": details or {},
        }
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        runtime_logger.info("%s | %s | %s", component, action, status)
        return entry

    def recent(self, limit: int = 10) -> list[Dict[str, Any]]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        out = []
        for line in lines[-limit:]:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out


decision_logger = DecisionLogger()
