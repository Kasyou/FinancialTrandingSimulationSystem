"""Order and trade data types."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from uuid import uuid4


class OrderSide(str, Enum):
    BUY = "buy"
    SELL = "sell"


class OrderType(str, Enum):
    MARKET = "market"
    LIMIT = "limit"


class OrderStatus(str, Enum):
    PENDING = "pending"
    PARTIAL = "partial"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


@dataclass
class Order:
    """Represents a trading order."""
    symbol: str
    side: OrderSide
    type: OrderType
    quantity: int
    price: float = 0.0          # 0 for market orders
    id: str = field(default_factory=lambda: uuid4().hex[:12])
    filled_quantity: int = 0
    fill_price: float = 0.0
    fee: float = 0.0
    status: OrderStatus = OrderStatus.PENDING
    create_time: datetime = field(default_factory=datetime.now)
    update_time: datetime = field(default_factory=datetime.now)
    reject_reason: str = ""


@dataclass
class Trade:
    """Records a filled trade."""
    order_id: str
    symbol: str
    side: OrderSide
    quantity: int
    price: float
    fee: float
    trade_time: datetime = field(default_factory=datetime.now)
    id: str = field(default_factory=lambda: uuid4().hex[:12])
