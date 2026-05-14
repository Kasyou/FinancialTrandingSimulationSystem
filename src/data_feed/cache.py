"""Local caching layer for market data."""

import os
import sqlite3
from datetime import datetime

import pandas as pd
from loguru import logger


class DataCache:
    """SQLite-backed cache for daily OHLCV data."""

    def __init__(self, db_path: str):
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._db_path = db_path
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self):
        conn = self._get_conn()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_bars (
                symbol TEXT NOT NULL,
                date TEXT NOT NULL,
                open REAL,
                high REAL,
                low REAL,
                close REAL,
                volume INTEGER,
                amount REAL,
                PRIMARY KEY (symbol, date)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS watchlist (
                symbol TEXT PRIMARY KEY,
                name TEXT,
                added_at TEXT DEFAULT (datetime('now'))
            )
        """)
        conn.commit()
        conn.close()

    def store_daily(self, symbol: str, df: pd.DataFrame):
        """Upsert daily bars into cache."""
        if df.empty:
            return
        conn = self._get_conn()
        rows = []
        for _, row in df.iterrows():
            dt = row["date"]
            if hasattr(dt, "strftime"):
                dt = dt.strftime("%Y%m%d")
            rows.append((
                symbol, dt,
                float(row["open"]), float(row["high"]),
                float(row["low"]), float(row["close"]),
                int(row.get("volume", 0)), float(row.get("amount", 0)),
            ))
        conn.executemany(
            """INSERT OR REPLACE INTO daily_bars
               (symbol, date, open, high, low, close, volume, amount)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            rows,
        )
        conn.commit()
        conn.close()
        logger.debug(f"Cached {len(rows)} bars for {symbol}")

    def load_daily(
        self, symbol: str, start_date: str, end_date: str
    ) -> pd.DataFrame:
        """Load cached bars. Returns empty DataFrame if no cache hit."""
        start_date = start_date.replace("-", "")
        end_date = end_date.replace("-", "")
        conn = self._get_conn()
        df = pd.read_sql_query(
            """SELECT date, open, high, low, close, volume, amount
               FROM daily_bars
               WHERE symbol = ? AND date >= ? AND date <= ?
               ORDER BY date ASC""",
            conn,
            params=(symbol, start_date, end_date),
        )
        conn.close()
        if df.empty:
            return df
        df["date"] = pd.to_datetime(df["date"])
        df["symbol"] = symbol
        return df

    def get_cached_date_range(self, symbol: str) -> tuple[str, str] | None:
        """Return (min_date, max_date) for cached data, or None."""
        conn = self._get_conn()
        row = conn.execute(
            "SELECT MIN(date), MAX(date) FROM daily_bars WHERE symbol=?",
            (symbol,),
        ).fetchone()
        conn.close()
        if row and row[0]:
            return (row[0], row[1])
        return None

    # --- Watchlist management ---

    def add_to_watchlist(self, symbol: str, name: str = ""):
        conn = self._get_conn()
        conn.execute(
            "INSERT OR REPLACE INTO watchlist (symbol, name) VALUES (?, ?)",
            (symbol, name),
        )
        conn.commit()
        conn.close()

    def remove_from_watchlist(self, symbol: str):
        conn = self._get_conn()
        conn.execute("DELETE FROM watchlist WHERE symbol=?", (symbol,))
        conn.commit()
        conn.close()

    def get_watchlist(self) -> list[dict]:
        conn = self._get_conn()
        rows = conn.execute(
            "SELECT symbol, name, added_at FROM watchlist ORDER BY added_at"
        ).fetchall()
        conn.close()
        return [{"symbol": r[0], "name": r[1], "added_at": r[2]} for r in rows]
