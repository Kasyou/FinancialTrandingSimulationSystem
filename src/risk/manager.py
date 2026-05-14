"""Configurable risk management with pre-trade checks and post-trade monitoring."""

from dataclasses import dataclass, field
from datetime import datetime

from loguru import logger


@dataclass
class RiskLimits:
    """Risk control parameters loaded from config."""
    max_position_pct: float = 0.20        # Single symbol max % of portfolio
    max_industry_pct: float = 0.40        # Single industry max % of portfolio
    max_drawdown_pct: float = 0.25        # Global max drawdown before stopping
    stop_loss_pct: float = 0.10           # Per-position stop loss
    max_daily_trades: int = 50            # Max trades per day
    enabled: bool = True

    @classmethod
    def from_config(cls, cfg: dict) -> "RiskLimits":
        return cls(
            max_position_pct=float(cfg.get("max_position_pct", 0.20)),
            max_industry_pct=float(cfg.get("max_industry_pct", 0.40)),
            max_drawdown_pct=float(cfg.get("max_drawdown_pct", 0.25)),
            stop_loss_pct=float(cfg.get("stop_loss_pct", 0.10)),
            max_daily_trades=int(cfg.get("max_daily_trades", 50)),
            enabled=bool(cfg.get("enabled", True)),
        )


@dataclass
class RiskEvent:
    """Record of a risk event (violation, liquidation, etc.)."""
    timestamp: datetime
    event_type: str        # 'pre_trade_reject', 'stop_loss', 'drawdown_stop', 'force_liquidate'
    symbol: str = ""
    message: str = ""


class RiskManager:
    """Pre-trade and post-trade risk rule engine."""

    def __init__(self, limits: RiskLimits):
        self.limits = limits
        self._events: list[RiskEvent] = []
        self._trading_stopped: bool = False
        self._peak_equity: float | None = None

    @property
    def trading_stopped(self) -> bool:
        return self._trading_stopped

    # ---- Pre-trade checks (called before order submission) ----

    def check_can_open(
        self,
        symbol: str,
        quantity: int,
        price: float,
        total_value: float,
        cash: float,
        positions: dict[str, dict],
        daily_trades: int,
        industry: str = "",
    ) -> tuple[bool, str]:
        """Check if a new buy order is allowed.

        Returns (allowed, reject_reason).
        """
        if not self.limits.enabled:
            return True, ""

        if self._trading_stopped:
            return False, "Trading stopped due to prior risk event"

        if daily_trades >= self.limits.max_daily_trades:
            return False, f"Daily trade limit ({self.limits.max_daily_trades}) reached"

        # Check position concentration
        proposed_value = quantity * price
        pos = positions.get(symbol, {})
        existing_value = pos.get("quantity", 0) * price
        total_exposure = existing_value + proposed_value
        if total_value > 0 and total_exposure / total_value > self.limits.max_position_pct:
            return False, (
                f"Position limit exceeded: {symbol} would be "
                f"{total_exposure / total_value * 100:.1f}% of portfolio "
                f"(max {self.limits.max_position_pct * 100:.0f}%)"
            )

        # Check cash sufficiency
        estimated_fee = max(proposed_value * 0.00025, 5.0) + proposed_value * 0.00002
        if proposed_value + estimated_fee > cash:
            return False, f"Insufficient cash for {symbol} buy"

        return True, ""

    def check_can_close(
        self,
        symbol: str,
        quantity: int,
        positions: dict[str, dict],
    ) -> tuple[bool, str]:
        """Check if a sell order is allowed."""
        if not self.limits.enabled:
            return True, ""

        pos = positions.get(symbol, {})
        available = pos.get("available", 0)
        if quantity > available:
            return False, f"Insufficient available shares: have {available}, want {quantity}"
        return True, ""

    # ---- Post-trade monitoring (called after each bar) ----

    def monitor(
        self,
        total_value: float,
        initial_cash: float,
        positions: dict[str, dict],
    ) -> list[str]:
        """Run post-trade risk checks. Returns list of symbols to force-liquidate."""
        if not self.limits.enabled:
            return []

        force_close: list[str] = []

        # Track peak equity
        if self._peak_equity is None or total_value > self._peak_equity:
            self._peak_equity = total_value

        # Global max drawdown
        if self._peak_equity and self._peak_equity > 0:
            drawdown = (self._peak_equity - total_value) / self._peak_equity
            if drawdown >= self.limits.max_drawdown_pct:
                self._trading_stopped = True
                self._events.append(RiskEvent(
                    timestamp=datetime.now(),
                    event_type="drawdown_stop",
                    message=f"Max drawdown {drawdown * 100:.2f}% >= {self.limits.max_drawdown_pct * 100:.0f}%",
                ))
                logger.error(f"MAX DRAWDOWN STOP: {drawdown * 100:.2f}%")
                # Return all symbols for liquidation
                return list(positions.keys())

        # Per-position stop loss
        for symbol, pos in positions.items():
            if pos["quantity"] <= 0:
                continue
            market_price = pos.get("market_price", pos["avg_cost"])
            pnl_pct = (market_price - pos["avg_cost"]) / pos["avg_cost"] if pos["avg_cost"] > 0 else 0
            if pnl_pct <= -self.limits.stop_loss_pct:
                self._events.append(RiskEvent(
                    timestamp=datetime.now(),
                    event_type="stop_loss",
                    symbol=symbol,
                    message=f"Stop loss triggered: {symbol} pnl={pnl_pct * 100:.2f}%",
                ))
                force_close.append(symbol)
                logger.warning(f"STOP LOSS: {symbol} @ {pnl_pct * 100:.2f}%")

        return force_close

    def get_events(self) -> list[RiskEvent]:
        return list(self._events)

    def generate_report(self) -> str:
        """Generate a text risk report."""
        lines = [
            "=" * 50,
            "RISK MANAGEMENT REPORT",
            "=" * 50,
            f"Risk limits enabled: {self.limits.enabled}",
            f"Trading stopped: {self._trading_stopped}",
            f"Peak equity: CNY {self._peak_equity:,.2f}" if self._peak_equity else "",
            f"Max position: {self.limits.max_position_pct * 100:.0f}%",
            f"Max industry: {self.limits.max_industry_pct * 100:.0f}%",
            f"Max drawdown: {self.limits.max_drawdown_pct * 100:.0f}%",
            f"Stop loss: {self.limits.stop_loss_pct * 100:.0f}%",
            f"Max daily trades: {self.limits.max_daily_trades}",
            "",
            f"Total risk events: {len(self._events)}",
        ]
        for ev in self._events[-20:]:
            lines.append(f"  [{ev.timestamp}] {ev.event_type}: {ev.message}")
        if not self._events:
            lines.append("  (none)")
        lines.append("=" * 50)
        return "\n".join(lines)
