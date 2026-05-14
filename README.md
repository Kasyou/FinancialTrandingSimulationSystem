# Financial Trading Simulation System

A complete Python-based trading simulation platform supporting A-share stocks and public mutual funds. Designed for strategy development, backtesting, and paper trading — with a clean abstraction layer ready for real-market broker integration.

## Features

- **Free Data Sources** — akshare for historical and real-time data, with local SQLite/Parquet caching
- **Simulated Broker** — Models A-share T+1 settlement, trading fees (commission, stamp tax, transfer fee), and slippage
- **Backtest Engine** — Time-driven event loop supporting daily frequency, with full equity curve and drawdown tracking
- **Performance Metrics** — CAGR, Sharpe ratio, Sortino ratio, Calmar ratio, max drawdown, win rate, profit factor, alpha/beta vs benchmark
- **Built-in Strategies** — Dual MA crossover, RSI mean-reversion, Grid trading
- **Risk Management** — Configurable position limits, industry concentration, max drawdown stop, per-position stop loss
- **CLI Interface** — Full command-line control for initialization, data management, backtesting, simulation, and manual trading
- **Live Market Ready** — `BrokerBase` abstract class with `SimulatedBroker` implementation; swap in a `LiveBroker` for real trading

## Project Structure

```
FinancialSystem/
├── config/
│   └── settings.yaml          # All configuration (fees, risk, data, account)
├── src/
│   ├── broker/                 # Order execution abstraction
│   │   ├── base.py             #   BrokerBase abstract class
│   │   ├── types.py            #   Order, Trade, enums
│   │   └── simulated.py        #   SimulatedBroker (T+1, fees, slippage)
│   ├── data_feed/              # Market data acquisition
│   │   ├── base.py             #   DataFeedBase, Bar dataclass
│   │   ├── akshare_feed.py     #   AkshareFeed implementation
│   │   └── cache.py            #   SQLite cache for daily bars
│   ├── portfolio/              # Account and position tracking
│   │   ├── account.py          #   Account wrapper with equity curve
│   │   └── position.py         #   Position dataclass
│   ├── risk/                   # Risk management
│   │   └── manager.py          #   RiskManager with pre/post-trade checks
│   ├── strategy/               # Trading strategies
│   │   ├── base.py             #   StrategyBase (on_bar / on_tick)
│   │   ├── ma_cross.py         #   Dual MA crossover
│   │   ├── rsi.py              #   RSI mean-reversion
│   │   └── grid.py             #   Grid trading
│   ├── engine/                 # Execution engines
│   │   ├── backtest.py         #   BacktestEngine (historical replay)
│   │   ├── simulation.py       #   SimulationEngine (real-time paper)
│   │   └── metrics.py          #   Performance metrics & charting
│   └── cli/                    # Command-line interface
│       └── main.py             #   All CLI commands
├── data/                       # Local cache and database (gitignored)
├── demo.py                     # End-to-end demo script
├── requirements.txt
└── README.md
```

## Quick Start

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Initialize

```bash
python -m src.cli.main init
```

This creates the SQLite database in `data/trading.db`.

### 3. Add symbols to watchlist

```bash
python -m src.cli.main add 000001   # 平安银行
python -m src.cli.main add 600000   # 浦发银行
python -m src.cli.main add 159919   # 沪深300ETF
```

### 4. Run a backtest

```bash
python -m src.cli.main backtest \
  --strategy macross \
  --start 2024-01-01 \
  --end 2025-01-01
```

### 5. Run the demo

```bash
python demo.py
```

## CLI Commands

| Command | Description |
|---------|-------------|
| `init` | Initialize config and database |
| `add <symbol> [name]` | Add symbol to watchlist and download history |
| `remove <symbol>` | Remove symbol from watchlist |
| `list` | List all watched symbols |
| `backtest --strategy <name> --start <date> --end <date> [--symbols ...] [--params k=v,...]` | Run historical backtest |
| `sim start [--strategy <name>] [--interval <seconds>]` | Start real-time paper trading simulation |
| `sim stop` | Stop running simulation |
| `status` | Show account, positions, and risk report |
| `order <symbol> buy\|sell <quantity> [--price <limit>]` | Place a manual order |
| `risk report` | Generate risk management report |

