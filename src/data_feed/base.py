"""Abstract base class for data feed providers."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

import pandas as pd


@dataclass
class Bar:
    """Single OHLCV bar for a trading instrument."""
    symbol: str
    datetime: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int
    amount: float = 0.0

    @classmethod
    def from_series(cls, symbol: str, dt: datetime, row: pd.Series) -> "Bar":
        return cls(
            symbol=symbol,
            datetime=dt,
            open=float(row["open"]),
            high=float(row["high"]),
            low=float(row["low"]),
            close=float(row["close"]),
            volume=int(row.get("volume", 0)),
            amount=float(row.get("amount", 0.0)),
        )


class DataFeedBase(ABC):
    """Abstract data feed that all providers must implement."""

    @abstractmethod
    def fetch_daily(
        self, symbol: str, start_date: str, end_date: str
    ) -> pd.DataFrame:
        """Fetch daily OHLCV data for a symbol."""
        ...

    @abstractmethod
    def fetch_realtime(self, symbols: list[str]) -> dict[str, Bar]:
        """Fetch latest snapshot for a list of symbols."""
        ...

    @abstractmethod
    def search_symbol(self, keyword: str) -> list[dict]:
        """Search for tradable symbols by keyword."""
        ...
