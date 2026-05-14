"""Account-level portfolio tracking and equity curve recording."""

from datetime import datetime

import pandas as pd
from loguru import logger

from ..broker.simulated import SimulatedBroker
from ..broker.types import Order, OrderSide, OrderType
from .position import Position


class Account:
    """High-level account wrapper around the broker.

    Provides convenience methods for strategy use (buy/sell/sell_all)
    and records the equity curve for later analysis.
    """

    def __init__(self, broker: SimulatedBroker):
        self._broker = broker
        self._equity_records: list[dict] = []
        self._daily_trade_count: int = 0

    # ---- Convenience methods for strategies ----

    def buy(
        self, symbol: str, quantity: int, price: float = 0.0
    ) -> Order:
        """Submit a buy order. price=0 means market order."""
        order = Order(
            symbol=symbol,
            side=OrderSide.BUY,
            type=OrderType.LIMIT if price > 0 else OrderType.MARKET,
            quantity=int(quantity),
            price=price,
        )
        self._daily_trade_count += 1
        return self._broker.submit_order(order)

    def sell(
        self, symbol: str, quantity: int, price: float = 0.0
    ) -> Order:
        """Submit a sell order. price=0 means market order."""
        order = Order(
            symbol=symbol,
            side=OrderSide.SELL,
            type=OrderType.LIMIT if price > 0 else OrderType.MARKET,
            quantity=int(quantity),
            price=price,
        )
        self._daily_trade_count += 1
        return self._broker.submit_order(order)

    def sell_all(self, symbol: str, price: float = 0.0) -> Order | None:
        """Sell entire available position for a symbol."""
        pos = self._broker.get_positions().get(symbol)
        if pos and pos["available"] > 0:
            return self.sell(symbol, pos["available"], price)
        return None

    # ---- Position / cash queries ----

    @property
    def cash(self) -> float:
        return self._broker.get_account_summary()["cash"]

    @property
    def positions(self) -> dict[str, dict]:
        return self._broker.get_positions()

    def get_position(self, symbol: str) -> dict | None:
        return self._broker.get_positions().get(symbol)

    def has_position(self, symbol: str) -> bool:
        return symbol in self._broker.get_positions()

    @property
    def total_value(self) -> float:
        return self._broker.get_account_summary()["total_value"]

    @property
    def daily_trade_count(self) -> int:
        return self._daily_trade_count

    # ---- Equity curve recording ----

    def record_equity(self, dt: datetime):
        """Snapshot current account state at a point in time."""
        summary = self._broker.get_account_summary()
        self._equity_records.append({
            "datetime": dt,
            "cash": summary["cash"],
            "position_value": summary["position_value"],
            "total_value": summary["total_value"],
            "pnl": summary["pnl"],
        })

    def get_equity_curve(self) -> pd.DataFrame:
        """Return equity curve as a DataFrame."""
        if not self._equity_records:
            return pd.DataFrame()
        df = pd.DataFrame(self._equity_records)
        df = df.set_index("datetime")
        return df

    def end_of_day(self):
        """Reset daily counters."""
        self._broker.end_of_day()
        self._daily_trade_count = 0

    def get_summary(self) -> dict:
        """Full account summary for display."""
        s = self._broker.get_account_summary()
        positions = []
        for sym, pos in self._broker.get_positions().items():
            mkt_val = pos["quantity"] * pos.get("market_price", pos["avg_cost"])
            pnl = mkt_val - pos["quantity"] * pos["avg_cost"]
            pnl_pct = (pnl / (pos["quantity"] * pos["avg_cost"]) * 100) if pos["avg_cost"] > 0 else 0
            positions.append({
                "symbol": sym,
                "quantity": pos["quantity"],
                "available": pos["available"],
                "avg_cost": pos["avg_cost"],
                "market_price": pos.get("market_price", pos["avg_cost"]),
                "market_value": mkt_val,
                "unrealized_pnl": pnl,
                "unrealized_pnl_pct": pnl_pct,
            })
        s["positions"] = positions
        return s
