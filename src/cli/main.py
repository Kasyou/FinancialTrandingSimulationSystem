"""CLI entry point for the Financial Trading System.

Commands:
    init                      Initialize config and database
    add <symbol> [<name>]      Add symbol to watchlist
    remove <symbol>            Remove symbol from watchlist
    list                       List watchlist symbols
    backtest --strategy <name> --start <date> --end <date> [--symbols ...]
    sim start [--strategy <name>] [--interval <seconds>]
    sim stop
    status                     Show account and positions
    order <symbol> buy|sell <quantity> [--price <price>]
    risk report                Generate risk report
"""

import argparse
import os
import sys
from pathlib import Path

import yaml


def _load_config(config_path: str) -> dict:
    path = Path(config_path)
    if not path.exists():
        print(f"Config file not found: {config_path}. Run 'init' first.")
        sys.exit(1)
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


# ---- Global state (initialized per command) ----
_config: dict | None = None
_account = None
_broker = None
_risk = None
_simulation = None


def _get_project_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def cmd_init(args):
    """Initialize config and database."""
    root = _get_project_root()
    config_path = os.path.join(root, "config", "settings.yaml")

    # Ensure directories exist
    os.makedirs(os.path.join(root, "data"), exist_ok=True)
    os.makedirs(os.path.join(root, "config"), exist_ok=True)

    # If config already exists, skip
    if os.path.exists(config_path):
        print("Config already exists. No changes made.")
    else:
        print(f"Config found at: {config_path}")

    # Initialize database
    from ..data_feed.cache import DataCache
    db_path = os.path.join(root, "data", "trading.db")
    DataCache(db_path)
    print(f"Initialized: config={config_path}, database={db_path}")
    print("Ready to use. Add symbols with: add <symbol>")


def cmd_add(args):
    """Add a symbol to the watchlist."""
    config = _load_config(os.path.join(_get_project_root(), "config", "settings.yaml"))
    from ..data_feed.cache import DataCache
    from ..data_feed.akshare_feed import AkshareFeed

    cache = DataCache(config["database"]["path"])
    cache.add_to_watchlist(args.symbol, args.name or "")

    # Try to fetch data immediately
    feed = AkshareFeed(float(config["data_feed"].get("rate_limit_seconds", 1.0)))
    from datetime import datetime
    end = datetime.now().strftime("%Y%m%d")
    start = f"{datetime.now().year - 2}0101"
    df = feed.fetch_daily(args.symbol, start, end)
    if not df.empty:
        cache.store_daily(args.symbol, df)
        print(f"Added {args.symbol} ({len(df)} bars cached, {df['date'].iloc[0].date()} ~ {df['date'].iloc[-1].date()})")
    else:
        print(f"Added {args.symbol} (no data fetched - check symbol format)")


def cmd_remove(args):
    """Remove a symbol from the watchlist."""
    config = _load_config(os.path.join(_get_project_root(), "config", "settings.yaml"))
    from ..data_feed.cache import DataCache
    cache = DataCache(config["database"]["path"])
    cache.remove_from_watchlist(args.symbol)
    print(f"Removed {args.symbol} from watchlist")


def cmd_list(args):
    """List watchlist symbols."""
    config = _load_config(os.path.join(_get_project_root(), "config", "settings.yaml"))
    from ..data_feed.cache import DataCache
    cache = DataCache(config["database"]["path"])
    items = cache.get_watchlist()
    if not items:
        print("Watchlist is empty. Add symbols with: add <symbol>")
        return
    print(f"{'Symbol':<12} {'Name':<20} {'Added':<20}")
    print("-" * 52)
    for item in items:
        print(f"{item['symbol']:<12} {item['name']:<20} {item['added_at']:<20}")


