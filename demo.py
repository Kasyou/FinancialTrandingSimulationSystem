#!/usr/bin/env python3
"""Demo script for the Financial Trading Simulation System.

Uses real market data (akshare) with simulated trading.
Demonstrates:
  1. Load cached data or download from akshare
  2. Run backtests with 3 strategies (MA Cross, RSI, Grid)
  3. Print performance comparison
  4. Save equity curve chart

Usage:
    python demo.py
"""

import os
import sys
from datetime import datetime

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))


def load_config() -> dict:
    config_path = os.path.join(os.path.dirname(__file__), "config", "settings.yaml")
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def main():
    config = load_config()
    print("=" * 60)
    print("  FINANCIAL TRADING SIMULATION SYSTEM")
    print("  Real market data + simulated trading")
    print("=" * 60)

    # ---- Step 1: Load data (cache first, then download) ----
    print("\n[Step 1] Loading market data...")

    from src.data_feed.akshare_feed import AkshareFeed
    from src.data_feed.cache import DataCache

    cache = DataCache(config["database"]["path"])
    feed = AkshareFeed(float(config["data_feed"].get("rate_limit_seconds", 1.5)))

    symbols = ["000001", "600000", "159919"]
    start_date = "20240101"
    end_date = datetime.now().strftime("%Y%m%d")
    loaded_symbols = []

    for sym in symbols:
        print(f"  {sym}...", end=" ", flush=True)
        df = cache.load_daily(sym, start_date, end_date)
        if not df.empty:
            print(f"cached ({len(df)} bars)")
            loaded_symbols.append(sym)
            cache.add_to_watchlist(sym)
            continue

        try:
            df = feed.fetch_daily(sym, start_date, end_date)
            if not df.empty:
                cache.store_daily(sym, df)
                cache.add_to_watchlist(sym)
                print(f"downloaded ({len(df)} bars)")
                loaded_symbols.append(sym)
            else:
                print("no data returned")
        except Exception as e:
            print(f"unavailable ({e})")

    if not loaded_symbols:
        # Fall back to any cached data
        watchlist = cache.get_watchlist()
        loaded_symbols = [w["symbol"] for w in watchlist]
        if not loaded_symbols:
            print("\n  No data available. Check your network connection to eastmoney.com")
            print("  and try: python -m src.cli.main add 000001")
            return
        print(f"\n  Using {len(loaded_symbols)} cached symbols: {loaded_symbols}")

    print(f"  Ready: {len(loaded_symbols)} symbols")

    # ---- Step 2: Run multiple strategies ----
    print("\n[Step 2] Running 3-strategy comparison...")

    from src.engine.backtest import BacktestEngine
    from src.strategy.ma_cross import MACrossStrategy
    from src.strategy.rsi import RSIStrategy
    from src.strategy.grid import GridStrategy

    strategies = [
        (MACrossStrategy, {"fast_period": 5, "slow_period": 20, "quantity_pct": 0.8}),
        (RSIStrategy, {"period": 14, "oversold": 30, "overbought": 70, "quantity_pct": 0.8}),
        (GridStrategy, {"grid_levels": 5, "grid_spacing_pct": 3.0, "quantity_pct": 0.5}),
    ]

    results = {}
    for strategy_cls, params in strategies:
        engine = BacktestEngine(config)
        engine.load_data(loaded_symbols, start_date, end_date, use_cache=True)
        metrics = engine.run(strategy_cls, params=params)
        name = strategy_cls.__name__
        results[name] = metrics
        print(f"  {name:<20}  Return: {metrics['total_return']:>8.2f}%  "
              f"Sharpe: {metrics['sharpe_ratio']:>6.2f}  "
              f"MaxDD: {metrics['max_drawdown']:>7.2f}%  "
              f"Trades: {metrics['total_trades']:>4}  "
              f"WinRate: {metrics['win_rate']:>5.1f}%")

    # ---- Step 3: Print best strategy details ----
    print("\n[Step 3] Best strategy detailed report...")
    best_name = max(results, key=lambda k: results[k]["sharpe_ratio"])
    best_cls = {
        "MACrossStrategy": MACrossStrategy,
        "RSIStrategy": RSIStrategy,
        "GridStrategy": GridStrategy,
    }[best_name]
    best_params = {
        "MACrossStrategy": {"fast_period": 5, "slow_period": 20, "quantity_pct": 0.8},
        "RSIStrategy": {"period": 14, "oversold": 30, "overbought": 70, "quantity_pct": 0.8},
        "GridStrategy": {"grid_levels": 5, "grid_spacing_pct": 3.0, "quantity_pct": 0.5},
    }[best_name]

    engine = BacktestEngine(config)
    engine.load_data(loaded_symbols, start_date, end_date, use_cache=True)
    engine.run(best_cls, params=best_params)
    print(engine.get_summary_report())

    # ---- Step 4: Save chart ----
    print("\n[Step 4] Saving equity curve chart...")
    chart_path = os.path.join(os.path.dirname(__file__), "data", "backtest_result.png")
    os.makedirs(os.path.dirname(chart_path), exist_ok=True)
    try:
        engine.plot(save_path=chart_path)
    except Exception as e:
        print(f"  Chart save skipped (display server may not be available): {e}")

    # ---- Done ----
    print("\n" + "=" * 60)
    print("  DEMO COMPLETE")
    print("=" * 60)
    print(f"""
Next steps:
  CLI backtest:  python -m src.cli.main backtest --strategy macross --start 2024-01-01 --end 2025-12-31
  Add symbol:    python -m src.cli.main add 000001
  View status:   python -m src.cli.main status
  Manual trade:  python -m src.cli.main order 000001 buy 1000
""")


if __name__ == "__main__":
    main()
