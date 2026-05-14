"""Abstract broker interface for order execution.

Implement SimulatedBroker for backtesting / paper trading.
Implement LiveBroker (e.g., EasyTraderBroker, QmtBroker) for real-market access.
"""

from abc import ABC, abstractmethod

from .types import Order, Trade


class BrokerBase(ABC):
    """Abstract broker. All order execution goes through this interface."""

    @abstractmethod
    def submit_order(self, order: Order) -> Order:
        """Submit an order. Returns the order with updated status."""
        ...

    @abstractmethod
    def cancel_order(self, order_id: str) -> bool:
        """Cancel a pending order. Returns True if successful."""
        ...

    @abstractmethod
    def get_pending_orders(self) -> list[Order]:
        """Return all currently pending (unfilled) orders."""
        ...

    @abstractmethod
    def get_trades(self) -> list[Trade]:
        """Return all executed trades."""
        ...

    @abstractmethod
    def get_positions(self) -> dict[str, dict]:
        """Return current positions: {symbol: {quantity, available, avg_cost}}."""
        ...

    @abstractmethod
    def get_account_summary(self) -> dict:
        """Return account summary: cash, total_value, pnl, etc."""
        ...
