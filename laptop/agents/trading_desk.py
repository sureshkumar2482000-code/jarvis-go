"""9-Agent Trading Desk & Multi-Market Paper Consensus Engine for POOJA / JARVIS 10.0."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List

from agents.base import BaseAgent, OllamaClient
from config import load_config
from tools.logger import decision_logger
from tools.trading import PaperPortfolio, fetch_market_snapshot, validate_trade_safety


@dataclass
class AgentVote:
    agent: str
    vote: str  # BUY, SELL, SKIP
    confidence: float  # 0.0 - 1.0
    rationale: str
    veto: bool = False
    metrics: Dict[str, Any] | None = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "agent": self.agent,
            "vote": self.vote,
            "confidence": round(self.confidence, 3),
            "confidence_pct": int(round(self.confidence * 100)),
            "rationale": self.rationale,
            "veto": self.veto,
            "metrics": self.metrics or {},
        }


class TradingSpecialistAgent(BaseAgent):
    weight: float = 1.0

    def evaluate(self, snapshot: Dict[str, Any], portfolio: PaperPortfolio) -> AgentVote:
        raise NotImplementedError


class ScannerAgent(TradingSpecialistAgent):
    name = "ScannerAgent"
    role = "Multi-market trend & EMA breakout scanner"

    def evaluate(self, snapshot: Dict[str, Any], portfolio: PaperPortfolio) -> AgentVote:
        trend = snapshot["trend"]
        if trend == "UPTREND":
            return AgentVote(self.name, "BUY", 0.82, f"Bullish EMA alignment ({snapshot['price']} > EMA9 {snapshot['ema9']} >= EMA21 {snapshot['ema21']}).")
        if trend == "DOWNTREND":
            return AgentVote(self.name, "SELL", 0.78, f"Bearish EMA alignment ({snapshot['price']} < EMA9 {snapshot['ema9']} <= EMA21 {snapshot['ema21']}).")
        return AgentVote(self.name, "SKIP", 0.65, "Sideways EMA structure; waiting for clean breakout.")


class AnalyzerAgent(TradingSpecialistAgent):
    name = "AnalyzerAgent"
    role = "Technical momentum (RSI14 & 5-bar return)"

    def evaluate(self, snapshot: Dict[str, Any], portfolio: PaperPortfolio) -> AgentVote:
        rsi = snapshot["rsi14"]
        ret5 = snapshot["return_5d_pct"]
        if 45 <= rsi <= 70 and ret5 > 0.2:
            return AgentVote(self.name, "BUY", 0.83, f"Constructive bullish momentum (RSI14={rsi}, 5-bar={ret5}%).")
        if 28 <= rsi <= 48 and ret5 < -0.2:
            return AgentVote(self.name, "SELL", 0.77, f"Constructive bearish momentum (RSI14={rsi}, 5-bar={ret5}%).")
        if rsi > 76:
            return AgentVote(self.name, "SKIP", 0.84, f"Overbought RSI14={rsi}; avoid chasing.")
        return AgentVote(self.name, "SKIP", 0.62, f"Neutral momentum (RSI14={rsi}, 5-bar={ret5}%).")


class VolumeAgent(TradingSpecialistAgent):
    name = "VolumeAgent"
    role = "Volume expansion & derived order-flow confirmation"

    def evaluate(self, snapshot: Dict[str, Any], portfolio: PaperPortfolio) -> AgentVote:
        vr = snapshot["volume_ratio"]
        buy_pct = snapshot.get("order_flow", {}).get("buy_pct", 50.0)
        trend = snapshot["trend"]
        if trend == "UPTREND" and (vr >= 1.0 or buy_pct >= 54.0):
            return AgentVote(self.name, "BUY", 0.79, f"Order flow bullish ({buy_pct}% buy, vol={vr}x).")
        if trend == "DOWNTREND" and (vr >= 1.0 or buy_pct <= 46.0):
            return AgentVote(self.name, "SELL", 0.75, f"Order flow bearish ({100-buy_pct:.1f}% sell, vol={vr}x).")
        return AgentVote(self.name, "SKIP", 0.64, f"Balanced order flow ({buy_pct}% buy, vol={vr}x).")


class SentimentAgent(TradingSpecialistAgent):
    name = "SentimentAgent"
    role = "Short-term directional price sentiment"

    def evaluate(self, snapshot: Dict[str, Any], portfolio: PaperPortfolio) -> AgentVote:
        ret5 = snapshot["return_5d_pct"]
        chg = snapshot.get("change_pct", 0.0)
        if ret5 >= 0.4 or (ret5 > 0 and chg > 0.2):
            return AgentVote(self.name, "BUY", 0.76, f"Positive price sentiment (5-bar={ret5}%, last={chg}%).")
        if ret5 <= -0.4 or (ret5 < 0 and chg < -0.2):
            return AgentVote(self.name, "SELL", 0.73, f"Negative price sentiment (5-bar={ret5}%, last={chg}%).")
        return AgentVote(self.name, "SKIP", 0.59, f"Neutral sentiment (5-bar={ret5}%).")


class RegimeAgent(TradingSpecialistAgent):
    name = "RegimeAgent"
    role = "Volatility & market regime classifier"

    def evaluate(self, snapshot: Dict[str, Any], portfolio: PaperPortfolio) -> AgentVote:
        regime = snapshot["regime"]
        atr_pct = snapshot["atr_pct"]
        if regime == "HIGH_VOLATILITY":
            return AgentVote(self.name, "SKIP", 0.88, f"High volatility regime (ATR={atr_pct}%); vetoing entry.", veto=True)
        if regime == "TRENDING":
            vote = "BUY" if snapshot["trend"] == "UPTREND" else "SELL"
            return AgentVote(self.name, vote, 0.81, f"Clean TRENDING regime (ATR={atr_pct}%).")
        return AgentVote(self.name, "SKIP", 0.67, f"Range-bound regime (ATR={atr_pct}%).")


class NewsAgent(TradingSpecialistAgent):
    name = "NewsAgent"
    role = "Local Ollama risk & context reviewer"

    def evaluate(self, snapshot: Dict[str, Any], portfolio: PaperPortfolio) -> AgentVote:
        prompt = (
            f"Market: {snapshot.get('market_group')} {snapshot['symbol']}, Price: {snapshot['price']}, "
            f"Trend: {snapshot['trend']}, Regime: {snapshot['regime']}, RSI14: {snapshot['rsi14']}, "
            f"ATR%: {snapshot['atr_pct']}, 5-bar%: {snapshot['return_5d_pct']}. "
            'Reply JSON only: {"vote":"BUY|SELL|SKIP","confidence":0.0-1.0,"rationale":"short reason"}.'
        )
        res = self.ask_llm(
            "You are NewsAgent on a conservative local trading desk. Output compact JSON only.",
            prompt,
            max_tokens=90,
            temperature=0.1,
        )
        parsed = self.parse_json_object(res.get("content", "")) if res.get("ok") else None
        if parsed and str(parsed.get("vote", "")).upper() in ("BUY", "SELL", "SKIP"):
            vote = str(parsed["vote"]).upper()
            conf = max(0.1, min(0.95, float(parsed.get("confidence", 0.65))))
            return AgentVote(self.name, vote, conf, str(parsed.get("rationale", "Ollama review"))[:160])
        return AgentVote(self.name, "SKIP", 0.60, "No live news feed; neutral conservative stance.")


class ExitAgent(TradingSpecialistAgent):
    name = "ExitAgent"
    role = "ATR stop-loss & take-profit planner (R:R >= 2.0)"

    def evaluate(self, snapshot: Dict[str, Any], portfolio: PaperPortfolio) -> AgentVote:
        price = float(snapshot["price"])
        atr = max(float(snapshot["atr14"]), round(price * 0.008, 4))
        min_rr = float(self.cfg.get("trading", {}).get("min_risk_reward", 2.0))
        rr_mult = max(min_rr, 2.2)
        if snapshot["trend"] == "UPTREND":
            sl = round(price - 1.5 * atr, 4)
            tp = round(price + 1.5 * atr * rr_mult, 4)
            return AgentVote(self.name, "BUY", 0.82, f"BUY bracket: SL={sl}, TP={tp} (R:R {rr_mult:.1f}).", metrics={"stop_loss": sl, "target_price": tp})
        if snapshot["trend"] == "DOWNTREND":
            sl = round(price + 1.5 * atr, 4)
            tp = round(price - 1.5 * atr * rr_mult, 4)
            return AgentVote(self.name, "SELL", 0.78, f"SELL bracket: SL={sl}, TP={tp} (R:R {rr_mult:.1f}).", metrics={"stop_loss": sl, "target_price": tp})
        return AgentVote(self.name, "SKIP", 0.70, "No directional exit bracket.", metrics={"stop_loss": 0.0, "target_price": 0.0})


class RiskAgent(TradingSpecialistAgent):
    name = "RiskAgent"
    role = "Per-trade risk & daily drawdown protector"

    def evaluate(self, snapshot: Dict[str, Any], portfolio: PaperPortfolio) -> AgentVote:
        tcfg = self.cfg.get("trading", {})
        equity = max(float(portfolio.state.get("equity", 100000.0)), 1.0)
        daily_pnl = float(portfolio.state.get("daily_pnl", 0.0))
        daily_loss_pct = (-min(daily_pnl, 0.0) / equity) * 100.0
        max_daily = float(tcfg.get("max_daily_loss_pct", 3.0))
        if daily_loss_pct >= max_daily:
            return AgentVote(self.name, "SKIP", 0.99, f"Daily loss cap reached ({daily_loss_pct:.2f}% >= {max_daily}%).", veto=True)
        if snapshot["atr_pct"] > 5.0:
            return AgentVote(self.name, "SKIP", 0.90, f"Excessive ATR risk ({snapshot['atr_pct']}%).", veto=True)
        vote = "BUY" if snapshot["trend"] == "UPTREND" else ("SELL" if snapshot["trend"] == "DOWNTREND" else "SKIP")
        return AgentVote(self.name, vote, 0.82, f"Risk clear (daily loss {daily_loss_pct:.2f}% < {max_daily}%).")


class MoneyControlAgent(TradingSpecialistAgent):
    name = "MoneyControlAgent"
    role = "Position sizing & capital exposure controller"

    def evaluate(self, snapshot: Dict[str, Any], portfolio: PaperPortfolio) -> AgentVote:
        tcfg = self.cfg.get("trading", {})
        max_pos = int(tcfg.get("max_open_positions", 5))
        open_count = len(portfolio.state.get("open_positions", []))
        if open_count >= max_pos:
            return AgentVote(self.name, "SKIP", 0.95, f"Max open positions reached ({open_count}/{max_pos}).", veto=True, metrics={"quantity": 0})

        equity = float(portfolio.state.get("equity", 100000.0))
        cash = float(portfolio.state.get("cash", equity))
        max_risk_pct = float(tcfg.get("max_risk_per_trade_pct", 1.0))
        price = max(float(snapshot["price"]), 0.0001)
        atr = max(float(snapshot["atr14"]), round(price * 0.008, 4))
        risk_per_unit = 1.5 * atr
        max_risk_usd = equity * (max_risk_pct / 100.0)

        # Support fractional sizing for high-priced assets like BTC-USD or indices
        is_fractional = snapshot.get("market_group") == "CRYPTO" or price > 5000
        raw_qty = min(max_risk_usd / max(risk_per_unit, 1e-6), (cash * 0.2) / price)
        qty = round(raw_qty, 4) if is_fractional else float(int(raw_qty))

        if qty <= 0:
            return AgentVote(self.name, "SKIP", 0.90, "Safe position size is 0.", veto=True, metrics={"quantity": 0})
        vote = "BUY" if snapshot["trend"] == "UPTREND" else ("SELL" if snapshot["trend"] == "DOWNTREND" else "SKIP")
        return AgentVote(
            self.name,
            vote,
            0.84,
            f"Sized {qty} units (<= {max_risk_pct}% risk, open {open_count}/{max_pos}).",
            metrics={"quantity": qty},
        )


class TradingConsensusEngine:
    def __init__(self, ollama: OllamaClient | None = None, cfg: Dict[str, Any] | None = None) -> None:
        self.cfg = cfg or load_config()
        self.ollama = ollama or OllamaClient(self.cfg)
        self.portfolio = PaperPortfolio(cfg=self.cfg)
        self.agents: List[TradingSpecialistAgent] = [
            ScannerAgent(self.ollama, self.cfg),
            AnalyzerAgent(self.ollama, self.cfg),
            VolumeAgent(self.ollama, self.cfg),
            SentimentAgent(self.ollama, self.cfg),
            RegimeAgent(self.ollama, self.cfg),
            NewsAgent(self.ollama, self.cfg),
            ExitAgent(self.ollama, self.cfg),
            RiskAgent(self.ollama, self.cfg),
            MoneyControlAgent(self.ollama, self.cfg),
        ]

    def analyze(
        self,
        symbol: str,
        execute_paper_if_approved: bool = False,
        auto_paper_trade: bool = False,
        interval: str = "1d",
    ) -> Dict[str, Any]:
        snapshot = fetch_market_snapshot(symbol, interval=interval)
        votes: List[AgentVote] = []
        for agent in self.agents:
            v = agent.evaluate(snapshot, self.portfolio)
            votes.append(v)
            decision_logger.log("trading_desk", f"vote:{agent.name}:{snapshot['symbol']}", v.vote, v.to_dict())

        score_map = {"BUY": 0.0, "SELL": 0.0, "SKIP": 0.0}
        for v in votes:
            score_map[v.vote] += v.confidence
        total_conf = sum(score_map.values()) or 1.0
        best_action = max(score_map, key=lambda k: score_map[k])
        consensus_score = round(score_map[best_action] / total_conf, 3)

        vetoed_by = [v.agent for v in votes if v.veto]
        final_action = "SKIP" if vetoed_by else best_action

        exit_metrics = next((v.metrics for v in votes if v.agent == "ExitAgent" and v.metrics), {}) or {}
        mc_metrics = next((v.metrics for v in votes if v.agent == "MoneyControlAgent" and v.metrics), {}) or {}

        proposal = {
            "symbol": snapshot["symbol"],
            "market_group": snapshot.get("market_group", "EQUITY"),
            "regime": snapshot.get("regime", "RANGE_BOUND"),
            "action": final_action,
            "consensus_score": consensus_score,
            "consensus_pct": int(round(consensus_score * 100)),
            "vote_counts": {
                "BUY": sum(1 for v in votes if v.vote == "BUY"),
                "SELL": sum(1 for v in votes if v.vote == "SELL"),
                "SKIP": sum(1 for v in votes if v.vote == "SKIP"),
            },
            "vetoed_by": vetoed_by,
            "entry_price": snapshot["price"],
            "stop_loss": float(exit_metrics.get("stop_loss", 0.0)),
            "target_price": float(exit_metrics.get("target_price", 0.0)),
            "quantity": float(mc_metrics.get("quantity", 0.0)),
            "source": snapshot.get("source"),
            "tradable": snapshot.get("tradable", snapshot.get("source") == "yahoo_live"),
        }

        safety_gate = validate_trade_safety(proposal, self.portfolio, self.cfg)
        should_exec = bool(execute_paper_if_approved or auto_paper_trade)
        executed_paper_trade = None
        if (
            should_exec
            and self.cfg.get("trading", {}).get("paper_mode", True)
            and not self.cfg.get("trading", {}).get("allow_live_trading", False)
            and self.cfg.get("trading", {}).get("auto_trade_enabled", True)
            and safety_gate["passed"]
        ):
            trade_record = {
                "mode": "PAPER",
                "symbol": proposal["symbol"],
                "market_group": proposal["market_group"],
                "action": proposal["action"],
                "quantity": proposal["quantity"],
                "entry_price": proposal["entry_price"],
                "stop_loss": proposal["stop_loss"],
                "target_price": proposal["target_price"],
                "risk_reward": safety_gate["risk_reward"],
                "consensus_score": proposal["consensus_score"],
                "consensus_pct": proposal["consensus_pct"],
            }
            executed_paper_trade = self.portfolio.record_paper_trade(trade_record)

        result = {
            "paper_mode": True,
            "snapshot": snapshot,
            "proposal": proposal,
            "safety_gate": safety_gate,
            "executed_paper_trade": executed_paper_trade,
            "portfolio": self.portfolio.summary(),
            "votes": [v.to_dict() for v in votes],
        }
        decision_logger.log(
            "trading_consensus",
            f"decision:{snapshot['symbol']}",
            "PAPER_EXECUTED" if executed_paper_trade else proposal["action"],
            {
                "consensus_score": consensus_score,
                "consensus_pct": proposal["consensus_pct"],
                "safety_passed": safety_gate["passed"],
                "vetoed_by": vetoed_by,
                "reasons": safety_gate["reasons"],
            },
        )
        return result
