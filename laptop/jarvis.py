"""JARVIS 10.0 Ultimate — Main CLI & Rich Interactive Dashboard."""
from __future__ import annotations

import argparse
import json
import sys

# Ensure UTF-8 output on Windows consoles for Tamil + Rich symbols
for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from agents.master import MasterAgent
from tools.logger import DECISIONS_LOG

console = Console()


def print_status(master: MasterAgent) -> None:
    st = master.system_status()
    res = st["resources"]
    gpu = res.get("gpu", {})
    gpu_str = (
        f"{gpu['name']} ({gpu['vram_used_mb']}/{gpu['vram_total_mb']} MB, {gpu['utilization_pct']}%)"
        if gpu.get("available")
        else "Unavailable"
    )
    table = Table(title="JARVIS 10.0 Ultimate — System Status", show_header=True)
    table.add_column("Subsystem", style="cyan")
    table.add_column("Details", style="white")
    table.add_row("Emergency Stop", "ACTIVE (STOP.flag)" if st["emergency_stop"] else "OFF (Ready)")
    table.add_row("Ollama", f"{'ONLINE' if st['ollama_online'] else 'OFFLINE'} | Model: {st['active_model']}")
    table.add_row("CPU / RAM", f"CPU {res['cpu_pct']}% | RAM {res['ram_used_gb']}/{res['ram_total_gb']} GB ({res['ram_pct']}%) | Status: {res['status']}")
    table.add_row("Disk / GPU", f"Free Disk: {res['disk_free_gb']} GB | GPU: {gpu_str}")
    table.add_row("Memory RAG", f"{st['memory']['backend']} | Long-term: {st['memory']['long_term_count']} | Short-term: {st['memory']['short_term_count']}")
    pf = st["portfolio"]
    table.add_row("Paper Portfolio", f"Cash USD {pf['cash']} | Equity USD {pf['equity']} | Open: {pf['open_positions_count']} | Trades: {pf['total_trades']}")
    console.print(table)


def print_trade_result(res: dict) -> None:
    prop = res["proposal"]
    gate = res["safety_gate"]
    snap = res["snapshot"]
    table = Table(title=f"9-Agent Trading Desk (PAPER MODE) — {prop['symbol']} @ USD {snap['price']} ({snap['source']})")
    table.add_column("Agent", style="cyan")
    table.add_column("Vote", style="bold")
    table.add_column("Conf")
    table.add_column("Veto")
    table.add_column("Rationale")
    for v in res["votes"]:
        table.add_row(v["agent"], v["vote"], f"{v['confidence']:.2f}", "YES" if v["veto"] else "-", v["rationale"])
    console.print(table)
    summary = (
        f"Consensus: {prop['action']} (score={prop['consensus_score']}, votes={prop['vote_counts']})\n"
        f"Plan: Entry={prop['entry_price']}, SL={prop['stop_loss']}, Target={prop['target_price']}, Qty={prop['quantity']}\n"
        f"Safety Gate: {'PASSED' if gate['passed'] else 'BLOCKED'} (R:R={gate['risk_reward']}, Risk={gate['trade_risk_pct']}%)\n"
        f"Reasons: {', '.join(gate['reasons']) if gate['reasons'] else 'All risk, SL, target, and money-control gates satisfied.'}\n"
        f"Paper Trade Executed: {'YES' if res['executed_paper_trade'] else 'NO (dry-run / gated)'}"
    )
    console.print(Panel(summary, title="Trading Consensus & Safety Gate", border_style="green" if gate["passed"] else "yellow"))


