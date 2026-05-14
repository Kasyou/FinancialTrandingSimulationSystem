"""RSI mean-reversion strategy.

RSI below oversold threshold → buy (oversold, expect bounce).
RSI above overbought threshold → sell (overbought, expect pullback).
"""

import pandas as pd
from loguru import logger

from ..data_feed.base import Bar
from ..portfolio.account import Account
from .base import StrategyBase


class RSIStrategy(StrategyBase):
    """RSI-based mean-reversion strategy.

    Params:
        period: int = 14         (RSI lookback)
        oversold: int = 30       (RSI below this → buy)
        overbought: int = 70     (RSI above this → sell)
        quantity_pct: float = 0.8
    """

    def __init__(self, account: Account, params: dict | None = None):
        super().__init__(account, params)
        self.name = "RSI"

    def on_bar(self, bars: dict[str, Bar], dt: pd.Timestamp):
        super().on_bar(bars, dt)

        period = self.params.get("period", 14)
        oversold = self.params.get("oversold", 30)
        overbought = self.params.get("overbought", 70)
        qty_pct = self.params.get("quantity_pct", 0.8)

        for symbol, bar in bars.items():
            df = self.data.get(symbol)
            if df is None or len(df) < period + 1:
                continue

            # Slice to only include data up to current timestamp
            df = df[df.index <= dt]
            if len(df) < period + 1:
                continue

            rsi_val = self.rsi(df["close"], period).iloc[-1]
            if pd.isna(rsi_val):
                continue

            # Oversold → buy
            if rsi_val < oversold and not self.account.has_position(symbol):
                cash_to_use = self.account.cash * qty_pct
                qty = int(cash_to_use / bar.close / 100) * 100
                if qty >= 100:
                    order = self.account.buy(symbol, qty, bar.close)
                    if order.status.value == "filled":
                        logger.info(
                            f"[{dt.date()}] RSI={rsi_val:.1f} < {oversold} "
                            f"(oversold) -> BUY {symbol} x{qty}"
                        )

            # Overbought → sell
            elif rsi_val > overbought and self.account.has_position(symbol):
                order = self.account.sell_all(symbol, bar.close)
                if order and order.status.value == "filled":
                    logger.info(
                        f"[{dt.date()}] RSI={rsi_val:.1f} > {overbought} "
                        f"(overbought) -> SELL {symbol}"
                    )
