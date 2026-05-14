# 金融交易模拟系统

基于 Python 的 A 股股票与公募基金交易模拟平台。使用真实行情数据（akshare），在模拟环境中执行策略回测、纸面交易和风险评估。架构上通过 Broker 抽象层预留了实盘接口，可随时接入 easytrader、QMT 等真实券商 API。

## 功能特性

- **免费数据源** —— 基于 akshare 获取 A 股日线/分钟线历史与实时行情，本地 SQLite 缓存，一次下载反复使用
- **模拟券商** —— 完整建模 A 股 T+1 交割、交易费用（佣金最低5元、印花税单向0.1%、过户费双向0.002%）、滑点
- **回测引擎** —— 时间驱动事件循环，支持日线回测，输出完整权益曲线与回撤曲线
- **绩效指标** —— 年化收益率、夏普比率、索提诺比率、卡尔玛比率、最大回撤、胜率、盈亏比、盈利因子，支持与沪深300基准对比
- **内置策略** —— 双均线交叉（金叉死叉）、RSI 超买超卖、网格交易
- **风控模块** —— 可配置的单标仓位上限、行业集中度限制、全局最大回撤熔断、单笔止损强平
- **命令行界面** —— 一键初始化、数据管理、回测、模拟交易、手动下单、风控报告
- **实盘预留** —— 所有交易操作通过 `BrokerBase` 抽象类执行，当前使用 `SimulatedBroker`，未来实现 `LiveBroker` 即可切换实盘

## 项目结构

```
FinancialSystem/
├── config/
│   └── settings.yaml          # 全局配置：初始资金、费率、滑点、风控阈值、数据源
├── src/
│   ├── broker/                 # 订单执行抽象层
│   │   ├── base.py             #   BrokerBase 抽象类（实盘接入点）
│   │   ├── types.py            #   Order / Trade 数据结构与枚举
│   │   └── simulated.py        #   SimulatedBroker（T+1、三费、滑点建模）
│   ├── data_feed/              # 行情数据获取与缓存
│   │   ├── base.py             #   DataFeedBase 抽象类、Bar 数据结构
│   │   ├── akshare_feed.py     #   AkshareFeed 实现（免费、无需注册，自动重试）
│   │   └── cache.py            #   SQLite 本地缓存（日线数据持久化）
│   ├── portfolio/              # 账户与持仓管理
│   │   ├── account.py          #   Account 账户封装（便捷买卖接口、权益曲线记录）
│   │   └── position.py         #   Position 持仓数据结构
│   ├── risk/                   # 风控模块
│   │   └── manager.py          #   RiskManager（事前检查+事后监控+强平）
│   ├── strategy/               # 交易策略
│   │   ├── base.py             #   StrategyBase 基类（on_bar / on_tick 回调）
│   │   ├── ma_cross.py         #   双均线金叉死叉策略
│   │   ├── rsi.py              #   RSI 超买超卖均值回归策略
│   │   └── grid.py             #   网格交易策略
│   ├── engine/                 # 执行引擎
│   │   ├── backtest.py         #   BacktestEngine（历史数据回放、事件驱动回测）
│   │   ├── simulation.py       #   SimulationEngine（实时行情模拟交易）
│   │   └── metrics.py          #   绩效指标计算 + Matplotlib 可视化
│   └── cli/                    # 命令行界面
│       └── main.py             #   全部 CLI 命令入口
├── data/                       # 本地缓存与数据库（Git 忽略）
├── demo.py                     # 一键演示脚本：数据加载 → 三策略对比 → 最佳策略报告 → 图表
├── requirements.txt
└── README.md
```

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 初始化

```bash
python -m src.cli.main init
```

这会在 `data/trading.db` 创建 SQLite 数据库。

### 3. 添加关注的标的（自动下载历史数据并缓存）

```bash
python -m src.cli.main add 000001    # 平安银行
python -m src.cli.main add 600000    # 浦发银行
python -m src.cli.main add 159919    # 沪深300ETF
```

数据下载后自动存入本地缓存，后续回测无需联网。

### 4. 运行回测

```bash
# 双均线策略回测
python -m src.cli.main backtest --strategy macross --start 2024-01-01 --end 2025-12-31

# RSI 策略回测
python -m src.cli.main backtest --strategy rsi --start 2024-01-01 --end 2025-12-31

# 网格策略回测，自定义参数
python -m src.cli.main backtest --strategy grid --start 2024-01-01 --end 2025-12-31 \
  --params "grid_levels=10,grid_spacing_pct=2.0"
```

去掉 `--no-plot`（默认）会自动弹出权益曲线和回撤曲线图表。

### 5. 一键演示

```bash
python demo.py
```

自动加载缓存数据，对比三种策略，输出最佳策略详细报告，保存图表至 `data/backtest_result.png`。

## CLI 命令参考

| 命令 | 说明 |
|------|------|
| `init` | 初始化配置文件和数据库 |
| `add <代码> [名称]` | 添加标的到自选列表，自动下载历史数据 |
| `remove <代码>` | 从自选列表移除 |
| `list` | 查看所有自选标的 |
| `backtest --strategy <名称> --start <日期> --end <日期> [--symbols ...] [--params k=v,...]` | 运行历史回测 |
| `sim start [--strategy <名称>] [--interval <秒>]` | 启动实时模拟交易 |
| `sim stop` | 停止模拟交易 |
| `status` | 查看账户资金、持仓与风控状态 |
| `order <代码> buy\|sell <数量> [--price <限价>]` | 手动下单（price=0 为市价单） |
| `risk report` | 生成风控报告 |

