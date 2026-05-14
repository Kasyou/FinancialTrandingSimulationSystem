"""Performance metrics computation for backtest results."""

import numpy as np
import pandas as pd


def compute_metrics(
    equity_curve: pd.DataFrame,
    trades: list,
    benchmark_curve: pd.Series | None = None,
    risk_free_rate: float = 0.03,
) -> dict:
    """Compute comprehensive performance metrics from a backtest.

    Args:
        equity_curve: DataFrame with 'total_value' column, indexed by datetime.
        trades: List of Trade objects.
        benchmark_curve: Optional benchmark equity curve (e.g.,沪深300).
        risk_free_rate: Annual risk-free rate (default 3%).

    Returns:
        dict of metrics.
    """
    if equity_curve.empty or "total_value" not in equity_curve.columns:
        return {"error": "Empty equity curve"}

    values = equity_curve["total_value"].values
    initial_value = values[0]
    final_value = values[-1]

    # Returns
    total_return = (final_value - initial_value) / initial_value
    daily_returns = equity_curve["total_value"].pct_change().dropna()

    # Trading days per year
    n_days = len(daily_returns)
    years = n_days / 252 if n_days > 0 else 1

    # Annualized return (CAGR)
    if years > 0 and initial_value > 0:
        annual_return = (final_value / initial_value) ** (1 / years) - 1
    else:
        annual_return = 0.0

    # Sharpe ratio
    if len(daily_returns) > 1:
        excess = daily_returns - risk_free_rate / 252
        sharpe = float(np.sqrt(252) * excess.mean() / (daily_returns.std() + 1e-10))
    else:
        sharpe = 0.0

    # Max drawdown
    cumulative = values / values[0]
    running_max = np.maximum.accumulate(cumulative)
    drawdowns = (cumulative - running_max) / running_max
    max_drawdown = float(drawdowns.min())  # negative value

    # Win/loss analysis — match buy-sell pairs per symbol using FIFO
    trade_pnls: list[float] = []
    # Group trades by symbol
    symbol_trades: dict[str, list] = {}
    for t in trades:
        symbol_trades.setdefault(t.symbol, []).append(t)

    for symbol, sym_trades in symbol_trades.items():
        sorted_trades = sorted(sym_trades, key=lambda x: x.trade_time)
        buy_queue: list[dict] = []
        for t in sorted_trades:
            if t.side.value == "buy":
                buy_queue.append({"qty": t.quantity, "price": t.price, "fee": t.fee})
            elif t.side.value == "sell" and buy_queue:
                sell_qty = t.quantity
                while sell_qty > 0 and buy_queue:
                    buy = buy_queue[0]
                    match_qty = min(sell_qty, buy["qty"])
                    # P&L = (sell_price - buy_price) * matched_qty - buy_fee_portion - sell_fee_portion
                    buy_fee_portion = buy["fee"] * (match_qty / buy["qty"]) if buy["qty"] > 0 else 0
                    sell_fee_portion = t.fee * (match_qty / t.quantity) if t.quantity > 0 else 0
                    pnl = (t.price - buy["price"]) * match_qty - buy_fee_portion - sell_fee_portion
                    trade_pnls.append(pnl)
                    buy["qty"] -= match_qty
                    buy["fee"] -= buy_fee_portion
                    sell_qty -= match_qty
                    if buy["qty"] <= 0:
                        buy_queue.pop(0)

    if trade_pnls:
        winning_trades = sum(1 for p in trade_pnls if p > 0)
        losing_trades = sum(1 for p in trade_pnls if p <= 0)
        win_rate = winning_trades / len(trade_pnls)
        avg_win = float(np.mean([p for p in trade_pnls if p > 0])) if winning_trades > 0 else 0.0
        avg_loss = float(np.mean([p for p in trade_pnls if p <= 0])) if losing_trades > 0 else 0.0
        total_pnl = float(sum(trade_pnls))
        gross_profit = sum(p for p in trade_pnls if p > 0)
        gross_loss = abs(sum(p for p in trade_pnls if p < 0))
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else (float("inf") if gross_profit > 0 else 0.0)
    else:
        winning_trades = 0
        losing_trades = 0
        win_rate = 0.0
        avg_win = 0.0
        avg_loss = 0.0
        total_pnl = 0.0
        profit_factor = 0.0

    # Sortino ratio
    if len(daily_returns) > 1:
        downside = daily_returns[daily_returns < 0]
        downside_std = downside.std() if len(downside) > 0 else 1e-10
        sortino = float(np.sqrt(252) * (daily_returns.mean() - risk_free_rate / 252) / downside_std)
    else:
        sortino = 0.0

    # Calmar ratio
    calmar = annual_return / abs(max_drawdown) if max_drawdown != 0 else 0.0

    # Benchmark comparison
    benchmark_return = None
    alpha = None
    beta = None
    if benchmark_curve is not None and len(benchmark_curve) > 1:
        bench_returns = benchmark_curve.pct_change().dropna()
        bench_total = (benchmark_curve.iloc[-1] - benchmark_curve.iloc[0]) / benchmark_curve.iloc[0]
        benchmark_return = bench_total
        # Beta & Alpha
        common = daily_returns.index.intersection(bench_returns.index)
        if len(common) > 10:
            aligned_daily = daily_returns.loc[common]
            aligned_bench = bench_returns.loc[common]
            cov = np.cov(aligned_daily, aligned_bench)
            beta = float(cov[0, 1] / cov[1, 1]) if cov[1, 1] > 0 else 1.0
            alpha = float(annual_return - (risk_free_rate + beta * (bench_total / years - risk_free_rate)))

    return {
        "initial_value": float(initial_value),
        "final_value": float(final_value),
        "total_return": float(total_return * 100),
        "annual_return": float(annual_return * 100),
        "sharpe_ratio": float(sharpe),
        "sortino_ratio": float(sortino),
        "calmar_ratio": float(calmar),
        "max_drawdown": float(max_drawdown * 100),
        "volatility": float(daily_returns.std() * np.sqrt(252) * 100),
        "win_rate": float(win_rate * 100),
        "total_trades": len(trades),
        "winning_trades": winning_trades,
        "losing_trades": losing_trades,
        "avg_win": float(avg_win),
        "avg_loss": float(avg_loss),
        "total_pnl": float(total_pnl),
        "profit_factor": float(profit_factor),
        "benchmark_return": float(benchmark_return * 100) if benchmark_return is not None else None,
        "alpha": float(alpha * 100) if alpha is not None else None,
        "beta": float(beta) if beta is not None else None,
    }


