"""Akshare-based data feed implementation."""

import time
from datetime import datetime

import pandas as pd
from loguru import logger

from .base import Bar, DataFeedBase

MAX_RETRIES = 3
RETRY_DELAY = 3.0  # seconds between retries


class AkshareFeed(DataFeedBase):
    """Market data feed powered by akshare (free, no registration needed)."""

    def __init__(self, rate_limit: float = 1.0):
        self._rate_limit = rate_limit
        self._last_call = 0.0

    def _call_with_retry(self, fn, *args, **kwargs):
        """Call a function with retry on network errors."""
        last_err = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                self._throttle()
                return fn(*args, **kwargs)
            except Exception as e:
                last_err = e
                if attempt < MAX_RETRIES:
                    logger.warning(f"API call failed (attempt {attempt}/{MAX_RETRIES}): {e}")
                    time.sleep(RETRY_DELAY)
        raise last_err

    def _throttle(self):
        now = time.monotonic()
        elapsed = now - self._last_call
        if elapsed < self._rate_limit:
            time.sleep(self._rate_limit - elapsed)
        self._last_call = time.monotonic()

    def _normalise_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Rename akshare columns to our standard names."""
        column_map = {
            "日期": "date",
            "开盘": "open",
            "收盘": "close",
            "最高": "high",
            "最低": "low",
            "成交量": "volume",
            "成交额": "amount",
            "振幅": "amplitude",
            "涨跌幅": "pct_change",
            "涨跌额": "change",
            "换手率": "turnover",
        }
        df = df.rename(columns=column_map)
        cols = ["date", "open", "close", "high", "low", "volume", "amount"]
        available = [c for c in cols if c in df.columns]
        return df[available]

    def fetch_daily(
        self, symbol: str, start_date: str, end_date: str
    ) -> pd.DataFrame:
        """Fetch daily OHLCV from akshare.

        symbol format: '000001' (SZ), '600000' (SH), or '159919' (fund)
        """
        import akshare as ak

        logger.info(f"Fetching daily data for {symbol} [{start_date} -> {end_date}]")

        raw = self._call_with_retry(
            ak.stock_zh_a_hist,
            symbol=symbol,
            period="daily",
            start_date=start_date,
            end_date=end_date,
            adjust="qfq",
        )
        if raw is None or raw.empty:
            logger.warning(f"No data returned for {symbol}")
            return pd.DataFrame()

        df = self._normalise_columns(raw)
        df["date"] = pd.to_datetime(df["date"])
        df["symbol"] = symbol
        df = df.sort_values("date").reset_index(drop=True)
        return df

    def fetch_realtime(self, symbols: list[str]) -> dict[str, Bar]:
        """Fetch latest snapshot from akshare spot API."""
        import akshare as ak

        logger.info(f"Fetching real-time data for {len(symbols)} symbols")

        try:
            df = self._call_with_retry(ak.stock_zh_a_spot_em)
        except Exception as e:
            logger.error(f"Failed to fetch real-time data: {e}")
            return {}

        code_col = "代码"
        if code_col not in df.columns:
            return {}

        df = df[df[code_col].isin(symbols)]
        result: dict[str, Bar] = {}
        now = datetime.now()

        for _, row in df.iterrows():
            code = str(row[code_col])
            try:
                bar = Bar(
                    symbol=code,
                    datetime=now,
                    open=float(row.get("今开", 0) or 0),
                    high=float(row.get("最高", 0) or 0),
                    low=float(row.get("最低", 0) or 0),
                    close=float(row.get("最新价", 0) or 0),
                    volume=int(row.get("成交量", 0) or 0),
                    amount=float(row.get("成交额", 0) or 0),
                )
                result[code] = bar
            except (ValueError, TypeError) as e:
                logger.warning(f"Failed to parse real-time bar for {code}: {e}")

        return result

    def search_symbol(self, keyword: str) -> list[dict]:
        """Search A-share stocks/funds by keyword.

        Returns list of dicts with keys: symbol, name, type
        """
        import akshare as ak

        results: list[dict] = []

        # Search stocks
        try:
            stock_df = ak.stock_info_a_code_name()
            mask = (
                stock_df["名称"].str.contains(keyword, na=False)
                if "名称" in stock_df.columns
                else pd.Series(dtype=bool)
            )
            if not mask.empty:
                matched = stock_df[mask]
                for _, row in matched.head(20).iterrows():
                    results.append({
                        "symbol": str(row["代码"]),
                        "name": str(row["名称"]),
                        "type": "stock",
                    })
        except Exception as e:
            logger.warning(f"Stock search failed: {e}")

        return results