def run_smoke_test(master: MasterAgent) -> int:
    console.print(Panel("Running JARVIS 10.0 Ultimate End-to-End Smoke Test (Paper Mode / Read-Only UI)", style="bold cyan"))
    results = {}

    # 1. Resource Governor
    res_snap = master.governor.snapshot()
    results["resource_governor"] = {
        "ok": res_snap["ram_total_gb"] > 0,
        "status": res_snap["status"],
        "cpu_pct": res_snap["cpu_pct"],
        "ram_used_gb": res_snap["ram_used_gb"],
        "ram_total_gb": res_snap["ram_total_gb"],
        "gpu": res_snap["gpu"].get("name", "N/A"),
    }
    print(f"[1/5] Resource Governor: OK | CPU={res_snap['cpu_pct']}% RAM={res_snap['ram_used_gb']}/{res_snap['ram_total_gb']}GB GPU={res_snap['gpu'].get('name', 'N/A')}")

    # 2. Local RAG Memory
    mem_id = master.memory.remember(
        "Suresh prefers local-first Tamil and English JARVIS with paper trading first and strict risk controls.",
        category="preferences",
    )
    recalled = master.memory.recall("Tamil paper trading preferences", top_k=2)
    results["memory"] = {"ok": bool(recalled), "backend": master.memory.backend, "saved_id": mem_id, "top_match": recalled[0]["content"] if recalled else ""}
    print(f"[2/5] Local RAG Memory ({master.memory.backend}): {'OK' if recalled else 'FAIL'} | saved_id={mem_id} | recalled={len(recalled)}")

    # 3. Safe Read-Only Computer Control
    ui_snap = master.computer.snapshot()
    scr = ui_snap["screen"]
    wins = ui_snap["windows"]
    results["computer_control"] = {
        "ok": ui_snap["ok"],
        "resolution": f"{scr.get('width', '?')}x{scr.get('height', '?')}",
        "active_window": ui_snap["active_window"],
        "windows_backend": wins.get("backend"),
        "windows_count": wins.get("count", 0),
    }
    print(f"[3/5] Computer Control (Read-Only): {'OK' if ui_snap['ok'] else 'WARN'} | Screen={results['computer_control']['resolution']} | Backend={wins.get('backend')} | OpenWindows={wins.get('count', 0)}")

    # 4. Local Ollama Bilingual Chat (English + Tamil)
    en_res = master.chat("Reply in one short sentence confirming you are JARVIS 10.0 running locally on Ollama.")
    ta_res = master.chat("வணக்கம் ஜார்விஸ்! நீ தமிழ் மற்றும் ஆங்கிலத்தில் உள்ளூரில் இயங்குகிறாயா? ஒரு வரியில் பதில் சொல்.")
    results["ollama_en"] = {"ok": en_res["ok"], "model": en_res.get("model"), "reply": en_res["reply"]}
    results["ollama_ta"] = {"ok": ta_res["ok"], "model": ta_res.get("model"), "reply": ta_res["reply"]}
    print(f"[4/5] Ollama EN ({en_res.get('model')}): {'OK' if en_res['ok'] else 'FAIL'} -> {en_res['reply'][:160]}")
    print(f"[4/5] Ollama TA ({ta_res.get('model')}): {'OK' if ta_res['ok'] else 'FAIL'} -> {ta_res['reply'][:160]}")

    # 5. Paper-Mode 9-Agent Trading Desk Dry-Run + Decision Log Verification
    trade_res = master.trading.analyze("AAPL", execute_paper_if_approved=False)
    log_exists = DECISIONS_LOG.exists() and DECISIONS_LOG.stat().st_size > 0
    results["trading_desk"] = {
        "ok": len(trade_res["votes"]) == 9 and log_exists,
        "symbol": trade_res["proposal"]["symbol"],
        "source": trade_res["snapshot"]["source"],
        "price": trade_res["snapshot"]["price"],
        "action": trade_res["proposal"]["action"],
        "consensus_score": trade_res["proposal"]["consensus_score"],
        "safety_passed": trade_res["safety_gate"]["passed"],
        "decisions_log_bytes": DECISIONS_LOG.stat().st_size if DECISIONS_LOG.exists() else 0,
    }
    print(
        f"[5/5] Trading Desk (9 agents, paper dry-run): {'OK' if results['trading_desk']['ok'] else 'FAIL'} | "
        f"{trade_res['proposal']['symbol']} @ {trade_res['snapshot']['price']} -> {trade_res['proposal']['action']} "
        f"(score={trade_res['proposal']['consensus_score']}, gate={'PASS' if trade_res['safety_gate']['passed'] else 'BLOCKED'}) | "
        f"decisions.jsonl={results['trading_desk']['decisions_log_bytes']} bytes"
    )

    all_ok = all(results[k]["ok"] for k in ("resource_governor", "memory", "computer_control", "ollama_en", "ollama_ta", "trading_desk"))
    print("SMOKE_TEST_JSON=" + json.dumps({"all_ok": all_ok, "results": results}, ensure_ascii=False))
    return 0 if all_ok else 1


