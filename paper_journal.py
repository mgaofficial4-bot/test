"""Persistent SQLite paper-trading ledger with Daily, Weekly, and Monthly P&L and accuracy reporting."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import threading
from typing import Any

from app.strategy_engine import (
    DEFAULT_DAILY_LOSS_LIMIT,
    DEFAULT_DAILY_PROFIT_TARGET,
    DEFAULT_FEE_PER_TRADE,
    DEFAULT_LOTS,
    IST,
    NIFTY_LOT_SIZE,
    apply_daily_pnl_lock,
    calculate_trade_pnl,
    summarize_trades,
)


def _week_bounds_from_date(dt: datetime) -> tuple[str, str]:
    iso_year, iso_week, _ = dt.isocalendar()
    week_key = f"{iso_year}-W{iso_week:02d}"
    monday = dt - timedelta(days=dt.weekday())
    friday = monday + timedelta(days=4)
    if monday.month == friday.month:
        label = f"{monday.strftime('%d')}–{friday.strftime('%d %b %Y')}"
    else:
        label = f"{monday.strftime('%d %b')}–{friday.strftime('%d %b %Y')}"
    return week_key, label


class PaperJournal:
    """Thread-safe SQLite paper-trade store with daily, weekly, and monthly aggregations."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS paper_trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trade_date TEXT NOT NULL,
                    week_key TEXT NOT NULL,
                    week_label TEXT NOT NULL,
                    month_key TEXT NOT NULL,
                    month_label TEXT NOT NULL,
                    side TEXT NOT NULL,
                    strike INTEGER NOT NULL,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    signal_time_epoch INTEGER NOT NULL,
                    signal_time TEXT NOT NULL,
                    entry_time_epoch INTEGER NOT NULL,
                    entry_time TEXT NOT NULL,
                    exit_time_epoch INTEGER,
                    exit_time TEXT,
                    entry_price REAL NOT NULL,
                    target_price REAL NOT NULL,
                    sl_price REAL NOT NULL,
                    exit_price REAL,
                    lots INTEGER NOT NULL,
                    lot_size INTEGER NOT NULL,
                    qty INTEGER NOT NULL,
                    points REAL NOT NULL DEFAULT 0.0,
                    gross_pnl REAL NOT NULL DEFAULT 0.0,
                    fee REAL NOT NULL DEFAULT 50.0,
                    net_pnl REAL NOT NULL DEFAULT -50.0,
                    status TEXT NOT NULL DEFAULT 'OPEN',
                    source_mode TEXT NOT NULL DEFAULT 'LIVE',
                    created_at TEXT NOT NULL,
                    orig_target_price REAL,
                    orig_sl_price REAL,
                    orig_exit_time_epoch INTEGER,
                    orig_exit_time TEXT,
                    orig_exit_price REAL,
                    orig_status TEXT
                )
                """
            )
            existing_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(paper_trades)").fetchall()
            }
            migrations = {
                "orig_target_price": "REAL",
                "orig_sl_price": "REAL",
                "orig_exit_time_epoch": "INTEGER",
                "orig_exit_time": "TEXT",
                "orig_exit_price": "REAL",
                "orig_status": "TEXT",
                "max_high_price": "REAL",
                "min_low_price": "REAL",
            }
            for col_name, col_type in migrations.items():
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE paper_trades ADD COLUMN {col_name} {col_type}")
            conn.execute(
                """
                UPDATE paper_trades
                SET orig_target_price = target_price,
                    orig_sl_price = sl_price,
                    orig_exit_time_epoch = exit_time_epoch,
                    orig_exit_time = exit_time,
                    orig_exit_price = exit_price,
                    orig_status = status
                WHERE orig_status IS NULL
                """
            )
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_trade_signal
                ON paper_trades (trade_date, symbol, signal_time_epoch, source_mode)
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_trades_date_mode ON paper_trades (trade_date, source_mode)"
            )
            conn.commit()

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        return {k: row[k] for k in row.keys()}

    def get_open_trade_for_side(self, side: str, source_mode: str = "LIVE") -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM paper_trades
                WHERE side = ? AND source_mode = ? AND status = 'OPEN'
                ORDER BY id DESC LIMIT 1
                """,
                (side, source_mode),
            ).fetchone()
            return self._row_to_dict(row) if row else None

    def trade_exists(self, trade_date: str, symbol: str, signal_time_epoch: int, source_mode: str = "LIVE") -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM paper_trades
                WHERE trade_date = ? AND symbol = ? AND signal_time_epoch = ? AND source_mode = ?
                LIMIT 1
                """,
                (trade_date, symbol, int(signal_time_epoch), source_mode),
            ).fetchone()
            return row is not None

    def get_last_trade_entry_epoch(
        self,
        trade_date: str | None = None,
        source_mode: str = "LIVE",
        max_epoch: int | None = None,
    ) -> int | None:
        target_date = trade_date or datetime.now(IST).strftime("%Y-%m-%d")
        with self._lock, self._connect() as conn:
            if max_epoch is not None:
                row = conn.execute(
                    """
                    SELECT MAX(entry_time_epoch) AS last_ep FROM paper_trades
                    WHERE trade_date = ? AND source_mode = ? AND entry_time_epoch <= ?
                    """,
                    (target_date, source_mode, int(max_epoch)),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT MAX(entry_time_epoch) AS last_ep FROM paper_trades
                    WHERE trade_date = ? AND source_mode = ?
                    """,
                    (target_date, source_mode),
                ).fetchone()
            if row and row["last_ep"] is not None:
                return int(row["last_ep"])
            return None

    def has_trade_within_cooldown(
        self,
        trade_date: str,
        entry_time_epoch: int,
        cooldown_sec: int,
        source_mode: str = "LIVE",
    ) -> bool:
        if cooldown_sec <= 0:
            return False
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM paper_trades
                WHERE trade_date = ? AND source_mode = ?
                  AND ABS(entry_time_epoch - ?) < ?
                LIMIT 1
                """,
                (trade_date, source_mode, int(entry_time_epoch), int(cooldown_sec)),
            ).fetchone()
            return row is not None

    def get_open_trades(self, source_mode: str = "LIVE") -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM paper_trades
                WHERE source_mode = ? AND status = 'OPEN'
                ORDER BY id DESC
                """,
                (source_mode,),
            ).fetchall()
            return [self._row_to_dict(r) for r in rows]

    def open_trade(
        self,
        *,
        side: str,
        strike: int,
        symbol: str,
        timeframe: str,
        signal_time_epoch: int,
        entry_time_epoch: int,
        entry_price: float,
        target_price: float,
        sl_price: float,
        lots: int = DEFAULT_LOTS,
        lot_size: int = NIFTY_LOT_SIZE,
        fee_per_trade: float = DEFAULT_FEE_PER_TRADE,
        source_mode: str = "LIVE",
    ) -> dict[str, Any] | None:
        entry_dt = datetime.fromtimestamp(int(entry_time_epoch), tz=IST)
        sig_dt = datetime.fromtimestamp(int(signal_time_epoch), tz=IST)
        trade_date = entry_dt.strftime("%Y-%m-%d")
        week_key, week_label = _week_bounds_from_date(entry_dt)
        month_key = entry_dt.strftime("%Y-%m")
        month_label = entry_dt.strftime("%B %Y")
        signal_time = sig_dt.strftime("%H:%M")
        entry_time = entry_dt.strftime("%H:%M:%S")
        now_iso = datetime.now(IST).isoformat()

        pnl = calculate_trade_pnl(
            entry_price=entry_price,
            exit_price=entry_price,
            lots=lots,
            lot_size=lot_size,
            fee_per_trade=fee_per_trade,
        )

        with self._lock, self._connect() as conn:
            try:
                cur = conn.execute(
                    """
                    INSERT INTO paper_trades (
                        trade_date, week_key, week_label, month_key, month_label,
                        side, strike, symbol, timeframe,
                        signal_time_epoch, signal_time, entry_time_epoch, entry_time,
                        entry_price, target_price, sl_price,
                        lots, lot_size, qty, points, gross_pnl, fee, net_pnl,
                        status, source_mode, created_at,
                        orig_target_price, orig_sl_price, orig_status,
                        max_high_price, min_low_price
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?, ?, ?, ?, 'OPEN', ?, ?)
                    """,
                    (
                        trade_date,
                        week_key,
                        week_label,
                        month_key,
                        month_label,
                        side,
                        int(strike),
                        symbol,
                        timeframe,
                        int(signal_time_epoch),
                        signal_time,
                        int(entry_time_epoch),
                        entry_time,
                        round(float(entry_price), 2),
                        round(float(target_price), 2),
                        round(float(sl_price), 2),
                        pnl["lots"],
                        pnl["lot_size"],
                        pnl["qty"],
                        pnl["points"],
                        pnl["gross_pnl"],
                        pnl["fee"],
                        pnl["net_pnl"],
                        source_mode,
                        now_iso,
                        round(float(target_price), 2),
                        round(float(sl_price), 2),
                        round(float(entry_price), 2),
                        round(float(entry_price), 2),
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM paper_trades WHERE id = ?", (cur.lastrowid,)).fetchone()
                return self._row_to_dict(row) if row else None
            except sqlite3.IntegrityError:
                return None

    def update_open_trade_mtm(self, trade_id: int, current_ltp: float) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM paper_trades WHERE id = ? AND status = 'OPEN'", (trade_id,)).fetchone()
            if not row:
                return None
            pnl = calculate_trade_pnl(
                entry_price=float(row["entry_price"]),
                exit_price=float(current_ltp),
                lots=int(row["lots"]),
                lot_size=int(row["lot_size"]),
                fee_per_trade=float(row["fee"]),
            )
            ltp_r = round(float(current_ltp), 2)
            prev_hi = float(row["max_high_price"]) if row["max_high_price"] is not None else float(row["entry_price"])
            prev_lo = float(row["min_low_price"]) if row["min_low_price"] is not None else float(row["entry_price"])
            new_hi = round(max(prev_hi, ltp_r), 2)
            new_lo = round(min(prev_lo, ltp_r), 2)
            conn.execute(
                """
                UPDATE paper_trades
                SET points = ?, gross_pnl = ?, net_pnl = ?,
                    max_high_price = ?, min_low_price = ?
                WHERE id = ?
                """,
                (pnl["points"], pnl["gross_pnl"], pnl["net_pnl"], new_hi, new_lo, trade_id),
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM paper_trades WHERE id = ?", (trade_id,)).fetchone()
            return self._row_to_dict(updated) if updated else None

    def close_trade(
        self,
        trade_id: int,
        *,
        exit_price: float,
        status: str,
        exit_time_epoch: int | None = None,
    ) -> dict[str, Any] | None:
        now_epoch = int(exit_time_epoch or datetime.now(IST).timestamp())
        exit_dt = datetime.fromtimestamp(now_epoch, tz=IST)
        exit_time = exit_dt.strftime("%H:%M:%S")

        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM paper_trades WHERE id = ? AND status = 'OPEN'", (trade_id,)).fetchone()
            if not row:
                return None
            pnl = calculate_trade_pnl(
                entry_price=float(row["entry_price"]),
                exit_price=float(exit_price),
                lots=int(row["lots"]),
                lot_size=int(row["lot_size"]),
                fee_per_trade=float(row["fee"]),
            )
            exit_r = round(float(exit_price), 2)
            prev_hi = float(row["max_high_price"]) if row["max_high_price"] is not None else float(row["entry_price"])
            prev_lo = float(row["min_low_price"]) if row["min_low_price"] is not None else float(row["entry_price"])
            final_hi = round(max(prev_hi, exit_r), 2)
            final_lo = round(min(prev_lo, exit_r), 2)
            conn.execute(
                """
                UPDATE paper_trades
                SET exit_time_epoch = ?, exit_time = ?, exit_price = ?,
                    points = ?, gross_pnl = ?, net_pnl = ?, status = ?,
                    max_high_price = ?, min_low_price = ?,
                    orig_exit_time_epoch = COALESCE(orig_exit_time_epoch, ?),
                    orig_exit_time = COALESCE(orig_exit_time, ?),
                    orig_exit_price = COALESCE(orig_exit_price, ?),
                    orig_status = CASE WHEN orig_status IS NULL OR orig_status = 'OPEN' THEN ? ELSE orig_status END
                WHERE id = ?
                """,
                (
                    now_epoch,
                    exit_time,
                    exit_r,
                    pnl["points"],
                    pnl["gross_pnl"],
                    pnl["net_pnl"],
                    status,
                    final_hi,
                    final_lo,
                    now_epoch,
                    exit_time,
                    exit_r,
                    status,
                    trade_id,
                ),
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM paper_trades WHERE id = ?", (trade_id,)).fetchone()
            return self._row_to_dict(updated) if updated else None

    def clear_trades(self, source_mode: str = "DEMO") -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM paper_trades WHERE source_mode = ?", (source_mode,))
            conn.commit()
            return int(cur.rowcount or 0)

    def cleanup_out_of_range_trades(self, min_price: float = 240.0, max_price: float = 280.0) -> int:
        """Remove any trades whose entry_price falls outside the allowed [min_price, max_price] band."""
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM paper_trades WHERE entry_price < ? OR entry_price > ?",
                (float(min_price), float(max_price)),
            )
            conn.commit()
            return int(cur.rowcount or 0)

    def get_trades_for_date(self, trade_date: str | None = None, source_mode: str = "LIVE") -> list[dict[str, Any]]:
        target_date = trade_date or datetime.now(IST).strftime("%Y-%m-%d")
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM paper_trades
                WHERE trade_date = ? AND source_mode = ?
                ORDER BY entry_time_epoch ASC, id ASC
                """,
                (target_date, source_mode),
            ).fetchall()
            return [self._row_to_dict(r) for r in rows]

    def get_all_trades(self, source_mode: str = "LIVE") -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM paper_trades
                WHERE source_mode = ?
                ORDER BY entry_time_epoch ASC, id ASC
                """,
                (source_mode,),
            ).fetchall()
            return [self._row_to_dict(r) for r in rows]

    def apply_recalculated_trades(self, updates: list[dict[str, Any]]) -> int:
        if not updates:
            return 0
        with self._lock, self._connect() as conn:
            for item in updates:
                conn.execute(
                    """
                    UPDATE paper_trades
                    SET target_price = ?, sl_price = ?,
                        exit_time_epoch = ?, exit_time = ?, exit_price = ?,
                        lots = ?, lot_size = ?, qty = ?,
                        points = ?, gross_pnl = ?, fee = ?, net_pnl = ?, status = ?
                    WHERE id = ?
                    """,
                    (
                        item["target_price"],
                        item["sl_price"],
                        item["exit_time_epoch"],
                        item["exit_time"],
                        item["exit_price"],
                        item["lots"],
                        item["lot_size"],
                        item["qty"],
                        item["points"],
                        item["gross_pnl"],
                        item["fee"],
                        item["net_pnl"],
                        item["status"],
                        int(item["id"]),
                    ),
                )
            conn.commit()
            return len(updates)

    def get_available_dates(self, source_mode: str = "LIVE") -> list[str]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT trade_date FROM paper_trades WHERE source_mode = ? ORDER BY trade_date DESC",
                (source_mode,),
            ).fetchall()
            return [str(r["trade_date"]) for r in rows]

    def _filter_trades_by_daily_lock(
        self,
        trades: list[dict[str, Any]],
        *,
        daily_lock_enabled: bool = False,
        daily_profit_target: float = DEFAULT_DAILY_PROFIT_TARGET,
        daily_loss_limit: float = DEFAULT_DAILY_LOSS_LIMIT,
    ) -> list[dict[str, Any]]:
        if not daily_lock_enabled:
            return trades
        by_day: dict[str, list[dict[str, Any]]] = {}
        for t in trades:
            by_day.setdefault(str(t["trade_date"]), []).append(t)
        filtered: list[dict[str, Any]] = []
        for day_trades in by_day.values():
            kept, _ = apply_daily_pnl_lock(
                day_trades,
                enabled=True,
                profit_target=daily_profit_target,
                loss_limit=daily_loss_limit,
            )
            filtered.extend(kept)
        return filtered

    def get_daily_report(
        self,
        trade_date: str | None = None,
        source_mode: str = "LIVE",
        *,
        daily_lock_enabled: bool = False,
        daily_profit_target: float = DEFAULT_DAILY_PROFIT_TARGET,
        daily_loss_limit: float = DEFAULT_DAILY_LOSS_LIMIT,
    ) -> dict[str, Any]:
        target_date = trade_date or datetime.now(IST).strftime("%Y-%m-%d")
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM paper_trades
                WHERE trade_date = ? AND source_mode = ?
                ORDER BY entry_time_epoch DESC, id DESC
                """,
                (target_date, source_mode),
            ).fetchall()
            raw_trades = [self._row_to_dict(r) for r in rows]
        trades, lock_info = apply_daily_pnl_lock(
            raw_trades,
            enabled=daily_lock_enabled,
            profit_target=daily_profit_target,
            loss_limit=daily_loss_limit,
        )
        return {
            "date": target_date,
            "source_mode": source_mode,
            "trades": trades,
            "summary": summarize_trades(trades),
            "daily_lock": lock_info,
            "available_dates": self.get_available_dates(source_mode),
        }

    def get_weekly_report(
        self,
        source_mode: str = "LIVE",
        *,
        daily_lock_enabled: bool = False,
        daily_profit_target: float = DEFAULT_DAILY_PROFIT_TARGET,
        daily_loss_limit: float = DEFAULT_DAILY_LOSS_LIMIT,
    ) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM paper_trades
                WHERE source_mode = ?
                ORDER BY week_key DESC, entry_time_epoch DESC
                """,
                (source_mode,),
            ).fetchall()

        all_trades = self._filter_trades_by_daily_lock(
            [self._row_to_dict(r) for r in rows],
            daily_lock_enabled=daily_lock_enabled,
            daily_profit_target=daily_profit_target,
            daily_loss_limit=daily_loss_limit,
        )

        buckets: dict[str, list[dict[str, Any]]] = {}
        labels: dict[str, str] = {}
        for d in all_trades:
            wk = d["week_key"]
            buckets.setdefault(wk, []).append(d)
            labels[wk] = d["week_label"]

        result: list[dict[str, Any]] = []
        for wk in sorted(buckets.keys(), reverse=True):
            items = buckets[wk]
            summary = summarize_trades(items)
            days = len({t["trade_date"] for t in items})
            result.append(
                {
                    "week_key": wk,
                    "week_label": labels[wk],
                    "trading_days": days,
                    **summary,
                }
            )
        return result

    def get_monthly_report(
        self,
        source_mode: str = "LIVE",
        *,
        daily_lock_enabled: bool = False,
        daily_profit_target: float = DEFAULT_DAILY_PROFIT_TARGET,
        daily_loss_limit: float = DEFAULT_DAILY_LOSS_LIMIT,
    ) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM paper_trades
                WHERE source_mode = ?
                ORDER BY month_key DESC, entry_time_epoch DESC
                """,
                (source_mode,),
            ).fetchall()

        all_trades = self._filter_trades_by_daily_lock(
            [self._row_to_dict(r) for r in rows],
            daily_lock_enabled=daily_lock_enabled,
            daily_profit_target=daily_profit_target,
            daily_loss_limit=daily_loss_limit,
        )

        buckets: dict[str, list[dict[str, Any]]] = {}
        labels: dict[str, str] = {}
        for d in all_trades:
            mk = d["month_key"]
            buckets.setdefault(mk, []).append(d)
            labels[mk] = d["month_label"]

        result: list[dict[str, Any]] = []
        for mk in sorted(buckets.keys(), reverse=True):
            items = buckets[mk]
            summary = summarize_trades(items)
            days = len({t["trade_date"] for t in items})
            result.append(
                {
                    "month_key": mk,
                    "month_label": labels[mk],
                    **summary,
                }
            )
        return result
