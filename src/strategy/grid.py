"""Grid trading strategy.

Places buy orders at regular intervals below a center price,
and sell orders at regular intervals above the center price.
"""

import pandas as pd
from loguru import logger

from ..data_feed.base import Bar
from ..portfolio.account import Account
from .base import StrategyBase


class GridStrategy(StrategyBase):
    """Simple grid trading strategy.

    Sets up a grid of price levels. Buys when price crosses below a grid level,
    sells when price crosses above a grid level.

    Params:
        grid_levels: int = 5     (number of grid levels each side)
        grid_spacing_pct: float = 2.0  (spacing between levels in %)
        base_price: float = 0.0  (center price; 0 = auto from first bar)
        qty_per_grid: int = 0    (shares per grid level; 0 = auto-calculate)
    """

    def __init__(self, account: Account, params: dict | None = None):
        super().__init__(account, params)
        self.name = "Grid"
        self._initialized: bool = False
        self._base_price: float = 0.0
        self._buy_levels: list[float] = []
        self._sell_levels: list[float] = []
        self._filled_buy_levels: set[int] = set()
        self._filled_sell_levels: set[int] = set()

    def _init_grid(self, current_price: float):
        self._base_price = self.params.get("base_price", 0.0) or current_price
        n_levels = self.params.get("grid_levels", 5)
        spacing = self.params.get("grid_spacing_pct", 2.0) / 100.0

        self._buy_levels = [
            self._base_price * (1 - spacing * (i + 1))
            for i in range(n_levels)
        ]
        self._sell_levels = [
            self._base_price * (1 + spacing * (i + 1))
            for i in range(n_levels)
        ]
        logger.info(
            f"Grid initialized: base=CNY {self._base_price:.2f}, "
            f"buy={[f'CNY {x:.2f}' for x in self._buy_levels]}, "
            f"sell={[f'CNY {x:.2f}' for x in self._sell_levels]}"
        )
        self._initialized = True

    def on_bar(self, bars: dict[str, Bar], dt: pd.Timestamp):
        super().on_bar(bars, dt)

        n_levels = self.params.get("grid_levels", 5)
        qty_per_grid = self.params.get("qty_per_grid", 0)

        for symbol, bar in bars.items():
            if not self._initialized:
                self._init_grid(bar.close)

            if qty_per_grid <= 0:
                # Auto-calculate: split cash evenly across buy levels
                total_levels = n_levels * 2
                cash_per_level = self.account.cash / max(n_levels, 1)
                qty_per_grid = int(cash_per_level / bar.close / 100) * 100

            if qty_per_grid < 100:
                continue

            price = bar.close

            # Check buy levels (price crosses below a level)
            for i, level in enumerate(self._buy_levels):
                if i in self._filled_buy_levels:
                    continue
                if price <= level:
                    order = self.account.buy(symbol, qty_per_grid, bar.close)
                    if order.status.value == "filled":
                        self._filled_buy_levels.add(i)
                        logger.info(
                            f"[{dt.date()}] Grid BUY {symbol} x{qty_per_grid} "
                            f"@ CNY {price:.2f} (triggered level CNY {level:.2f})"
                        )

            # Check sell levels (price crosses above a level)
            for i, level in enumerate(self._sell_levels):
                if i in self._filled_sell_levels:
                    continue
                if price >= level and self.account.has_position(symbol):
                    available = self.account.get_position(symbol).get("available", 0)
                    sell_qty = min(qty_per_grid, available)
                    if sell_qty >= 100:
                        order = self.account.sell(symbol, sell_qty, bar.close)
                        if order.status.value == "filled":
                            self._filled_sell_levels.add(i)
                            logger.info(
                                f"[{dt.date()}] Grid SELL {symbol} x{sell_qty} "
                                f"@ CNY {price:.2f} (triggered level CNY {level:.2f})"
                            )