### Strategy Parameters

Pass custom parameters via `--params`:

```bash
# MA Cross with custom periods
python -m src.cli.main backtest --strategy macross --start 2024-01-01 --end 2025-01-01 \
  --params "fast_period=10,slow_period=30,quantity_pct=0.5"

# RSI with custom thresholds
python -m src.cli.main backtest --strategy rsi --start 2024-01-01 --end 2025-01-01 \
  --params "period=14,oversold=25,overbought=75"

# Grid with 10 levels, 3% spacing
python -m src.cli.main backtest --strategy grid --start 2024-01-01 --end 2025-01-01 \
  --params "grid_levels=10,grid_spacing_pct=3.0"
```

## Configuration

All settings in [config/settings.yaml](config/settings.yaml):

- **account**: Initial cash amount
- **fees**: Commission rate, minimum commission, stamp tax, transfer fee
- **slippage**: Type (fixed/percentage) and magnitude
- **risk**: Position limits, drawdown limits, stop loss thresholds
- **data_feed**: Source selection, cache format, rate limiting
- **backtest**: Benchmark index, frequency

## Real-Market Integration Guide

All trading operations go through the `BrokerBase` abstract class ([src/broker/base.py](src/broker/base.py)). The system currently uses `SimulatedBroker` for backtesting and paper trading.

### To connect a real broker:

1. Implement a new class inheriting from `BrokerBase`:

```python
from src.broker.base import BrokerBase
from src.broker.types import Order

class EasyTraderBroker(BrokerBase):
    def submit_order(self, order: Order) -> Order:
        # Call easytrader API to place real order
        ...
        return order

    def cancel_order(self, order_id: str) -> bool:
        ...

    def get_pending_orders(self) -> list[Order]:
        ...

    def get_trades(self) -> list:
        ...

    def get_positions(self) -> dict:
        ...

    def get_account_summary(self) -> dict:
        ...
```

2. Swap the broker in engine initialization:

```python
# In BacktestEngine.run() or SimulationEngine.__init__():
# Change: self._broker = SimulatedBroker(config)
# To:     self._broker = EasyTraderBroker(config)
```

### Supported real-broker APIs (for reference):

| Broker API | Description | Link |
|-----------|-------------|------|
| easytrader | 华泰/银河/广发 etc. | github.com/shidenggui/easytrader |
| QMT / XtQuant | 迅投 QMT 量化终端 | 券商提供 |
| JoinQuant (聚宽) | Cloud quantitative platform | joinquant.com |

## Writing a Custom Strategy

Subclass `StrategyBase` and implement `on_bar()`:

```python
from src.strategy.base import StrategyBase
from src.data_feed.base import Bar
import pandas as pd

class MyStrategy(StrategyBase):
    def on_bar(self, bars: dict[str, Bar], dt: pd.Timestamp):
        super().on_bar(bars, dt)

        for symbol, bar in bars.items():
            history = self.get_history(symbol, lookback=20)
            if history is None:
                continue

            # Your trading logic here
            if self._should_buy(history):
                qty = int(self.account.cash * 0.1 / bar.close / 100) * 100
                if qty >= 100:
                    self.account.buy(symbol, qty, bar.close)

            elif self._should_sell(symbol):
                self.account.sell_all(symbol, bar.close)
```

Then register it in `src/cli/main.py`'s `strategy_map` and run backtests normally.

## Data Sources

- **akshare** (default): Free, no registration. Covers A-shares, funds, indices.
- **baostock**: Alternative free source. Can be added by implementing a `BaostockFeed` class inheriting `DataFeedBase`.

## License

MIT
