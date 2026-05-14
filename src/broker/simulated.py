"""Simulated broker with T+1, fees, and slippage modeling."""

from datetime import datetime

from loguru import logger

from .base import BrokerBase
from .types import Order, OrderSide, OrderStatus, OrderType, Trade


class SimulatedBroker(BrokerBase):
    """Simulated broker for backtesting and paper trading.

    Models A-share market mechanics:
      - T+1: shares bought today cannot be sold until next trading day
      - Fees: commission (min CNY 5), stamp tax (sell only), transfer fee
      - Slippage: fixed BPS or percentage-based
    """

    def __init__(self, config: dict):
        self._cash: float = float(config["account"]["initial_cash"])
        self._initial_cash: float = self._cash
        self._positions: dict[str, dict] = {}   # symbol -> {qty, available, avg_cost}
        self._orders: list[Order] = []
        self._trades: list[Trade] = []
        self._pending: dict[str, Order] = {}
        self._t_plus_one_lock: dict[str, int] = {}  # symbol -> qty locked until next day

        fee = config["fees"]
        self._commission_rate = float(fee["commission_rate"])
        self._min_commission = float(fee["min_commission"])
        self._stamp_tax_rate = float(fee["stamp_tax_rate"])
        self._transfer_fee_rate = float(fee["transfer_fee_rate"])

        slip = config["slippage"]
        self._slippage_enabled = bool(slip.get("enabled", True))
        self._slip_type = str(slip.get("type", "fixed"))
        self._slip_bps = float(slip.get("fixed_bps", 2.0))
        self._slip_pct = float(slip.get("percentage", 0.0002))

    # ---- BrokerBase impl ----

    def submit_order(self, order: Order) -> Order:
        order.update_time = datetime.now()

        # Validate
        if order.quantity <= 0:
            order.status = OrderStatus.REJECTED
            order.reject_reason = "Quantity must be positive"
            self._orders.append(order)
            return order

        if order.side == OrderSide.BUY:
            return self._execute_buy(order)
        else:
            return self._execute_sell(order)

    @property
    def initial_cash(self) -> float:
        return self._initial_cash

    def cancel_order(self, order_id: str) -> bool:
        if order_id in self._pending:
            order = self._pending.pop(order_id)
            order.status = OrderStatus.CANCELLED
            order.update_time = datetime.now()
            return True
        return False

    def get_pending_orders(self) -> list[Order]:
        return list(self._pending.values())

    def get_trades(self) -> list[Trade]:
        return list(self._trades)

    def get_positions(self) -> dict[str, dict]:
        return {k: dict(v) for k, v in self._positions.items()}

    def get_account_summary(self) -> dict:
        pos_value = sum(
            p["quantity"] * p.get("market_price", p["avg_cost"])
            for p in self._positions.values()
        )
        total = self._cash + pos_value
        return {
            "cash": self._cash,
            "initial_cash": self._initial_cash,
            "position_value": pos_value,
            "total_value": total,
            "pnl": total - self._initial_cash,
            "pnl_pct": (total - self._initial_cash) / self._initial_cash * 100,
            "trade_count": len(self._trades),
        }

    # ---- Internal helpers ----

    def _compute_slippage(self, price: float, side: OrderSide) -> float:
        """Apply slippage: buys get slightly worse (higher) price, sells get worse (lower)."""
        if not self._slippage_enabled:
            return price
        if self._slip_type == "fixed":
            slippage = self._slip_bps / 10000.0 * price
        else:
            slippage = self._slip_pct * price
        if side == OrderSide.BUY:
            return price + slippage
        else:
            return price - slippage

    def _compute_fee(self, amount: float, side: OrderSide) -> float:
        """Compute total trading fee for a given trade amount."""
        commission = max(amount * self._commission_rate, self._min_commission)
        stamp_tax = amount * self._stamp_tax_rate if side == OrderSide.SELL else 0.0
        transfer_fee = amount * self._transfer_fee_rate
        return commission + stamp_tax + transfer_fee

    def _execute_buy(self, order: Order) -> Order:
        fill_price = self._compute_slippage(order.price, OrderSide.BUY)
        estimated_cost = fill_price * order.quantity
        fee = self._compute_fee(estimated_cost, OrderSide.BUY)
        total_cost = estimated_cost + fee

        if total_cost > self._cash:
            max_qty = int((self._cash - self._min_commission) / (fill_price * (1 + self._commission_rate + self._transfer_fee_rate)))
            if max_qty <= 0:
                order.status = OrderStatus.REJECTED
                order.reject_reason = f"Insufficient cash: need CNY {total_cost:.2f}, have CNY {self._cash:.2f}"
                self._orders.append(order)
                return order
            logger.warning(f"Adjusted buy quantity from {order.quantity} to {max_qty} due to cash")
            order.quantity = max_qty
            estimated_cost = fill_price * order.quantity
            fee = self._compute_fee(estimated_cost, OrderSide.BUY)
            total_cost = estimated_cost + fee

        self._cash -= total_cost

        # Update position
        if order.symbol not in self._positions:
            self._positions[order.symbol] = {
                "quantity": 0, "available": 0, "avg_cost": 0.0, "market_price": fill_price,
            }
        pos = self._positions[order.symbol]
        old_cost = pos["avg_cost"] * pos["quantity"]
        new_cost = old_cost + estimated_cost
        pos["quantity"] += order.quantity
        # T+1: newly bought shares are not available today
        pos["available"] += 0
        self._t_plus_one_lock[order.symbol] = (
            self._t_plus_one_lock.get(order.symbol, 0) + order.quantity
        )
        pos["avg_cost"] = new_cost / pos["quantity"] if pos["quantity"] > 0 else 0.0
        pos["market_price"] = fill_price

        order.filled_quantity = order.quantity
        order.fill_price = fill_price
        order.fee = fee
        order.status = OrderStatus.FILLED
        order.update_time = datetime.now()

        trade = Trade(
            order_id=order.id, symbol=order.symbol, side=OrderSide.BUY,
            quantity=order.quantity, price=fill_price, fee=fee,
        )
        self._trades.append(trade)
        self._orders.append(order)
        logger.info(f"BUY  {order.symbol} x{order.quantity} @ CNY {fill_price:.2f}  fee=CNY {fee:.2f}")
        return order

    def _execute_sell(self, order: Order) -> Order:
        pos = self._positions.get(order.symbol)
        if not pos or pos["available"] <= 0:
            order.status = OrderStatus.REJECTED
            order.reject_reason = f"No available shares of {order.symbol}"
            self._orders.append(order)
            return order

        available = pos["available"]
        if order.quantity > available:
            logger.warning(f"Adjusted sell quantity from {order.quantity} to {available}")
            order.quantity = available

        fill_price = self._compute_slippage(order.price, OrderSide.SELL)
        proceeds = fill_price * order.quantity
        fee = self._compute_fee(proceeds, OrderSide.SELL)
        net_proceeds = proceeds - fee

        self._cash += net_proceeds
        pos["quantity"] -= order.quantity
        pos["available"] -= order.quantity
        if pos["quantity"] == 0:
            del self._positions[order.symbol]
        else:
            pos["market_price"] = fill_price

        order.filled_quantity = order.quantity
        order.fill_price = fill_price
        order.fee = fee
        order.status = OrderStatus.FILLED
        order.update_time = datetime.now()

        trade = Trade(
            order_id=order.id, symbol=order.symbol, side=OrderSide.SELL,
            quantity=order.quantity, price=fill_price, fee=fee,
        )
        self._trades.append(trade)
        self._orders.append(order)
        logger.info(f"SELL {order.symbol} x{order.quantity} @ CNY {fill_price:.2f}  fee=CNY {fee:.2f}")
        return order

    # ---- Backtest / simulation lifecycle ----

    def mark_to_market(self, prices: dict[str, float]):
        """Update market prices for current positions."""
        for symbol, price in prices.items():
            if symbol in self._positions:
                self._positions[symbol]["market_price"] = price

    def end_of_day(self):
        """Called at end of each trading day. Releases T+1 locked shares."""
        for symbol, locked_qty in self._t_plus_one_lock.items():
            if symbol in self._positions:
                self._positions[symbol]["available"] += locked_qty
        self._t_plus_one_lock.clear()

    def force_liquidate(self, symbol: str = None, price: float = None) -> list[Trade]:
        """Force-liquidate positions (used by risk manager).

        If symbol is None, liquidate all positions.
        """
        trades: list[Trade] = []
        symbols = [symbol] if symbol else list(self._positions.keys())

        for sym in symbols:
            pos = self._positions.get(sym)
            if not pos or pos["available"] <= 0:
                continue
            fill_price = price or pos.get("market_price", pos["avg_cost"])
            quantity = pos["available"]
            proceeds = fill_price * quantity
            fee = self._compute_fee(proceeds, OrderSide.SELL)

            self._cash += (proceeds - fee)
            pos["quantity"] -= quantity
            pos["available"] -= quantity

            trade = Trade(
                order_id="LIQUIDATE",
                symbol=sym,
                side=OrderSide.SELL,
                quantity=quantity,
                price=fill_price,
                fee=fee,
            )
            self._trades.append(trade)
            trades.append(trade)

            if pos["quantity"] <= 0:
                del self._positions[sym]

            logger.warning(f"LIQUIDATE {sym} x{quantity} @ CNY {fill_price:.2f}")

        return trades
