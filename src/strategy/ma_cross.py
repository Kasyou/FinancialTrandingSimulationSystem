"""Dual moving-average crossover strategy.

Golden cross (fast MA crosses above slow MA) → buy.
Death cross (fast MA crosses below slow MA) → sell.
"""

import pandas as pd
from loguru import logger

from ..data_feed.base import Bar
from ..portfolio.account import Account
from .base import StrategyBase


class MACrossStrategy(StrategyBase):
    """Classic dual-MA crossover strategy.

    Params:
        fast_period: int = 5    (fast MA window)
        slow_period: int = 20   (slow MA window)
        quantity_pct: float = 0.8  (fraction of cash to use per buy)
    """

    def __init__(self, account: Account, params: dict | None = None):
        super().__init__(account, params)
        self.name = "MACross"
        self._prev_fast: dict[str, float] = {}
        self._prev_slow: dict[str, float] = {}

    def on_bar(self, bars: dict[str, Bar], dt: pd.Timestamp):
        super().on_bar(bars, dt)

        fast_p = self.params.get("fast_period", 5)
        slow_p = self.params.get("slow_period", 20)
        qty_pct = self.params.get("quantity_pct", 0.8)

        for symbol, bar in bars.items():
            df = self.data.get(symbol)
            if df is None or len(df) < slow_p + 1:
                continue

            # Slice to only include data up to current timestamp
            df = df[df.index <= dt]
            if len(df) < slow_p + 1:
                continue

            closes = df["close"]
            fast_ma = self.sma(closes, fast_p).iloc[-1]
            slow_ma = self.sma(closes, slow_p).iloc[-1]

            if pd.isna(fast_ma) or pd.isna(slow_ma):
                continue

            prev_f = self._prev_fast.get(symbol, fast_ma)
            prev_s = self._prev_slow.get(symbol, slow_ma)

            # Golden cross: fast crosses above slow
            if prev_f <= prev_s and fast_ma > slow_ma:
                if not self.account.has_position(symbol):
                    cash_to_use = self.account.cash * qty_pct
                    qty = int(cash_to_use / bar.close / 100) * 100  # round to lots of 100
                    if qty >= 100:
                        order = self.account.buy(symbol, qty, bar.close)
                        if order.status.value == "filled":
                            logger.info(
                                f"[{dt.date()}] GOLDEN CROSS {symbol} "
                                f"fast={fast_ma:.2f} slow={slow_ma:.2f} -> BUY {qty}"
                            )

            # Death cross: fast crosses below slow
            elif prev_f >= prev_s and fast_ma < slow_ma:
                if self.account.has_position(symbol):
                    order = self.account.sell_all(symbol, bar.close)
                    if order and order.status.value == "filled":
                        logger.info(
                            f"[{dt.date()}] DEATH CROSS {symbol} "
                            f"fast={fast_ma:.2f} slow={slow_ma:.2f} -> SELL"
                        )

            self._prev_fast[symbol] = fast_ma
            self._prev_slow[symbol] = slow_ma
