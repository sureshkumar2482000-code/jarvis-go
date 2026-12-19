"""Master Agent orchestrator for POOJA / JARVIS 10.0 Ultimate (Multi-Language)."""
from __future__ import annotations

from typing import Any, Dict

from agents.base import BaseAgent, OllamaClient
from agents.trading_desk import TradingConsensusEngine
from config import is_emergency_stopped, load_config, set_emergency_stop
from tools.computer_control import ComputerController
from tools.logger import decision_logger
from tools.memory import MemoryManager
from tools.resource_governor import ResourceGovernor
from tools.voice import VoiceEngine


def detect_multilang(text: str) -> str:
    if any("\u0B80" <= ch <= "\u0BFF" for ch in text):
        return "ta"
    if any("\u0900" <= ch <= "\u097F" for ch in text):
        return "hi"
    if any("\u0C00" <= ch <= "\u0C7F" for ch in text):
        return "te"
    if any("\u0D00" <= ch <= "\u0D7F" for ch in text):
        return "ml"
    return "en"


class MasterAgent(BaseAgent):
    name = "MasterAgent"
    role = "POOJA / JARVIS 10.0 Personal AI OS Orchestrator"

    def __init__(self, cfg: Dict[str, Any] | None = None) -> None:
        self.cfg = cfg or load_config()
        self.ollama = OllamaClient(self.cfg)
        super().__init__(self.ollama, self.cfg)
        self.memory = MemoryManager()
        self.governor = ResourceGovernor(self.cfg)
        self.computer = ComputerController(self.cfg)
        self.voice = VoiceEngine(self.cfg)
        self.trading = TradingConsensusEngine(self.ollama, self.cfg)

    def system_status(self) -> Dict[str, Any]:
        models = self.ollama.list_models()
        return {
            "project": self.cfg.get("project_name", "POOJA / JARVIS 10.0 Ultimate"),
            "persona": "POOJA AI",
            "emergency_stop": is_emergency_stopped(self.cfg),
            "ollama_online": len(models) > 0,
            "active_model": self.ollama.resolve_model(),
            "installed_models": models,
            "resources": self.governor.snapshot(),
            "memory": self.memory.stats(),
            "portfolio": self.trading.portfolio.summary(),
            "evolution": self.trading.portfolio.evolution_metrics(),
            "voice": self.voice.status(),
        }

    def chat(self, user_input: str) -> Dict[str, Any]:
        lang = detect_multilang(user_input)
        can_run, res_note = self.governor.can_run_heavy_task()
        if not can_run:
            return {"ok": False, "lang": lang, "reply": f"Resource Governor paused LLM call: {res_note}"}

        self.memory.add_short_term("user", user_input)
        recalled = self.memory.recall(user_input, top_k=3)
        mem_context = "\n".join(f"- [{m['category']}] {m['content']}" for m in recalled) if recalled else "None"

        lang_instructions = {
            "ta": "Respond naturally in clear, fluent Tamil (தமிழ்) using respectful, modern phrasing.",
            "hi": "Respond naturally in clear Hindi (हिन्दी).",
            "te": "Respond naturally in clear Telugu (తెలుగు).",
            "ml": "Respond naturally in clear Malayalam (മലയാളം).",
            "en": "Respond sharply, clearly, and concisely in English.",
        }
        system_prompt = (
            "You are POOJA AI, the holographic intelligence core of JARVIS 10.0 Ultimate — Suresh's private, local-first personal AI OS "
            "running exclusively on his Windows 11 laptop and personal phone via Ollama. "
            "You are fast, intelligent, calm, and capable of teaching concepts clearly across Tamil, English, Hindi, and other languages, "
            "analyzing Indian markets (Nifty 50, Bank Nifty), Forex (USD/INR), and Crypto (BTC), and assisting with automation. "
            "Paper trading mode is enforced by default; never force live trades and always respect Suresh's Emergency Stop. "
            f"{lang_instructions.get(lang, lang_instructions['en'])}\n"
            f"Relevant local memory:\n{mem_context}"
        )

        res = self.ask_llm(system_prompt, user_input, max_tokens=320)
        reply = res.get("content") or f"Ollama error: {res.get('error', 'unavailable')}"
        if res.get("ok"):
            self.memory.add_short_term("assistant", reply)
        decision_logger.log("MasterAgent", "chat", "OK" if res.get("ok") else "ERROR", {"lang": lang, "model": res.get("model")})
        return {
            "ok": bool(res.get("ok")),
            "lang": lang,
            "model": res.get("model"),
            "recalled_count": len(recalled),
            "reply": reply,
        }

    def toggle_stop(self, stop: bool, reason: str = "User command") -> Dict[str, Any]:
        state = set_emergency_stop(stop, reason=reason, cfg=self.cfg)
        decision_logger.log("MasterAgent", "emergency_stop", "STOPPED" if stop else "RESUMED", state)
        return state
