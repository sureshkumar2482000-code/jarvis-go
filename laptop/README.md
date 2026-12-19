# JARVIS 10.0 Ultimate (Local-First Windows AI OS)

Local-first, free personal AI OS built with **Python + Ollama + Windows UI Automation + 9-Agent Trading Desk + Local RAG Memory + FastAPI Companion API**.

## Quick Start (Windows PowerShell)

```powershell
cd $env:USERPROFILE\JARVIS_10
.\.venv\Scripts\python.exe jarvis.py
```

### One-shot commands
- **Ask in English:** `.\.venv\Scripts\python.exe jarvis.py --ask "Summarize my system capabilities"`
- **Ask in Tamil:** `.\.venv\Scripts\python.exe jarvis.py --ask "வணக்கம் ஜார்விஸ், இன்று என்ன செய்யலாம்?"`
- **9-Agent Paper Trading Analysis:** `.\.venv\Scripts\python.exe jarvis.py --trade-test AAPL`
- **Full Smoke Test:** `.\.venv\Scripts\python.exe jarvis.py --smoke-test`
- **Local Companion API (for Android):** `.\.venv\Scripts\python.exe jarvis.py --api`

## Architecture
- `jarvis.py` — Main Rich CLI dashboard & entry point
- `config.json` / `config.py` — Ollama model config, trading risk caps, and `STOP.flag` Emergency Stop controller
- `agents/base.py` — Local Ollama client (`qwen3:4b-instruct-2507-q4_K_M` default, automatic fallback)
- `agents/master.py` — Master Agent orchestrator (English + Tamil auto-detection, RAG memory, safety gates)
- `agents/trading_desk.py` — 9 specialist agents (`Scanner`, `Analyzer`, `Volume`, `Sentiment`, `Regime`, `News`, `Exit`, `Risk`, `MoneyControl`) + Consensus Engine
- `tools/computer_control.py` — Windows UI Automation (`pywinauto` + `pyautogui`) with confirmation gates and `STOP.flag`
- `tools/memory.py` — Short-term conversation buffer + long-term local RAG (`chromadb` if installed, built-in SQLite + TF-IDF cosine RAG fallback)
- `tools/trading.py` — Free market snapshot, persistent `data/paper_portfolio.json`, and strict safety gate validation
- `tools/voice.py` — Local Tamil + English STT/TTS + wake-word scaffold
- `tools/resource_governor.py` — CPU, RAM, Disk, and NVIDIA GPU monitor
- `tools/logger.py` — Structured decision logs in `logs/decisions.jsonl`
- `api_server.py` — FastAPI server on `http://127.0.0.1:8765`. Protected calls need the token in `data/api_token.txt`.
- Live Yahoo quotes can be analyzed. If the quote is offline, the chart is marked OFFLINE and paper execution is blocked.

## Safety & Paper-to-Live Trading Checklist
1. **Paper mode is enforced by default** (`paper_mode: true`, `allow_live_trading: false`).
2. Every trade requires consensus >= `0.65`, zero vetoes from Risk/Regime/MoneyControl, valid Stop-Loss & Target with R:R >= `2.0`, per-trade risk <= `1.0%`, and daily drawdown < `3.0%`.
3. Create `STOP.flag` (or run `/stop`) at any time to immediately halt all automated actions and paper trade execution.
4. Before ever connecting a live broker (e.g., Zerodha Kite / Alpaca / Binance / MT5), run paper trading for at least 30+ logged trades and review `logs/decisions.jsonl`.

## Voice Setup Notes (Tamil + English)
- Offline Windows TTS works immediately via `pyttsx3`.
- For offline Tamil + English speech-to-text (`faster-whisper`), install `ffmpeg` (`winget install Gyan.FFmpeg`). If `faster-whisper` or `chromadb` wheels are not yet published for Python 3.14, create an optional Python 3.11/3.12 venv for voice/vector extras.
