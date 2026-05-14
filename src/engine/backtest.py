"""Time-driven backtest engine.

Loads historical data, iterates through bars chronologically,
and feeds data to strategies while tracking portfolio state.
"""

from datetime import datetime

import pandas as pd
from loguru import logger

from ..broker.simulated import SimulatedBroker
from ..data_feed.base import Bar
from ..data_feed.cache import DataCache
from ..data_feed.akshare_feed import AkshareFeed
from ..portfolio.account import Account
from ..risk.manager import RiskManager, RiskLimits
from ..strategy.base import StrategyBase
from .metrics import compute_metrics, plot_results


class BacktestEngine:
    """Event-driven backtest engine.

    Usage:
        engine = BacktestEngine(config)
        engine.load_data(["000001", "600000"], "2023-01-01", "2024-01-01")
        engine.run(MACrossStrategy, params={"fast_period": 5, "slow_period": 20})
        metrics = engine.results()
        engine.plot()
    """

    def __init__(self, config: dict):
        self._config = config
        self._broker: SimulatedBroker | None = None
        self._account: Account | None = None
        self._risk: RiskManager | None = None
        self._strategy: StrategyBase | None = None
        self._data: dict[str, pd.DataFrame] = {}
        self._metrics: dict = {}
        self._benchmark_data: pd.Series | None = None

    def load_data(
        self,
        symbols: list[str],
        start_date: str,
        end_date: str,
        use_cache: bool = True,
    ) -> dict[str, pd.DataFrame]:
        """Load historical data for backtesting.

        Tries cache first, then fetches from akshare.
        """
        cache = DataCache(self._config["database"]["path"])
        feed = AkshareFeed(
            rate_limit=float(self._config["data_feed"].get("rate_limit_seconds", 1.0))
        )

        for symbol in symbols:
            df = pd.DataFrame()
            if use_cache:
                df = cache.load_daily(symbol, start_date, end_date)

            if df.empty:
                df = feed.fetch_daily(symbol, start_date, end_date)
                if not df.empty:
                    cache.store_daily(symbol, df)
                    cache.add_to_watchlist(symbol)

            if df.empty:
                logger.warning(f"No data loaded for {symbol}")
                continue

            self._data[symbol] = df.set_index("date").sort_index()
            logger.info(f"Loaded {len(self._data[symbol])} bars for {symbol}")

        # Load benchmark
        try:
            bench_df = feed.fetch_daily(
                self._config["backtest"]["benchmark"],
                start_date,
                end_date,
            )
            if not bench_df.empty:
                bench_df = bench_df.set_index("date").sort_index()
                self._benchmark_data = bench_df["close"]
        except Exception as e:
            logger.warning(f"Could not load benchmark data: {e}")

        return self._data

    def run(
        self,
        strategy_cls: type[StrategyBase],
        params: dict | None = None,
    ) -> dict:
        """Execute backtest.

        Args:
            strategy_cls: Strategy class (not instance) to instantiate.
            params: Parameters to pass to the strategy.

        Returns:
            dict of performance metrics.
        """
        if not self._data:
            raise ValueError("No data loaded. Call load_data() first.")

        # Initialize components
        self._broker = SimulatedBroker(self._config)
        self._account = Account(self._broker)
        self._risk = RiskManager(RiskLimits.from_config(self._config["risk"]))

        # Instantiate strategy
        strategy = strategy_cls(self._account, params or {})
        strategy.set_data(self._data)
        strategy.on_start()
        self._strategy = strategy

        # Build unified datetime index from all symbols
        all_dates: set[pd.Timestamp] = set()
        for df in self._data.values():
            all_dates.update(df.index)
        common_dates = sorted(all_dates)

        logger.info(
            f"Backtest: {len(common_dates)} bars, "
            f"{len(self._data)} symbols, "
            f"strategy={strategy.name}"
        )

        # Main event loop
        prev_date: datetime | None = None

        for i, dt in enumerate(common_dates):
            # End-of-day processing when date changes
            if prev_date is not None:
                dt_date = dt.date() if hasattr(dt, "date") else dt
                prev_dt_date = prev_date.date() if hasattr(prev_date, "date") else prev_date
                if dt_date != prev_dt_date:
                    self._broker.end_of_day()

            prev_date = dt

            # Collect bars for this timestamp
            bars: dict[str, Bar] = {}
            prices: dict[str, float] = {}
            for symbol, df in self._data.items():
                if dt in df.index:
                    row = df.loc[dt]
                    bar = Bar.from_series(symbol, dt, row)
                    bars[symbol] = bar
                    prices[symbol] = bar.close

            if not bars:
                continue

            # Mark positions to market
            self._broker.mark_to_market(prices)

            # Run strategy
            strategy.on_bar(bars, dt)

            # Risk monitoring (post-trade)
            force_close = self._risk.monitor(
                total_value=self._account.total_value,
                initial_cash=self._broker.initial_cash,
                positions=self._broker.get_positions(),
            )

            for sym in force_close:
                price = prices.get(sym)
                if price:
                    self._broker.force_liquidate(sym, price)

            if self._risk.trading_stopped:
                logger.warning(f"Trading stopped by risk manager at {dt}")
                break

            # Record equity
            self._account.record_equity(dt)

            # Progress indicator
            if i % 50 == 0 and i > 0:
                summary = self._broker.get_account_summary()
                logger.debug(
                    f"[{i}/{len(common_dates)}] {dt.date()} | "
                    f"Value: CNY {summary['total_value']:,.0f} | "
                    f"P&L: {summary['pnl_pct']:+.2f}%"
                )

        strategy.on_end()

        # Compute final metrics
        equity_curve = self._account.get_equity_curve()
        trades = self._broker.get_trades()
        self._metrics = compute_metrics(
            equity_curve, trades, self._benchmark_data
        )

        # Log summary
        logger.info("=" * 50)
        logger.info("BACKTEST COMPLETE")
        logger.info(f"  Total Return:   {self._metrics['total_return']:>8.2f}%")
        logger.info(f"  Annual Return:  {self._metrics['annual_return']:>8.2f}%")
        logger.info(f"  Sharpe Ratio:   {self._metrics['sharpe_ratio']:>8.2f}")
        logger.info(f"  Max Drawdown:   {self._metrics['max_drawdown']:>8.2f}%")
        logger.info(f"  Win Rate:       {self._metrics['win_rate']:>8.1f}%")
        logger.info(f"  Total Trades:   {self._metrics['total_trades']:>8}")
        logger.info("=" * 50)

        return self._metrics

    def results(self) -> dict:
        """Return cached metrics from the last run."""
        return self._metrics

    def get_equity_curve(self) -> pd.DataFrame | None:
        """Return equity curve DataFrame from last run."""
        if self._account:
            return self._account.get_equity_curve()
        return None

    def plot(self, save_path: str | None = None):
        """Plot equity curve and drawdown from last run."""
        equity_curve = self.get_equity_curve()
        if equity_curve is None or equity_curve.empty:
            print("No results to plot. Run backtest first.")
            return
        plot_results(equity_curve, self._metrics, self._benchmark_data, save_path)

    def get_summary_report(self) -> str:
        """Generate a multi-line text summary of backtest results."""
        if not self._metrics:
            return "No results. Run backtest first."

        m = self._metrics
        lines = [
            "",
            "=" * 60,
            "  BACKTEST PERFORMANCE REPORT",
            "=" * 60,
            f"  Initial Value:      CNY {m['initial_value']:>12,.2f}",
            f"  Final Value:        CNY {m['final_value']:>12,.2f}",
            f"  Total Return:       {m['total_return']:>11.2f}%",
            f"  Annual Return:      {m['annual_return']:>11.2f}%",
            "",
            f"  Sharpe Ratio:       {m['sharpe_ratio']:>12.2f}",
            f"  Sortino Ratio:      {m['sortino_ratio']:>12.2f}",
            f"  Calmar Ratio:       {m['calmar_ratio']:>12.2f}",
            "",
            f"  Max Drawdown:       {m['max_drawdown']:>11.2f}%",
            f"  Volatility (ann.):  {m['volatility']:>11.2f}%",
            "",
            f"  Win Rate:           {m['win_rate']:>11.1f}%",
            f"  Profit Factor:      {m['profit_factor']:>12.2f}",
            f"  Total Trades:       {m['total_trades']:>12}",
            f"  Winning Trades:     {m['winning_trades']:>12}",
            f"  Losing Trades:      {m['losing_trades']:>12}",
            f"  Avg Win:            CNY {m['avg_win']:>12,.2f}",
            f"  Avg Loss:           CNY {m['avg_loss']:>12,.2f}",
            f"  Total P&L:          CNY {m['total_pnl']:>12,.2f}",
        ]
        if m.get("benchmark_return") is not None:
            lines.extend([
                "",
                f"  Benchmark Return:   {m['benchmark_return']:>11.2f}%",
                f"  Alpha:              {m['alpha']:>11.2f}%",
                f"  Beta:               {m['beta']:>12.2f}",
            ])
        lines.append("=" * 60)
        return "\n".join(lines)
