"""Real-time simulation engine for paper trading.

Polls market data periodically and feeds bars to the strategy.
Unlike the backtest engine, this uses real-time data.
"""

import time
from datetime import datetime

import pandas as pd
from loguru import logger

from ..broker.simulated import SimulatedBroker
from ..data_feed.akshare_feed import AkshareFeed
from ..portfolio.account import Account
from ..risk.manager import RiskManager, RiskLimits
from ..strategy.base import StrategyBase


class SimulationEngine:
    """Real-time simulation / paper trading engine.

    Fetches latest market data periodically and feeds to strategies.
    Can be run in the background or triggered manually.

    Usage:
        sim = SimulationEngine(config)
        sim.add_symbols(["000001", "600000"])
        sim.start(strategy_cls=MACrossStrategy, interval_seconds=60)
    """

    def __init__(self, config: dict):
        self._config = config
        self._broker = SimulatedBroker(config)
        self._account = Account(self._broker)
        self._risk = RiskManager(RiskLimits.from_config(config["risk"]))
        self._feed = AkshareFeed(
            rate_limit=float(config["data_feed"].get("rate_limit_seconds", 1.0))
        )
        self._symbols: list[str] = []
        self._strategy: StrategyBase | None = None
        self._running: bool = False
        self._data_buffers: dict[str, list[dict]] = {}  # symbol -> list of bar dicts
        self._last_bar_date: datetime | None = None

    def add_symbols(self, symbols: list[str]):
        """Add symbols to watch and trade."""
        for sym in symbols:
            if sym not in self._symbols:
                self._symbols.append(sym)
                self._data_buffers[sym] = []

    def remove_symbol(self, symbol: str):
        if symbol in self._symbols:
            self._symbols.remove(symbol)
            self._data_buffers.pop(symbol, None)

    @property
    def symbols(self) -> list[str]:
        return list(self._symbols)

    def get_status(self) -> dict:
        """Return current simulation status."""
        account_summary = self._account.get_summary()
        return {
            "running": self._running,
            "symbols": self._symbols,
            "account": account_summary,
            "risk_events": [vars(e) for e in self._risk.get_events()[-10:]],
            "trading_stopped": self._risk.trading_stopped,
        }

    def start(
        self,
        strategy_cls: type[StrategyBase],
        params: dict | None = None,
        interval_seconds: int = 60,
    ):
        """Start the simulation loop.

        Args:
            strategy_cls: Strategy class to instantiate.
            params: Strategy parameters.
            interval_seconds: How often to poll for new data (default 60s).
        """
        if not self._symbols:
            raise ValueError("No symbols added. Call add_symbols() first.")

        # Initialize strategy
        self._strategy = strategy_cls(self._account, params or {})
        self._strategy.on_start()

        self._running = True
        logger.info(
            f"Simulation started: {len(self._symbols)} symbols, "
            f"strategy={self._strategy.name}, interval={interval_seconds}s"
        )

        try:
            while self._running:
                self._tick()
                time.sleep(interval_seconds)
        except KeyboardInterrupt:
            logger.info("Simulation interrupted by user")
            self._running = False

        self._strategy.on_end()
        logger.info("Simulation stopped")

    def tick_once(self) -> dict:
        """Execute a single tick of the simulation (for manual stepping)."""
        if not self._symbols:
            return {"error": "No symbols configured"}
        if not self._strategy:
            return {"error": "Strategy not initialized"}
        return self._tick()

    def _tick(self) -> dict:
        """Core tick: fetch data, run strategy, check risk."""
        now = datetime.now()

        # Fetch latest bars
        bars = self._feed.fetch_realtime(self._symbols)
        if not bars:
            logger.debug("No bars fetched this tick")
            return {"bars": 0, "time": now.isoformat()}

        # Build DataFrames for strategy context (append new bars)
        prices: dict[str, float] = {}
        for sym, bar in bars.items():
            prices[sym] = bar.close
            row = {
                "date": bar.datetime,
                "open": bar.open,
                "high": bar.high,
                "low": bar.low,
                "close": bar.close,
                "volume": bar.volume,
                "amount": bar.amount,
            }
            if sym not in self._data_buffers:
                self._data_buffers[sym] = []
            self._data_buffers[sym].append(row)
            # Keep buffer bounded
            if len(self._data_buffers[sym]) > 500:
                self._data_buffers[sym] = self._data_buffers[sym][-500:]

        # Convert buffers to DataFrames for strategy
        data = {}
        for sym, rows in self._data_buffers.items():
            df = pd.DataFrame(rows)
            if not df.empty:
                df["date"] = pd.to_datetime(df["date"])
                df = df.set_index("date").sort_index()
                data[sym] = df
        self._strategy.data = data

        # Mark to market
        self._broker.mark_to_market(prices)

        # End of day handling
        if self._last_bar_date and now.date() != self._last_bar_date.date():
            self._broker.end_of_day()
        self._last_bar_date = now

        # Run strategy
        dt = pd.Timestamp(now)
        self._strategy.on_bar(bars, dt)

        # Risk check
        force_close = self._risk.monitor(
            total_value=self._account.total_value,
            initial_cash=self._broker.initial_cash,
            positions=self._broker.get_positions(),
        )
        for sym in force_close:
            price = prices.get(sym)
            if price:
                self._broker.force_liquidate(sym, price)

        # Record equity
        self._account.record_equity(now)

        return {
            "bars": len(bars),
            "time": now.isoformat(),
            "symbols": list(bars.keys()),
            "account": self._broker.get_account_summary(),
        }

    def stop(self):
        """Signal the simulation loop to stop."""
        self._running = False
