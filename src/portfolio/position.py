"""Position tracking data class."""

from dataclasses import dataclass, field


@dataclass
class Position:
    """Tracks a single holding in the portfolio."""
    symbol: str
    quantity: int = 0               # Total shares held
    available: int = 0              # Shares available to sell (respects T+1)
    avg_cost: float = 0.0           # Average cost basis per share
    market_price: float = 0.0       # Last known market price
    realized_pnl: float = 0.0       # Cumulative realized P&L for this symbol

    @property
    def market_value(self) -> float:
        return self.quantity * self.market_price

    @property
    def cost_basis(self) -> float:
        return self.quantity * self.avg_cost

    @property
    def unrealized_pnl(self) -> float:
        return self.market_value - self.cost_basis

    @property
    def unrealized_pnl_pct(self) -> float:
        if self.cost_basis > 0:
            return (self.market_price - self.avg_cost) / self.avg_cost * 100
        return 0.0