def cmd_backtest(args):
    """Run a backtest."""
    config = _load_config(os.path.join(_get_project_root(), "config", "settings.yaml"))
    from ..engine.backtest import BacktestEngine
    from ..strategy.ma_cross import MACrossStrategy
    from ..strategy.rsi import RSIStrategy
    from ..strategy.grid import GridStrategy

    # Map strategy names to classes
    strategy_map = {
        "macross": MACrossStrategy,
        "ma_cross": MACrossStrategy,
        "rsi": RSIStrategy,
        "grid": GridStrategy,
    }

    strategy_cls = strategy_map.get(args.strategy.lower())
    if not strategy_cls:
        print(f"Unknown strategy: {args.strategy}")
        print(f"Available: {', '.join(strategy_map.keys())}")
        return

    # Get symbols from args or watchlist
    symbols = args.symbols
    if not symbols:
        from ..data_feed.cache import DataCache
        cache = DataCache(config["database"]["path"])
        items = cache.get_watchlist()
        symbols = [i["symbol"] for i in items]

    if not symbols:
        print("No symbols specified. Use --symbols or add symbols to watchlist.")
        return

    start = args.start.replace("-", "")[:8]
    end = args.end.replace("-", "")[:8]

    print(f"Running backtest: strategy={args.strategy}, symbols={symbols}, {start} ~ {end}")

    engine = BacktestEngine(config)
    engine.load_data(symbols, start, end)

    # Parse strategy params
    params = {}
    if args.params:
        for p in args.params.split(","):
            k, v = p.split("=")
            params[k.strip()] = float(v.strip())

    metrics = engine.run(strategy_cls, params)
    print(engine.get_summary_report())

    if not args.no_plot:
        engine.plot()


def cmd_sim_start(args):
    """Start live simulation."""
    config = _load_config(os.path.join(_get_project_root(), "config", "settings.yaml"))
    from ..engine.simulation import SimulationEngine
    from ..strategy.ma_cross import MACrossStrategy
    from ..strategy.rsi import RSIStrategy
    from ..strategy.grid import GridStrategy

    strategy_map = {
        "macross": MACrossStrategy,
        "ma_cross": MACrossStrategy,
        "rsi": RSIStrategy,
        "grid": GridStrategy,
    }

    strategy_cls = strategy_map.get(
        (args.strategy or "macross").lower(), MACrossStrategy
    )

    from ..data_feed.cache import DataCache
    cache = DataCache(config["database"]["path"])
    items = cache.get_watchlist()
    symbols = [i["symbol"] for i in items]

    if not symbols:
        print("No symbols in watchlist. Run 'add <symbol>' first.")
        return

    global _simulation
    _simulation = SimulationEngine(config)
    _simulation.add_symbols(symbols)

    interval = args.interval or 60
    print(f"Starting simulation: {len(symbols)} symbols, strategy={strategy_cls.__name__}, interval={interval}s")
    print("Press Ctrl+C to stop.")
    _simulation.start(strategy_cls, interval_seconds=interval)


def cmd_sim_stop(args):
    """Stop live simulation."""
    global _simulation
    if _simulation:
        _simulation.stop()
        print("Simulation stopped.")
    else:
        print("No simulation running.")


def cmd_status(args):
    """Show account and position status."""
    config = _load_config(os.path.join(_get_project_root(), "config", "settings.yaml"))
    from ..broker.simulated import SimulatedBroker
    from ..portfolio.account import Account

    broker = SimulatedBroker(config)
    account = Account(broker)

    summary = account.get_summary()
    print(f"\n{'='*50}")
    print(f"  ACCOUNT STATUS")
    print(f"{'='*50}")
    print(f"  Cash:           CNY {summary['cash']:>12,.2f}")
    print(f"  Position Value: CNY {summary['position_value']:>12,.2f}")
    print(f"  Total Value:    CNY {summary['total_value']:>12,.2f}")
    print(f"  P&L:            CNY {summary['pnl']:>12,.2f}  ({summary['pnl_pct']:.2f}%)")
    print(f"  Trade Count:    {summary['trade_count']:>12}")

    positions = summary.get("positions", [])
    if positions:
        print(f"\n  POSITIONS ({len(positions)}):")
        print(f"  {'Symbol':<10} {'Qty':>8} {'Avail':>8} {'AvgCost':>10} {'Price':>10} {'MktVal':>12} {'P&L':>10} {'P&L%':>8}")
        print(f"  {'-'*76}")
        for p in positions:
            print(
                f"  {p['symbol']:<10} {p['quantity']:>8} {p['available']:>8} "
                f"CNY {p['avg_cost']:>9.2f} CNY {p['market_price']:>9.2f} "
                f"CNY {p['market_value']:>11,.2f} CNY {p['unrealized_pnl']:>9,.2f} "
                f"{p['unrealized_pnl_pct']:>7.2f}%"
            )
    else:
        print("\n  POSITIONS: (none)")

    # Also show risk report
    from ..risk.manager import RiskManager, RiskLimits
    risk = RiskManager(RiskLimits.from_config(config["risk"]))
    print(f"\n{risk.generate_report()}")