### 策略参数详解

通过 `--params` 传入，格式为 `key=value,key=value`：

```bash
# MA Cross：快线10日，慢线30日，每次用50%现金买入
python -m src.cli.main backtest --strategy macross \
  --start 2024-01-01 --end 2025-12-31 \
  --params "fast_period=10,slow_period=30,quantity_pct=0.5"

# RSI：超卖阈值25，超买阈值75
python -m src.cli.main backtest --strategy rsi \
  --start 2024-01-01 --end 2025-12-31 \
  --params "period=14,oversold=25,overbought=75"

# Grid：10层网格，每层间隔3%
python -m src.cli.main backtest --strategy grid \
  --start 2024-01-01 --end 2025-12-31 \
  --params "grid_levels=10,grid_spacing_pct=3.0"
```

## 配置文件说明

所有设置集中在 [config/settings.yaml](config/settings.yaml)：

| 配置项 | 说明 |
|--------|------|
| `account.initial_cash` | 初始资金（默认100万） |
| `fees.commission_rate` | 佣金费率（默认0.025%） |
| `fees.min_commission` | 最低佣金（默认5元） |
| `fees.stamp_tax_rate` | 印花税率（卖出0.1%） |
| `fees.transfer_fee_rate` | 过户费率（双向0.002%） |
| `slippage.enabled` | 是否启用滑点 |
| `slippage.type` | 滑点类型：fixed（固定BP）/ percentage（百分比） |
| `risk.max_position_pct` | 单一标的最大持仓占比 |
| `risk.max_drawdown_pct` | 全局最大回撤熔断线 |
| `risk.stop_loss_pct` | 单笔持仓止损比例 |
| `backtest.benchmark` | 基准指数代码（默认000300沪深300） |

## 实盘接入指南

所有交易操作通过 `BrokerBase` 抽象类（[src/broker/base.py](src/broker/base.py)）执行。系统当前使用 `SimulatedBroker` 进行模拟交易。

### 接入真实券商只需两步：

**第一步**：新建一个继承 `BrokerBase` 的类，接入券商 API：

```python
from src.broker.base import BrokerBase
from src.broker.types import Order

class EasyTraderBroker(BrokerBase):
    """华泰/银河/广发等券商接入"""
    def submit_order(self, order: Order) -> Order:
        # 调用 easytrader 下真实订单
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

**第二步**：在引擎中将 `SimulatedBroker` 替换为你的实现：

```python
# 回测引擎中：
self._broker = EasyTraderBroker(config)   # 原先：SimulatedBroker(config)

# 模拟引擎中同理
```

策略代码完全不用改动，因为它们只通过 `Account` → `BrokerBase` 接口下单。

### 可参考的真实券商 API：

| 券商 API | 支持券商 | 说明 |
|----------|----------|------|
| [easytrader](https://github.com/shidenggui/easytrader) | 华泰、银河、广发等 | Python 开源，免费 |
| QMT / XtQuant | 迅投 | 券商提供的量化终端 |
| [聚宽](https://www.joinquant.com) | 云端 | 在线量化平台 |

## 自定义策略

继承 `StrategyBase`，实现 `on_bar()` 方法即可：

```python
from src.strategy.base import StrategyBase
from src.data_feed.base import Bar
import pandas as pd

class MyStrategy(StrategyBase):
    def on_bar(self, bars: dict[str, Bar], dt: pd.Timestamp):
        super().on_bar(bars, dt)

        for symbol, bar in bars.items():
            # 获取最近 20 根 K 线
            history = self.get_history(symbol, lookback=20)
            if history is None:
                continue

            # 你的交易逻辑
            if self._should_buy(history):
                # 按整手（100股）买入
                qty = int(self.account.cash * 0.1 / bar.close / 100) * 100
                if qty >= 100:
                    self.account.buy(symbol, qty)

            elif self._should_sell(symbol):
                self.account.sell_all(symbol)
```

然后在 `src/cli/main.py` 的 `strategy_map` 中注册你的策略即可通过 CLI 调用。

## 数据源

- **akshare**（默认）：完全免费，无需注册，覆盖 A 股、基金、指数
- **baostock**：备选免费数据源，实现 `BaostockFeed` 继承 `DataFeedBase` 即可切换

## 回测报告示例

```
============================================================
  BACKTEST PERFORMANCE REPORT
============================================================
  Initial Value:      CNY 1,000,000.00
  Final Value:        CNY 2,394,645.64
  Total Return:            139.46%
  Annual Return:            55.42%

  Sharpe Ratio:               2.18
  Sortino Ratio:              3.09
  Calmar Ratio:               7.74

  Max Drawdown:             -7.16%
  Volatility (ann.):        19.75%

  Win Rate:                  54.5%
  Profit Factor:             20.01
  Total Trades:                 23
  Winning Trades:                6
  Losing Trades:                 5
  Avg Win:            CNY   215,706.07
  Avg Loss:           CNY   -12,935.28
  Total P&L:          CNY 1,229,560.01
============================================================
```

## 系统要求

- Python 3.10+
- 依赖：akshare、pandas、numpy、loguru、pydantic、matplotlib、pyyaml

## License

MIT
