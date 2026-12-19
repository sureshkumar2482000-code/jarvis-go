"""Safety checks that do not need Ollama or a live market."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.trading import PaperPortfolio, fetch_candles, validate_trade_safety  # noqa: E402


class SafetyTests(unittest.TestCase):
    def test_offline_quote_is_not_tradable(self) -> None:
        chart = fetch_candles("SYMBOL-THAT-DOES-NOT-EXIST-XYZ", interval="1d")
        self.assertNotEqual(chart.get("source"), "yahoo_live")
        self.assertFalse(chart.get("tradable", True))

    def test_offline_source_blocks_paper_trade(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            portfolio = PaperPortfolio(path=Path(tmp) / "paper.json")
            proposal = {
                "symbol": "TEST",
                "action": "BUY",
                "consensus_score": 0.9,
                "vetoed_by": [],
                "entry_price": 100.0,
                "stop_loss": 95.0,
                "target_price": 112.0,
                "quantity": 1,
                "source": "offline",
                "tradable": False,
                "regime": "TRENDING",
            }
            gate = validate_trade_safety(proposal, portfolio)
            self.assertFalse(gate["passed"])
            self.assertTrue(any("OFFLINE" in reason for reason in gate["reasons"]))

    def test_sell_returns_paper_cash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            portfolio = PaperPortfolio(path=Path(tmp) / "paper.json")
            start = float(portfolio.state["cash"])
            portfolio.record_paper_trade(
                {"action": "SELL", "entry_price": 10.0, "quantity": 2, "symbol": "TEST"}
            )
            self.assertEqual(portfolio.state["cash"], start + 20.0)
            self.assertEqual(portfolio.state["equity"], start)


if __name__ == "__main__":
    unittest.main()