def cmd_order(args):
    """Place a manual order."""
    config = _load_config(os.path.join(_get_project_root(), "config", "settings.yaml"))
    from ..broker.simulated import SimulatedBroker
    from ..broker.types import Order, OrderSide, OrderType
    from ..portfolio.account import Account

    broker = SimulatedBroker(config)
    account = Account(broker)

    side = OrderSide.BUY if args.side.lower() == "buy" else OrderSide.SELL
    price = args.price or 0.0

    if side == OrderSide.BUY:
        result = account.buy(args.symbol, args.quantity, price)
    else:
        result = account.sell(args.symbol, args.quantity, price)

    if result.status.value == "filled":
        print(f"Order FILLED: {side.value.upper()} {args.symbol} x{result.filled_quantity} @ CNY {result.fill_price:.2f}")
        print(f"  Fee: CNY {result.fee:.2f}")
        print(f"  Cash remaining: CNY {broker.get_account_summary()['cash']:,.2f}")
    else:
        print(f"Order {result.status.value.upper()}: {result.reject_reason}")


def cmd_risk_report(args):
    """Generate risk management report."""
    config = _load_config(os.path.join(_get_project_root(), "config", "settings.yaml"))
    from ..risk.manager import RiskManager, RiskLimits
    risk = RiskManager(RiskLimits.from_config(config["risk"]))
    print(risk.generate_report())


def main():
    parser = argparse.ArgumentParser(
        description="Financial Trading Simulation System",
        prog="trader",
    )
    sub = parser.add_subparsers(dest="command", help="Available commands")

    # init
    sub.add_parser("init", help="Initialize config and database")

    # add
    p_add = sub.add_parser("add", help="Add symbol to watchlist")
    p_add.add_argument("symbol", help="Stock/fund code (e.g., 000001)")
    p_add.add_argument("name", nargs="?", default="", help="Optional display name")

    # remove
    p_rm = sub.add_parser("remove", help="Remove symbol from watchlist")
    p_rm.add_argument("symbol")

    # list
    sub.add_parser("list", help="List watchlist symbols")

    # backtest
    p_bt = sub.add_parser("backtest", help="Run a backtest")
    p_bt.add_argument("--strategy", "-s", required=True,
                      help="Strategy name: macross, rsi, grid")
    p_bt.add_argument("--start", required=True, help="Start date (YYYY-MM-DD or YYYYMMDD)")
    p_bt.add_argument("--end", required=True, help="End date (YYYY-MM-DD or YYYYMMDD)")
    p_bt.add_argument("--symbols", nargs="*", help="Symbols to backtest (default: all in watchlist)")
    p_bt.add_argument("--params", help="Strategy params as key=val,key=val")
    p_bt.add_argument("--no-plot", action="store_true", help="Skip plotting chart")

    # sim
    p_sim = sub.add_parser("sim", help="Simulation control")
    sim_sub = p_sim.add_subparsers(dest="sim_cmd")
    p_sim_start = sim_sub.add_parser("start", help="Start live simulation")
    p_sim_start.add_argument("--strategy", help="Strategy name")
    p_sim_start.add_argument("--interval", type=int, help="Polling interval in seconds")
    sim_sub.add_parser("stop", help="Stop live simulation")

    # status
    sub.add_parser("status", help="Show account and positions")

    # order
    p_order = sub.add_parser("order", help="Place a manual order")
    p_order.add_argument("symbol")
    p_order.add_argument("side", choices=["buy", "sell"])
    p_order.add_argument("quantity", type=int)
    p_order.add_argument("--price", "-p", type=float, help="Limit price (0=market)")

    # risk report
    sub.add_parser("risk", help="Risk management").add_argument(
        "sub", choices=["report"], help="Generate risk report"
    )

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return

    # Dispatch
    commands = {
        "init": cmd_init,
        "add": cmd_add,
        "remove": cmd_remove,
        "list": cmd_list,
        "backtest": cmd_backtest,
        "status": cmd_status,
        "order": cmd_order,
    }

    if args.command in commands:
        commands[args.command](args)
    elif args.command == "sim":
        if args.sim_cmd == "start":
            cmd_sim_start(args)
        elif args.sim_cmd == "stop":
            cmd_sim_stop(args)
        else:
            p_sim.print_help()
    elif args.command == "risk":
        cmd_risk_report(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
