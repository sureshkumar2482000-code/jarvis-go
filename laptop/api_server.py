"""FastAPI Command-Center Server for POOJA / JARVIS 10.0 Ultimate.

Serves the Holographic Command-Center PWA at / and local APIs for markets,
multi-timeframe charts, 9-agent paper trading, portfolio risk, logs, voice,
and emergency stop. Paper mode is strictly enforced.
"""
from __future__ import annotations

import threading
from pathlib import Path
from urllib.parse import unquote

from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from agents.master import MasterAgent
from config import get_or_create_api_token, load_config
from tools.logger import decision_logger
from tools.trading import fetch_candles, fetch_market_matrix

BASE_DIR = Path(__file__).resolve().parent
MOBILE_DIR = BASE_DIR / "mobile"
PUBLIC_PATHS = {"/", "/manifest.json", "/sw.js", "/icon.svg", "/health"}

app = FastAPI(title="POOJA / JARVIS 10.0 Ultimate Command Center", version="10.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8765", "http://localhost:8765"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Jarvis-Token"],
)
master = MasterAgent()
API_TOKEN = get_or_create_api_token()


@app.middleware("http")
async def require_token(request: Request, call_next):
    cfg = load_config().get("api", {})
    if not cfg.get("require_token", True) or request.url.path in PUBLIC_PATHS:
        return await call_next(request)
    sent = request.headers.get("X-Jarvis-Token", "")
    if sent != API_TOKEN:
        return JSONResponse({"ok": False, "error": "JARVIS token required"}, status_code=401)
    return await call_next(request)


class ChatRequest(BaseModel):
    message: str


class TradeRequest(BaseModel):
    symbol: str = "^NSEI"
    interval: str = "1d"
    auto_paper_trade: bool = False
    execute_paper_if_approved: bool = False


class StopRequest(BaseModel):
    stopped: bool
    reason: str = "Command Center"


class TtsRequest(BaseModel):
    text: str
    lang: str = "en"


def _mobile_file(name: str, media_type: str):
    path = MOBILE_DIR / name
    if not path.exists():
        return JSONResponse({"ok": False, "error": f"mobile/{name} not found"}, status_code=404)
    return FileResponse(str(path), media_type=media_type, headers={"Cache-Control": "no-cache"})


@app.get("/")
def mobile_app():
    return _mobile_file("index.html", "text/html; charset=utf-8")


@app.get("/manifest.json")
def manifest():
    return _mobile_file("manifest.json", "application/manifest+json")


@app.get("/sw.js")
def service_worker():
    return _mobile_file("sw.js", "application/javascript")


@app.get("/icon.svg")
def icon():
    return _mobile_file("icon.svg", "image/svg+xml")


@app.get("/health")
def health():
    return {"ok": True, "service": "POOJA / JARVIS 10.0 Ultimate", "paper_mode": True}


@app.get("/status")
def status():
    return master.system_status()


@app.get("/api/markets")
def api_markets():
    return fetch_market_matrix()


@app.get("/api/chart/{symbol:path}")
def api_chart(symbol: str, interval: str = Query(default="15m")):
    sym = unquote(symbol)
    return fetch_candles(sym, interval=interval)


@app.get("/api/portfolio")
def api_portfolio():
    return {
        "portfolio": master.trading.portfolio.summary(),
        "evolution": master.trading.portfolio.evolution_metrics(),
        "emergency_stop": master.system_status()["emergency_stop"],
    }


@app.get("/api/logs")
def api_logs(limit: int = Query(default=30, ge=1, le=100)):
    return {"logs": decision_logger.recent(limit=limit)}


@app.post("/chat")
def chat(req: ChatRequest):
    return master.chat(req.message)


@app.post("/trade/analyze")
def trade_analyze(req: TradeRequest):
    auto_paper = bool(req.auto_paper_trade or req.execute_paper_if_approved)
    return master.trading.analyze(
        req.symbol,
        auto_paper_trade=auto_paper,
        interval=req.interval,
    )


@app.post("/tts")
def tts(req: TtsRequest):
    text = (req.text or "").strip()[:400]
    if not text:
        return {"ok": False, "error": "Empty text"}
    threading.Thread(target=master.voice.speak, args=(text, req.lang), daemon=True).start()
    return {"ok": True, "queued": True, "lang": req.lang}


@app.post("/emergency-stop")
def emergency_stop(req: StopRequest):
    return master.toggle_stop(req.stopped, reason=req.reason)


def run_server() -> None:
    import uvicorn

    cfg = load_config().get("api", {})
    host = cfg.get("host", "127.0.0.1")
    if cfg.get("allow_lan"):
        host = "0.0.0.0"
    print("JARVIS API token is stored in laptop/data/api_token.txt")
    print("Phone access needs this token. Do not expose port 8765 to the public internet.")
    uvicorn.run(app, host=host, port=int(cfg.get("port", 8765)))


if __name__ == "__main__":
    run_server()