def plot_results(
    equity_curve: pd.DataFrame,
    metrics: dict,
    benchmark_curve: pd.Series | None = None,
    save_path: str | None = None,
):
    """Plot equity curve, drawdown, and metrics summary."""
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates

    if equity_curve.empty:
        print("No equity curve to plot.")
        return

    fig, axes = plt.subplots(3, 1, figsize=(14, 12), gridspec_kw={"height_ratios": [3, 1, 1]})

    # Panel 1: Equity curve
    ax1 = axes[0]
    values = equity_curve["total_value"].values
    cumulative = values / values[0]
    ax1.plot(equity_curve.index, cumulative, label="Strategy", color="#1f77b4", linewidth=1.5)
    if benchmark_curve is not None and len(benchmark_curve) > 1:
        bench_cum = benchmark_curve.values / benchmark_curve.values[0]
        ax1.plot(benchmark_curve.index, bench_cum, label="Benchmark (沪深300)", color="#ff7f0e", linewidth=1, alpha=0.8)
    ax1.set_ylabel("Cumulative Return", fontsize=11)
    ax1.set_title("Backtest Results — Equity Curve", fontsize=13, fontweight="bold")
    ax1.legend(loc="upper left")
    ax1.grid(True, alpha=0.3)
    ax1.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    plt.setp(ax1.xaxis.get_majorticklabels(), rotation=30, ha="right")

    # Panel 2: Drawdown
    ax2 = axes[1]
    running_max = np.maximum.accumulate(cumulative)
    drawdowns = (cumulative - running_max) / running_max * 100
    ax2.fill_between(equity_curve.index, 0, drawdowns, color="#d62728", alpha=0.5, label="Drawdown %")
    ax2.set_ylabel("Drawdown (%)", fontsize=11)
    ax2.legend(loc="lower left")
    ax2.grid(True, alpha=0.3)
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    plt.setp(ax2.xaxis.get_majorticklabels(), rotation=30, ha="right")

    # Panel 3: Metrics text
    ax3 = axes[2]
    ax3.axis("off")
    lines = [
        f"Total Return: {metrics.get('total_return', 0):.2f}%",
        f"Annual Return: {metrics.get('annual_return', 0):.2f}%",
        f"Sharpe Ratio: {metrics.get('sharpe_ratio', 0):.2f}",
        f"Sortino Ratio: {metrics.get('sortino_ratio', 0):.2f}",
        f"Calmar Ratio: {metrics.get('calmar_ratio', 0):.2f}",
        f"Max Drawdown: {metrics.get('max_drawdown', 0):.2f}%",
        f"Volatility: {metrics.get('volatility', 0):.2f}%",
        f"Win Rate: {metrics.get('win_rate', 0):.1f}%",
        f"Profit Factor: {metrics.get('profit_factor', 0):.2f}",
        f"Total Trades: {metrics.get('total_trades', 0)}",
        f"Total P&L: CNY {metrics.get('total_pnl', 0):,.2f}",
    ]
    if metrics.get("alpha") is not None:
        lines.append(f"Alpha: {metrics['alpha']:.2f}%")
        lines.append(f"Beta: {metrics.get('beta', 0):.2f}")
    if metrics.get("benchmark_return") is not None:
        lines.append(f"Benchmark Return: {metrics['benchmark_return']:.2f}%")

    text = "\n".join(lines)
    ax3.text(0.02, 0.95, text, transform=ax3.transAxes, fontsize=10,
             verticalalignment="top", fontfamily="monospace",
             bbox=dict(boxstyle="round", facecolor="wheat", alpha=0.3))

    plt.tight_layout()
    if save_path:
        plt.savefig(save_path, dpi=150, bbox_inches="tight")
        print(f"Chart saved to {save_path}")
    else:
        plt.show()
    plt.close()
