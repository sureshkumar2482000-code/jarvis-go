"""Free Multi-Market Data (Indian / Forex / Crypto), Candles, Paper Portfolio & Safety Gates.

Live trading is STRICTLY LOCKED (paper_mode=True, allow_live_trading=False).
Paper trades execute ONLY when ALL risk, stop-loss, target, money-control,
regime, and consensus conditions are 100% satisfied and Emergency Stop is OFF.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import requests

from config import DATA_DIR, is_emergency_stopped, load_config
from tools.logger import DECISIONS_LOG, decision_logger

PORTFOLIO_PATH = DATA_DIR / "paper_portfolio.json"

# 30-second in-memory cache so the command-center dashboard stays snappy
_CACHE: Dict[str, Tuple[float, Any]] = {}
_CACHE_TTL_SEC = 30.0

MARKET_CATALOG: List[Dict[str, str]] = [
    {"symbol": "^NSEI", "label": "Nifty 50", "group": "INDIAN", "currency": "INR"},
    {"symbol": "^NSEBANK", "label": "Bank Nifty", "group": "INDIAN", "currency": "INR"},
    {"symbol": "INR=X", "label": "USD/INR", "group": "FOREX", "currency": "INR"},
    {"symbol": "EURUSD=X", "label": "EUR/USD", "group": "FOREX", "currency": "USD"},
    {"symbol": "BTC-USD", "label": "BTC/USD", "group": "CRYPTO", "currency": "USD"},
    {"symbol": "ETH-USD", "label": "ETH/USD", "group": "CRYPTO", "currency": "USD"},
]

SYMBOL_ALIASES: Dict[str, str] = {
    "NIFTY": "^NSEI",
    "NIFTY50": "^NSEI",
    "NIFTY 50": "^NSEI",
    "BANKNIFTY": "^NSEBANK",
    "BANK NIFTY": "^NSEBANK",
    "USDINR": "INR=X",
    "USD/INR": "INR=X",
    "EURUSD": "EURUSD=X",
    "BTC": "BTC-USD",
    "BTCUSDT": "BTC-USD",
    "BTC/USDT": "BTC-USD",
    "ETH": "ETH-USD",
    "ETHUSDT": "ETH-USD",
    "SOL": "SOL-USD",
}


def normalize_symbol(symbol: str) -> str:
    s = symbol.strip().upper()
    return SYMBOL_ALIASES.get(s, s)


def _market_group_and_session(sym: str) -> Tuple[str, str]:
    now_utc = datetime.now(timezone.utc)
    if sym.startswith("^NSE") or sym.endswith(".NS") or sym.endswith(".BO"):
        ist = now_utc + timedelta(hours=5, minutes=30)
        is_weekday = ist.weekday() < 5
        mins = ist.hour * 60 + ist.minute
        open_now = is_weekday and (9 * 60 + 15 <= mins <= 15 * 60 + 30)
        return "INDIAN", ("NSE OPEN (IST)" if open_now else "NSE CLOSED (IST)")
    if sym.endswith("=X"):
        is_weekend = now_utc.weekday() == 5 or (now_utc.weekday() == 6 and now_utc.hour < 21)
        return "FOREX", ("FOREX CLOSED" if is_weekend else "FOREX 24x5 LIVE")
    if sym.endswith("-USD") or sym.endswith("-USDT"):
        return "CRYPTO", "CRYPTO 24x7 LIVE"
    return "EQUITY", "GLOBAL EQUITY"


def _compute_ema(values: List[float], period: int) -> List[float]:
    if not values:
        return []
    k = 2.0 / (period + 1.0)
    ema = [values[0]]
    for v in values[1:]:
        ema.append(round(v * k + ema[-1] * (1.0 - k), 4))
    return ema


def _compute_rsi(closes: List[float], period: int = 14) -> float:
    if len(closes) < 2:
        return 50.0
    gains, losses = [], []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    rg = gains[-period:]
    rl = losses[-period:]
    avg_g = sum(rg) / max(len(rg), 1)
    avg_l = sum(rl) / max(len(rl), 1)
    if avg_l == 0:
        return 100.0 if avg_g > 0 else 50.0
    rs = avg_g / avg_l
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def _interval_to_range(interval: str) -> Tuple[str, str]:
    iv = interval.strip().lower()
    mapping = {
        "5m": ("5m", "5d"),
        "15m": ("15m", "5d"),
        "1h": ("60m", "1mo"),
        "60m": ("60m", "1mo"),
        "1d": ("1d", "3mo"),
    }
    return mapping.get(iv, ("15m", "5d"))


def _fallback_candles(sym: str, interval: str, count: int = 48) -> Dict[str, Any]:
    seed = int(hashlib.sha256(f"{sym}:{interval}".encode("utf-8")).hexdigest()[:8], 16)
    base_map = {
        "^NSEI": 24450.0,
        "^NSEBANK": 52100.0,
        "INR=X": 84.35,
        "EURUSD=X": 1.085,
        "BTC-USD": 92500.0,
        "ETH-USD": 3350.0,
    }
    base = base_map.get(sym, 150.0 + (seed % 200))
    step_sec = {"5m": 300, "15m": 900, "60m": 3600, "1d": 86400}.get(interval, 900)
    now_ts = int(time.time())
    candles = []
    p = base
    for i in range(count):
        ts = now_ts - (count - i) * step_sec
        drift = 0.0018 * math.sin((i + (seed % 11)) * 0.45) + 0.0004
        o = round(p, 4)
        c = round(p * (1.0 + drift), 4)
        h = round(max(o, c) * 1.0035, 4)
        l = round(min(o, c) * 0.9965, 4)
        v = int(800_000 + ((seed + i * 31337) % 650_000))
        candles.append({"t": ts, "o": o, "h": h, "l": l, "c": c, "v": v})
        p = c
    return _package_chart(sym, interval, candles, source="fallback")


def _package_chart(sym: str, interval: str, candles: List[Dict[str, Any]], source: str) -> Dict[str, Any]:
    closes = [x["c"] for x in candles]
    highs = [x["h"] for x in candles]
    lows = [x["l"] for x in candles]
    vols = [float(x["v"] or 0) for x in candles]

    ema9 = _compute_ema(closes, 9)
    ema21 = _compute_ema(closes, 21)
    sma5 = round(sum(closes[-5:]) / min(5, len(closes)), 4)
    sma20 = round(sum(closes[-20:]) / min(20, len(closes)), 4)
    rsi14 = _compute_rsi(closes, 14)

    trs = []
    for i in range(1, len(closes)):
        tr = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        trs.append(tr)
    atr14 = round(sum(trs[-14:]) / max(len(trs[-14:]), 1), 4) if trs else round(closes[-1] * 0.01, 4)
    atr_pct = round((atr14 / closes[-1]) * 100.0, 2) if closes[-1] > 0 else 1.0

    # Derived order-flow pressure from last 12 candles (body direction * volume weight)
    recent = candles[-12:]
    buy_w, sell_w = 0.0, 0.0
    for bar in recent:
        w = max(float(bar["v"] or 1.0), 1.0)
        rng = max(bar["h"] - bar["l"], 1e-6)
        pos = (bar["c"] - bar["l"]) / rng
        buy_w += w * pos
        sell_w += w * (1.0 - pos)
    tot_w = buy_w + sell_w or 1.0
    buy_pressure_pct = round((buy_w / tot_w) * 100.0, 1)
    sell_pressure_pct = round(100.0 - buy_pressure_pct, 1)

    avg_vol = sum(vols[-20:]) / max(len(vols[-20:]), 1)
    vol_ratio = round(vols[-1] / avg_vol, 2) if avg_vol > 0 else 1.0
    prev = closes[-2] if len(closes) >= 2 else closes[-1]
    change_pct = round(((closes[-1] - prev) / prev) * 100.0, 2) if prev > 0 else 0.0
    ret_5 = round(((closes[-1] - closes[-6]) / closes[-6]) * 100.0, 2) if len(closes) >= 6 else change_pct

    trend = "UPTREND" if (closes[-1] > ema9[-1] >= ema21[-1]) else (
        "DOWNTREND" if (closes[-1] < ema9[-1] <= ema21[-1]) else "SIDEWAYS"
    )
    regime = "HIGH_VOLATILITY" if atr_pct >= 4.0 else ("TRENDING" if trend != "SIDEWAYS" else "RANGE_BOUND")
    group, session = _market_group_and_session(sym)

    return {
        "symbol": sym,
        "interval": interval,
        "source": source,
        "market_group": group,
        "session_status": session,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "price": round(closes[-1], 4),
        "change_pct": change_pct,
        "return_5d_pct": ret_5,
        "ema9": round(ema9[-1], 4),
        "ema21": round(ema21[-1], 4),
        "sma5": sma5,
        "sma20": sma20,
        "rsi14": rsi14,
        "atr14": atr14,
        "atr_pct": atr_pct,
        "volume_latest": int(vols[-1]),
        "volume_ratio": vol_ratio,
        "trend": trend,
        "regime": regime,
        "order_flow": {
            "buy_pct": buy_pressure_pct,
            "sell_pct": sell_pressure_pct,
            "bias": "BULLISH" if buy_pressure_pct >= 55 else ("BEARISH" if sell_pressure_pct >= 55 else "BALANCED"),
        },
        "candles": candles[-60:],
        "ema9_series": ema9[-60:],
        "ema21_series": ema21[-60:],
    }


def fetch_candles(symbol: str, interval: str = "15m", range_: str | None = None) -> Dict[str, Any]:
    sym = normalize_symbol(symbol)
    iv, default_range = _interval_to_range(interval)
    rng = range_ or default_range
    cache_key = f"chart:{sym}:{iv}:{rng}"
    now = time.time()
    cached = _CACHE.get(cache_key)
    if cached and (now - cached[0]) < _CACHE_TTL_SEC:
        return cached[1]

    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(sym, safe='')}?range={rng}&interval={iv}"
    try:
        resp = requests.get(url, headers={"User-Agent": "JARVIS-10-CommandCenter/2.0"}, timeout=7)
        resp.raise_for_status()
        data = resp.json()
        result = data["chart"]["result"][0]
        timestamps = result.get("timestamp") or []
        quote = result["indicators"]["quote"][0]
        opens = quote.get("open", [])
        highs = quote.get("high", [])
        lows = quote.get("low", [])
        closes = quote.get("close", [])
        vols = quote.get("volume", [])
        candles = []
        for t, o, h, l, c, v in zip(timestamps, opens, highs, lows, closes, vols):
            if None not in (o, h, l, c):
                candles.append({
                    "t": int(t),
                    "o": round(float(o), 4),
                    "h": round(float(h), 4),
                    "l": round(float(l), 4),
                    "c": round(float(c), 4),
                    "v": int(v or 0),
                })
        if len(candles) >= 6:
            packaged = _package_chart(sym, interval, candles, source="yahoo_live")
            packaged["tradable"] = True
            _CACHE[cache_key] = (now, packaged)
            return packaged
    except Exception:
        pass

    # Never invent a tradable price. Fallback candles are display-only and marked offline.
    fb = _fallback_candles(sym, iv)
    fb["source"] = "offline"
    fb["tradable"] = False
    fb["offline_reason"] = "Live market data unavailable. Fallback chart is not a real price."
    _CACHE[cache_key] = (now, fb)
    return fb


def fetch_market_snapshot(symbol: str, interval: str = "1d") -> Dict[str, Any]:
    chart = fetch_candles(symbol, interval=interval)
    snap = {k: v for k, v in chart.items() if k not in ("candles", "ema9_series", "ema21_series")}
    return snap


def fetch_market_matrix() -> Dict[str, Any]:
    cache_key = "matrix:all"
    now = time.time()
    cached = _CACHE.get(cache_key)
    if cached and (now - cached[0]) < _CACHE_TTL_SEC:
        return cached[1]

    items = []
    for entry in MARKET_CATALOG:
        snap = fetch_market_snapshot(entry["symbol"], interval="1d")
        items.append({
            "symbol": entry["symbol"],
            "label": entry["label"],
            "group": entry["group"],
            "currency": entry["currency"],
            "price": snap["price"],
            "change_pct": snap["change_pct"],
            "trend": snap["trend"],
            "regime": snap["regime"],
            "rsi14": snap["rsi14"],
            "session_status": snap["session_status"],
            "source": snap["source"],
        })
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "markets": items,
    }
    _CACHE[cache_key] = (now, payload)
    return payload


class PaperPortfolio:
    def __init__(self, path: Path = PORTFOLIO_PATH, cfg: Dict[str, Any] | None = None) -> None:
        self.path = path
        self.cfg = cfg or load_config()
        self.state = self._load()

    def _load(self) -> Dict[str, Any]:
        if self.path.exists():
            try:
                return json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                pass
        start_cash = float(self.cfg.get("trading", {}).get("starting_cash", 100000.0))
        state = {
            "paper_mode": True,
            "starting_cash": start_cash,
            "cash": start_cash,
            "equity": start_cash,
            "daily_pnl": 0.0,
            "open_positions": [],
            "trade_history": [],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        self._save(state)
        return state

    def _save(self, state: Dict[str, Any] | None = None) -> None:
        s = state if state is not None else self.state
        s["updated_at"] = datetime.now(timezone.utc).isoformat()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(s, indent=2), encoding="utf-8")

    def summary(self) -> Dict[str, Any]:
        tcfg = self.cfg.get("trading", {})
        equity = max(float(self.state.get("equity", 100000.0)), 1.0)
        daily_loss_pct = round((-min(float(self.state.get("daily_pnl", 0.0)), 0.0) / equity) * 100.0, 2)
        return {
            "paper_mode": True,
            "allow_live_trading": False,
            "starting_cash": round(float(self.state.get("starting_cash", 100000.0)), 2),
            "cash": round(float(self.state.get("cash", 0.0)), 2),
            "equity": round(equity, 2),
            "daily_pnl": round(float(self.state.get("daily_pnl", 0.0)), 2),
            "daily_loss_pct": daily_loss_pct,
            "max_daily_loss_pct": float(tcfg.get("max_daily_loss_pct", 3.0)),
            "max_risk_per_trade_pct": float(tcfg.get("max_risk_per_trade_pct", 1.0)),
            "min_risk_reward": float(tcfg.get("min_risk_reward", 2.0)),
            "max_open_positions": int(tcfg.get("max_open_positions", 5)),
            "open_positions_count": len(self.state.get("open_positions", [])),
            "open_positions": self.state.get("open_positions", [])[-10:],
            "total_trades": len(self.state.get("trade_history", [])),
            "recent_trades": self.state.get("trade_history", [])[-10:],
        }

    def evolution_metrics(self) -> Dict[str, Any]:
        analyzed = 0
        passed = 0
        paper_exec = len(self.state.get("trade_history", []))
        if DECISIONS_LOG.exists():
            for line in DECISIONS_LOG.read_text(encoding="utf-8", errors="ignore").splitlines():
                try:
                    ev = json.loads(line)
                    if ev.get("component") == "trading_consensus":
                        analyzed += 1
                        if ev.get("details", {}).get("safety_passed"):
                            passed += 1
                except Exception:
                    continue
        pass_rate = round((passed / analyzed) * 100.0, 1) if analyzed > 0 else 0.0
        return {
            "total_consensus_runs": analyzed,
            "gate_pass_count": passed,
            "gate_pass_rate_pct": pass_rate,
            "paper_trades_executed": paper_exec,
        }

    def _mark_equity(self) -> None:
        cash = float(self.state.get("cash", 0.0))
        marked = 0.0
        for pos in self.state.get("open_positions", []):
            qty = float(pos.get("quantity") or 0.0)
            entry = float(pos.get("entry_price") or 0.0)
            if str(pos.get("action")) == "BUY":
                marked += entry * qty
            elif str(pos.get("action")) == "SELL":
                marked -= entry * qty
        equity = round(cash + marked, 2)
        start = float(self.state.get("starting_cash", equity))
        self.state["equity"] = equity
        self.state["daily_pnl"] = round(equity - start, 2)

    def record_paper_trade(self, trade: Dict[str, Any]) -> Dict[str, Any]:
        trade["timestamp"] = datetime.now(timezone.utc).isoformat()
        cost = round(float(trade["entry_price"]) * float(trade["quantity"]), 2)
        action = str(trade.get("action"))
        if action == "BUY":
            self.state["cash"] = round(float(self.state["cash"]) - cost, 2)
        elif action == "SELL":
            self.state["cash"] = round(float(self.state["cash"]) + cost, 2)
        self.state["open_positions"].append(trade)
        self.state["trade_history"].append(trade)
        self._mark_equity()
        self._save()
        return trade


def validate_trade_safety(
    proposal: Dict[str, Any],
    portfolio: PaperPortfolio,
    cfg: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Enforces ALL risk, stop-loss, target, money-control, regime, and emergency-stop gates."""
    cfg = cfg or load_config()
    tcfg = cfg.get("trading", {})
    reasons: List[str] = []

    emergency_clear = not is_emergency_stopped(cfg)
    if not emergency_clear:
        reasons.append("Emergency STOP.flag is active.")

    source = str(proposal.get("source") or "")
    if source != "yahoo_live" or proposal.get("tradable") is False:
        reasons.append("Live market price is OFFLINE. Paper trade blocked until a real quote arrives.")

    paper_locked_ok = bool(tcfg.get("paper_mode", True)) and not bool(tcfg.get("allow_live_trading", False))
    if not paper_locked_ok:
        reasons.append("Live trading is blocked by safety policy; paper_mode must be true.")

    action = proposal.get("action", "SKIP")
    consensus_score = float(proposal.get("consensus_score", 0.0))
    min_consensus = float(tcfg.get("min_consensus_score", 0.65))
    analysis_ok = action in ("BUY", "SELL") and consensus_score >= min_consensus
    if action not in ("BUY", "SELL"):
        reasons.append(f"Consensus action is {action} (no directional trade).")
    elif consensus_score < min_consensus:
        reasons.append(f"Consensus {consensus_score*100:.1f}% < required {min_consensus*100:.1f}%.")

    vetoed_by = proposal.get("vetoed_by") or []
    regime_ok = "RegimeAgent" not in vetoed_by and proposal.get("regime") != "HIGH_VOLATILITY"
    if vetoed_by:
        reasons.append(f"Vetoed by specialist(s): {', '.join(vetoed_by)}.")

    entry = float(proposal.get("entry_price", 0.0))
    stop_loss = float(proposal.get("stop_loss", 0.0))
    target = float(proposal.get("target_price", 0.0))
    qty = float(proposal.get("quantity", 0.0))

    sl_valid = (
        entry > 0 and stop_loss > 0 and target > 0 and (
            (action == "BUY" and stop_loss < entry < target)
            or (action == "SELL" and target < entry < stop_loss)
        )
    )
    risk_per_unit = abs(entry - stop_loss)
    reward_per_unit = abs(target - entry)
    rr = round(reward_per_unit / risk_per_unit, 2) if risk_per_unit > 0 else 0.0
    min_rr = float(tcfg.get("min_risk_reward", 2.0))
    sl_target_ok = sl_valid and rr >= min_rr
    if not sl_valid:
        reasons.append("Valid entry, stop-loss, and target bracket required.")
    elif rr < min_rr:
        reasons.append(f"Risk/Reward {rr:.2f} < minimum {min_rr:.2f}.")

    equity = max(float(portfolio.state.get("equity", 100000.0)), 1.0)
    trade_risk_usd = risk_per_unit * qty
    risk_pct = (trade_risk_usd / equity) * 100.0
    max_risk_pct = float(tcfg.get("max_risk_per_trade_pct", 1.0))
    daily_loss_pct = (-min(float(portfolio.state.get("daily_pnl", 0.0)), 0.0) / equity) * 100.0
    max_daily_loss_pct = float(tcfg.get("max_daily_loss_pct", 3.0))

    risk_ok = (qty > 0) and (risk_pct <= max_risk_pct) and (daily_loss_pct < max_daily_loss_pct) and ("RiskAgent" not in vetoed_by)
    if qty <= 0:
        reasons.append("Calculated safe position size is 0.")
    elif risk_pct > max_risk_pct:
        reasons.append(f"Trade risk {risk_pct:.2f}% > max {max_risk_pct:.2f}%.")
    if daily_loss_pct >= max_daily_loss_pct:
        reasons.append(f"Daily loss {daily_loss_pct:.2f}% reached cap {max_daily_loss_pct:.2f}%.")

    max_pos = int(tcfg.get("max_open_positions", 5))
    open_ok = len(portfolio.state.get("open_positions", [])) < max_pos
    cash_ok = (action != "BUY") or ((entry * qty) <= float(portfolio.state.get("cash", 0.0)))
    money_control_ok = open_ok and cash_ok and qty > 0 and ("MoneyControlAgent" not in vetoed_by)
    if not open_ok:
        reasons.append(f"Open positions reached limit ({max_pos}).")
    if not cash_ok:
        reasons.append("Insufficient paper cash for position size.")

    gates = {
        "analysis_ok": analysis_ok,
        "risk_ok": risk_ok,
        "sl_target_ok": sl_target_ok,
        "money_control_ok": money_control_ok,
        "regime_ok": regime_ok,
        "emergency_stop_clear": emergency_clear,
        "paper_mode_locked": paper_locked_ok,
    }
    passed = all(gates.values()) and len(reasons) == 0
    gate_result = {
        "passed": passed,
        "paper_mode": True,
        "gates": gates,
        "risk_reward": rr,
        "trade_risk_usd": round(trade_risk_usd, 2),
        "trade_risk_pct": round(risk_pct, 3),
        "reasons": reasons,
    }
    decision_logger.log(
        "trading_safety_gate",
        f"validate:{proposal.get('symbol')}",
        "PASSED" if passed else "BLOCKED",
        gate_result,
    )
    return gate_result
