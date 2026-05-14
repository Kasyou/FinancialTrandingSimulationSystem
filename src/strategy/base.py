"""Strategy base class - the interface all strategies must implement."""

from abc import ABC, abstractmethod

import pandas as pd

from ..data_feed.base import Bar
from ..portfolio.account import Account


class StrategyBase(ABC):
    """Base strategy that receives market data and makes trading decisions.

    Subclass and implement on_bar() for daily strategies or on_tick() for intraday.
    The strategy accesses historical data through self.data (dict of DataFrames)
    and trades through self.account.buy() / self.account.sell().
    """

    def __init__(self, account: Account, params: dict | None = None):
        self.account = account
        self.params = params or {}
        self.data: dict[str, pd.DataFrame] = {}   # symbol -> full history DataFrame
        self._current_bars: dict[str, Bar] = {}
        self.name: str = self.__class__.__name__

    def set_data(self, data: dict[str, pd.DataFrame]):
        """Load historical data before backtest starts."""
        self.data = data

    def on_start(self):
        """Called once before the backtest/simulation begins."""
        pass

    def on_bar(self, bars: dict[str, Bar], dt: pd.Timestamp):
        """Called for each bar (daily or minutely).

        Args:
            bars: {symbol: Bar} for all symbols with data at this timestamp.
            dt: Current datetime.
        """
        self._current_bars = bars

    def on_end(self):
        """Called after the backtest/simulation ends."""
        pass

    # ---- Helpers for subclasses ----

    def get_history(self, symbol: str, lookback: int) -> pd.DataFrame | None:
        """Return the most recent `lookback` bars for a symbol."""
        df = self.data.get(symbol)
        if df is None or len(df) < lookback:
            return None
        return df.tail(lookback)

    def sma(self, series: pd.Series, period: int) -> pd.Series:
        """Simple Moving Average."""
        return series.rolling(window=period).mean()

    def ema(self, series: pd.Series, period: int) -> pd.Series:
        """Exponential Moving Average."""
        return series.ewm(span=period, adjust=False).mean()

    def rsi(self, series: pd.Series, period: int = 14) -> pd.Series:
        """Relative Strength Index."""
        delta = series.diff()
        gain = delta.clip(lower=0)
        loss = (-delta).clip(lower=0)
        avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
        avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
        rs = avg_gain / avg_loss.replace(0, 1e-10)
        return 100 - (100 / (1 + rs))
