"""BaseAgent backed by local Ollama for JARVIS 10.0 Ultimate."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List

import requests

from config import load_config
from tools.logger import decision_logger

THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
JSON_RE = re.compile(r"\{[\s\S]*\}")


def detect_language(text: str) -> str:
    """Detect Tamil Unicode range (U+0B80-U+0BFF) vs English."""
    if any("\u0B80" <= ch <= "\u0BFF" for ch in text):
        return "ta"
    return "en"


class OllamaClient:
    def __init__(self, cfg: Dict[str, Any] | None = None) -> None:
        self.cfg = cfg or load_config()
        ocfg = self.cfg.get("ollama", {})
        self.base_url = ocfg.get("base_url", "http://127.0.0.1:11434").rstrip("/")
        self.model = ocfg.get("model", "qwen3:4b-instruct-2507-q4_K_M")
        self.fallback_models: List[str] = ocfg.get("fallback_models", [])
        self.timeout_sec = int(ocfg.get("timeout_sec", 120))
        self.temperature = float(ocfg.get("temperature", 0.3))

    def list_models(self) -> List[str]:
        try:
            r = requests.get(f"{self.base_url}/api/tags", timeout=5)
            r.raise_for_status()
            return [m.get("name", "") for m in r.json().get("models", []) if m.get("name")]
        except Exception:
            return []

    def is_available(self) -> bool:
        return len(self.list_models()) > 0

    def resolve_model(self) -> str:
        installed = self.list_models()
        if not installed:
            return self.model
        if self.model in installed:
            return self.model
        for fb in self.fallback_models:
            if fb in installed:
                return fb
        return installed[0]

    def chat(
        self,
        messages: List[Dict[str, str]],
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int = 350,
    ) -> Dict[str, Any]:
        chosen = model or self.resolve_model()
        payload: Dict[str, Any] = {
            "model": chosen,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": self.temperature if temperature is None else temperature,
                "num_predict": max_tokens,
            },
        }
        try:
            r = requests.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=self.timeout_sec,
            )
            r.raise_for_status()
            data = r.json()
            raw = (data.get("message") or {}).get("content", "")
            clean = THINK_RE.sub("", raw).strip()
            return {"ok": True, "model": chosen, "content": clean}
        except Exception as exc:
            return {"ok": False, "model": chosen, "error": str(exc), "content": ""}


class BaseAgent:
    name: str = "BaseAgent"
    role: str = "General local AI agent"

    def __init__(self, ollama: OllamaClient | None = None, cfg: Dict[str, Any] | None = None) -> None:
        self.cfg = cfg or load_config()
        self.ollama = ollama or OllamaClient(self.cfg)

    def ask_llm(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 250,
        temperature: float | None = None,
    ) -> Dict[str, Any]:
        res = self.ollama.chat(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=max_tokens,
            temperature=temperature,
        )
        decision_logger.log(
            self.name,
            "llm_call",
            "OK" if res.get("ok") else "ERROR",
            {"model": res.get("model"), "preview": res.get("content", "")[:160], "error": res.get("error")},
        )
        return res

    @staticmethod
    def parse_json_object(text: str) -> Dict[str, Any] | None:
        m = JSON_RE.search(text or "")
        if not m:
            return None
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