def interactive_loop(master: MasterAgent) -> None:
    console.print(
        Panel(
            "JARVIS 10.0 Ultimate — Local-First Personal AI OS (Tamil + English)\n"
            "Commands: /status, /trade <SYMBOL>, /screen, /memory <query>, /remember <text>, /voice, /stop, /resume, /api, /help, /quit",
            title="Welcome, Suresh",
            border_style="cyan",
        )
    )
    while True:
        try:
            raw = input("\nJARVIS> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nShutting down JARVIS 10.0.")
            break
        if not raw:
            continue
        if raw in ("/quit", "/exit"):
            break
        if raw == "/help":
            print("/status | /trade <SYMBOL> | /screen | /memory <query> | /remember <fact> | /voice | /stop | /resume | /api | /quit")
            continue
        if raw == "/status":
            print_status(master)
            continue
        if raw.startswith("/trade"):
            parts = raw.split()
            sym = parts[1] if len(parts) > 1 else "AAPL"
            exec_paper = "--paper-exec" in parts
            print_trade_result(master.trading.analyze(sym, execute_paper_if_approved=exec_paper))
            continue
        if raw == "/screen":
            console.print_json(data=master.computer.snapshot())
            continue
        if raw.startswith("/remember "):
            fact = raw[len("/remember "):].strip()
            mid = master.memory.remember(fact, category="user_note")
            print(f"Saved to local RAG memory (id={mid}).")
            continue
        if raw.startswith("/memory"):
            q = raw[len("/memory"):].strip() or "JARVIS"
            hits = master.memory.recall(q, top_k=5)
            console.print_json(data=hits)
            continue
        if raw == "/voice":
            console.print_json(data=master.voice.status())
            continue
        if raw == "/stop":
            console.print_json(data=master.toggle_stop(True, "CLI /stop"))
            continue
        if raw == "/resume":
            console.print_json(data=master.toggle_stop(False, "CLI /resume"))
            continue
        if raw == "/api":
            from api_server import run_server
            print("Starting local FastAPI companion server on http://127.0.0.1:8765 ...")
            run_server()
            continue

        res = master.chat(raw)
        console.print(Panel(res["reply"], title=f"JARVIS ({res.get('model')} | {res['lang']})", border_style="blue"))


def main() -> int:
    parser = argparse.ArgumentParser(description="JARVIS 10.0 Ultimate Local AI OS")
    parser.add_argument("--ask", type=str, help="Ask JARVIS a single question (English or Tamil)")
    parser.add_argument("--trade-test", nargs="?", const="AAPL", help="Run 9-agent paper trading analysis on a symbol")
    parser.add_argument("--smoke-test", action="store_true", help="Run full end-to-end verification suite")
    parser.add_argument("--api", action="store_true", help="Start local FastAPI companion server")
    args = parser.parse_args()

    master = MasterAgent()
    if args.smoke_test:
        return run_smoke_test(master)
    if args.ask:
        res = master.chat(args.ask)
        print(res["reply"])
        return 0 if res["ok"] else 1
    if args.trade_test:
        print_trade_result(master.trading.analyze(args.trade_test, execute_paper_if_approved=False))
        return 0
    if args.api:
        from api_server import run_server
        run_server()
        return 0

    interactive_loop(master)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
