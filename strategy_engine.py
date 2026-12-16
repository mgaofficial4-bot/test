"""Strict Flat-Top Hammer strategy engine, time-window filter, P&L calculator, and 240-280 strike picker."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

IST = timezone(timedelta(hours=5, minutes=30))
SideKey = Literal["CE", "PE"]

DEFAULT_MIN_PREMIUM = 240.0
DEFAULT_MAX_PREMIUM = 280.0
DEFAULT_BUFFER_PTS = 1.0
DEFAULT_TARGET_PTS = 3.0
DEFAULT_SL_PTS = 3.0
DEFAULT_LOTS = 2
NIFTY_LOT_SIZE = 65
DEFAULT_FEE_PER_TRADE = 50.0
DEFAULT_START_TIME = "09:20"
DEFAULT_CUTOFF_TIME = "15:15"
DEFAULT_DAILY_PROFIT_TARGET = 1600.0
DEFAULT_DAILY_LOSS_LIMIT = 1500.0
DEFAULT_SIGNAL_COOLDOWN_MINS = 3


@dataclass
class Candle:
    time: int  # Unix epoch seconds (bucket start)
    open: float
    high: float
    low: float
    close: float
    volume: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class StrikeRow:
    strike: int
    ce_ltp: float = 0.0
    ce_volume: float = 0.0
    ce_oi: float = 0.0
    ce_symbol: str = ""
    pe_ltp: float = 0.0
    pe_volume: float = 0.0
    pe_oi: float = 0.0
    pe_symbol: str = ""


def epoch_to_ist_dt(epoch_sec: int) -> datetime:
    return datetime.fromtimestamp(int(epoch_sec), tz=IST)


def format_ist_hhmm(epoch_sec: int) -> str:
    return epoch_to_ist_dt(epoch_sec).strftime("%H:%M")


def format_ist_date(epoch_sec: int) -> str:
    return epoch_to_ist_dt(epoch_sec).strftime("%Y-%m-%d")


def normalize_hhmm(raw: str | None, fallback: str) -> str:
    text = (raw or "").strip()
    if len(text) == 5 and text[2] == ":":
        hh_s, mm_s = text.split(":", 1)
        if hh_s.isdigit() and mm_s.isdigit():
            hh, mm = int(hh_s), int(mm_s)
            if 0 <= hh <= 23 and 0 <= mm <= 59:
                return f"{hh:02d}:{mm:02d}"
    return fallback


def is_within_entry_window(
    hhmm: str,
    start_time: str = DEFAULT_START_TIME,
    cutoff_time: str = DEFAULT_CUTOFF_TIME,
) -> bool:
    """Return True if HH:MM is >= start_time (default 09:20) and <= cutoff_time."""
    start = normalize_hhmm(start_time, DEFAULT_START_TIME)
    cutoff = normalize_hhmm(cutoff_time, DEFAULT_CUTOFF_TIME)
    if cutoff < start:
        return False
    return start <= hhmm <= cutoff


def is_strict_flat_top_hammer(candle: Candle) -> bool:
    """Strict Flat-Top Hammer: Green + No Upper Wick (high == close) + Compulsory Lower Wick (low < open)."""
    o = round(float(candle.open), 2)
    h = round(float(candle.high), 2)
    l = round(float(candle.low), 2)
    c = round(float(candle.close), 2)
    is_green = c > o
    no_upper_wick = h == c
    has_lower_wick = l < o
    return is_green and no_upper_wick and has_lower_wick


def calculate_trade_pnl(
    entry_price: float,
    exit_price: float,
    lots: int = DEFAULT_LOTS,
    lot_size: int = NIFTY_LOT_SIZE,
    fee_per_trade: float = DEFAULT_FEE_PER_TRADE,
) -> dict[str, float | int]:
    """Compute exact points, gross INR, fee deduction, and net INR amount."""
    qty = max(1, int(lots)) * max(1, int(lot_size))
    points = round(float(exit_price) - float(entry_price), 2)
    gross = round(points * qty, 2)
    fee = round(float(fee_per_trade), 2)
    net = round(gross - fee, 2)
    return {
        "lots": int(lots),
        "lot_size": int(lot_size),
        "qty": qty,
        "points": points,
        "gross_pnl": gross,
        "fee": fee,
        "net_pnl": net,
    }


def pick_range_strike(
    rows: list[StrikeRow],
    side: SideKey,
    current_symbol: str = "",
    current_ltp: float | None = None,
    min_premium: float = DEFAULT_MIN_PREMIUM,
    max_premium: float = DEFAULT_MAX_PREMIUM,
    require_symbol: bool = True,
    keep_current_locked: bool = False,
) -> StrikeRow | None:
    """Keep current strike while inside [240, 280] (or locked in active trade), else pick closest to midpoint 260."""
    ltp_attr = "ce_ltp" if side == "CE" else "pe_ltp"
    sym_attr = "ce_symbol" if side == "CE" else "pe_symbol"
    midpoint = 0.5 * (min_premium + max_premium)

    def _row_ltp(row: StrikeRow) -> float:
        return float(getattr(row, ltp_attr, 0.0) or 0.0)

    def _row_sym(row: StrikeRow) -> str:
        return str(getattr(row, sym_attr, "") or "").strip()

    if current_symbol:
        for row in rows:
            sym = _row_sym(row)
            key = sym or str(row.strike)
            if key == current_symbol:
                effective_ltp = current_ltp if (current_ltp is not None and current_ltp > 0) else _row_ltp(row)
                if keep_current_locked or (min_premium <= effective_ltp <= max_premium):
                    return row
                break

    in_range = [
        row
        for row in rows
        if min_premium <= _row_ltp(row) <= max_premium and (not require_symbol or bool(_row_sym(row)))
    ]
    if in_range:
        return min(in_range, key=lambda r: (abs(_row_ltp(r) - midpoint), abs(r.strike)))

    positive = [
        row
        for row in rows
        if _row_ltp(row) > 0 and (not require_symbol or bool(_row_sym(row)))
    ]
    if positive:
        def _dist_to_band(row: StrikeRow) -> tuple[float, float]:
            px = _row_ltp(row)
            if px < min_premium:
                dist = min_premium - px
            elif px > max_premium:
                dist = px - max_premium
            else:
                dist = 0.0
            return (dist, abs(px - midpoint))

        return min(positive, key=_dist_to_band)
    return None


def evaluate_candles_for_chart(
    candles: list[Candle],
    buffer_pts: float = DEFAULT_BUFFER_PTS,
    target_pts: float = DEFAULT_TARGET_PTS,
    sl_pts: float = DEFAULT_SL_PTS,
    lots: int = DEFAULT_LOTS,
    lot_size: int = NIFTY_LOT_SIZE,
    fee_per_trade: float = DEFAULT_FEE_PER_TRADE,
    start_time: str = DEFAULT_START_TIME,
    cutoff_time: str = DEFAULT_CUTOFF_TIME,
    filter_today_only: bool = True,
    today_date_ist: str | None = None,
    min_entry_price: float | None = DEFAULT_MIN_PREMIUM,
    max_entry_price: float | None = DEFAULT_MAX_PREMIUM,
    cooldown_minutes: int = DEFAULT_SIGNAL_COOLDOWN_MINS,
) -> dict[str, Any]:
    """Replay Flat-Top Hammer setups: immediate next candle MUST break (signal.high + buffer_pts) to enter."""
    if len(candles) < 2:
        return {"signals": [], "trades": [], "summary": _empty_summary()}

    if today_date_ist is None:
        today_date_ist = format_ist_date(candles[-1].time)

    # Candles 0..len-2 are closed; candles[-1] is the currently forming live bar.
    closed_count = len(candles) - 1
    in_trade = False
    active_trade: dict[str, Any] | None = None
    trades: list[dict[str, Any]] = []
    signals: list[dict[str, Any]] = []
    skip_until_idx = -1
    cooldown_sec = max(0, int(cooldown_minutes)) * 60
    last_signal_entry_epoch: int | None = None

    for idx in range(len(candles)):
        bar = candles[idx]
        bar_date = format_ist_date(bar.time)
        bar_hhmm = format_ist_hhmm(bar.time)

        # Step 1: Check active trade exit on subsequent bars
        if in_trade and active_trade is not None and idx > active_trade["entry_bar_idx"]:
            hit_target = bar.high >= active_trade["target_price"]
            hit_sl = bar.low <= active_trade["sl_price"]
            if hit_target or hit_sl:
                if hit_sl and (not hit_target or bar.open <= active_trade["entry_price"]):
                    status = "SL HIT"
                    exit_px = active_trade["sl_price"]
                else:
                    status = "TARGET"
                    exit_px = active_trade["target_price"]
                pnl = calculate_trade_pnl(
                    entry_price=active_trade["entry_price"],
                    exit_price=exit_px,
                    lots=lots,
                    lot_size=lot_size,
                    fee_per_trade=fee_per_trade,
                )
                active_trade["exit_bar_idx"] = idx
                active_trade["exit_time_epoch"] = bar.time
                active_trade["exit_time"] = bar_hhmm
                active_trade["exit_price"] = round(exit_px, 2)
                active_trade["status"] = status
                active_trade.update(pnl)
                in_trade = False
                active_trade = None

        # Step 2: Only closed candles can form a new Flat-Top Hammer setup for immediate next candle
        if idx >= closed_count or idx <= skip_until_idx:
            continue
        if in_trade:
            continue
        if filter_today_only and bar_date != today_date_ist:
            continue
        if not is_strict_flat_top_hammer(bar):
            continue

        next_bar = candles[idx + 1]
        next_date = format_ist_date(next_bar.time)
        next_hhmm = format_ist_hhmm(next_bar.time)
        if filter_today_only and next_date != today_date_ist:
            continue
        if not is_within_entry_window(next_hhmm, start_time=start_time, cutoff_time=cutoff_time):
            continue
        if cooldown_sec > 0 and last_signal_entry_epoch is not None:
            if (int(next_bar.time) - last_signal_entry_epoch) < cooldown_sec:
                continue

        trigger_px = round(float(bar.high) + float(buffer_pts), 2)
        if min_entry_price is not None and trigger_px < float(min_entry_price):
            continue
        if max_entry_price is not None and trigger_px > float(max_entry_price):
            continue
        # Immediate next candle MUST cross/break trigger_px (high + buffer_pts); otherwise NOT valid & NOT counted!
        if round(float(next_bar.high), 2) < trigger_px:
            continue

        entry_px = trigger_px
        target_px = round(entry_px + float(target_pts), 2)
        sl_px = round(entry_px - float(sl_pts), 2)
        trade_no = len(trades) + 1
        last_signal_entry_epoch = int(next_bar.time)

        signals.append(
            {
                "bar_idx": idx,
                "time": bar.time,
                "hhmm": bar_hhmm,
                "low": bar.low,
                "high": bar.high,
                "close": bar.close,
                "entry_bar_idx": idx + 1,
                "entry_time": next_bar.time,
                "entry_price": entry_px,
            }
        )

        trade_obj: dict[str, Any] = {
            "id": trade_no,
            "signal_bar_idx": idx,
            "signal_time_epoch": bar.time,
            "signal_time": bar_hhmm,
            "entry_bar_idx": idx + 1,
            "entry_time_epoch": next_bar.time,
            "entry_time": next_hhmm,
            "exit_bar_idx": None,
            "exit_time_epoch": None,
            "exit_time": None,
            "entry_price": entry_px,
            "target_price": target_px,
            "sl_price": sl_px,
            "exit_price": None,
            "status": "OPEN",
        }

        # Check if the entry bar itself immediately completes Target or SL after breakout
        hit_tgt_on_entry = next_bar.high >= target_px
        hit_sl_on_entry = (next_bar.low <= sl_px) and (
            next_bar.open >= entry_px or next_bar.close <= sl_px
        )
        if hit_tgt_on_entry and (not hit_sl_on_entry or next_bar.close >= entry_px):
            pnl_done = calculate_trade_pnl(
                entry_price=entry_px,
                exit_price=target_px,
                lots=lots,
                lot_size=lot_size,
                fee_per_trade=fee_per_trade,
            )
            trade_obj.update(
                {
                    "exit_bar_idx": idx + 1,
                    "exit_time_epoch": next_bar.time,
                    "exit_time": next_hhmm,
                    "exit_price": target_px,
                    "status": "TARGET",
                    **pnl_done,
                }
            )
            trades.append(trade_obj)
            skip_until_idx = idx + 1  # Entry bar finished trade; don't double-enter on same bar
        elif hit_sl_on_entry:
            pnl_done = calculate_trade_pnl(
                entry_price=entry_px,
                exit_price=sl_px,
                lots=lots,
                lot_size=lot_size,
                fee_per_trade=fee_per_trade,
            )
            trade_obj.update(
                {
                    "exit_bar_idx": idx + 1,
                    "exit_time_epoch": next_bar.time,
                    "exit_time": next_hhmm,
                    "exit_price": sl_px,
                    "status": "SL HIT",
                    **pnl_done,
                }
            )
            trades.append(trade_obj)
            skip_until_idx = idx + 1
        else:
            pnl_live = calculate_trade_pnl(
                entry_price=entry_px,
                exit_price=candles[-1].close,
                lots=lots,
                lot_size=lot_size,
                fee_per_trade=fee_per_trade,
            )
            trade_obj.update(pnl_live)
            trades.append(trade_obj)
            in_trade = True
            active_trade = trade_obj

    if active_trade is not None and active_trade["status"] == "OPEN":
        pnl_live = calculate_trade_pnl(
            entry_price=active_trade["entry_price"],
            exit_price=candles[-1].close,
            lots=lots,
            lot_size=lot_size,
            fee_per_trade=fee_per_trade,
        )
        active_trade.update(pnl_live)

    return {
        "signals": signals,
        "trades": trades,
        "summary": summarize_trades(trades),
    }


def _empty_summary() -> dict[str, Any]:
    return {
        "total_trades": 0,
        "closed_trades": 0,
        "open_trades": 0,
        "target_hits": 0,
        "sl_hits": 0,
        "accuracy_pct": 0.0,
        "total_points": 0.0,
        "gross_pnl": 0.0,
        "total_fees": 0.0,
        "net_pnl": 0.0,
    }


def summarize_trades(trades: list[dict[str, Any]]) -> dict[str, Any]:
    if not trades:
        return _empty_summary()
    closed = [t for t in trades if t.get("status") in ("TARGET", "SL HIT", "SQUARED_OFF")]
    target_hits = sum(1 for t in closed if t.get("status") == "TARGET")
    sl_hits = sum(1 for t in closed if t.get("status") == "SL HIT")
    open_trades = sum(1 for t in trades if t.get("status") == "OPEN")
    closed_count = len(closed)
    accuracy = round((target_hits / closed_count) * 100.0, 1) if closed_count > 0 else 0.0
    total_points = round(sum(float(t.get("points") or 0.0) for t in closed), 2)
    gross_pnl = round(sum(float(t.get("gross_pnl") or 0.0) for t in closed), 2)
    total_fees = round(sum(float(t.get("fee") or 0.0) for t in closed), 2)
    net_pnl = round(sum(float(t.get("net_pnl") or 0.0) for t in closed), 2)
    return {
        "total_trades": len(trades),
        "closed_trades": closed_count,
        "open_trades": open_trades,
        "target_hits": target_hits,
        "sl_hits": sl_hits,
        "accuracy_pct": accuracy,
        "total_points": total_points,
        "gross_pnl": gross_pnl,
        "total_fees": total_fees,
        "net_pnl": net_pnl,
    }


def simulate_trade_with_candles(
    trade: dict[str, Any],
    *,
    target_pts: float,
    sl_pts: float,
    lots: int,
    lot_size: int,
    fee_per_trade: float,
    candles: list[Candle] | None = None,
    current_ltp: float | None = None,
    timeframe_minutes: int = 1,
) -> dict[str, Any]:
    """Recalculate a recorded trade's Target/SL outcome and P&L for updated Target, SL, Lots, and Fee."""
    entry_px = round(float(trade["entry_price"]), 2)
    new_target_px = round(entry_px + float(target_pts), 2)
    new_sl_px = round(entry_px - float(sl_pts), 2)
    entry_epoch = int(trade["entry_time_epoch"])
    tf_sec = max(60, int(timeframe_minutes) * 60)
    entry_bucket = entry_epoch - (entry_epoch % tf_sec)

    orig_status = str(trade.get("orig_status") or trade.get("status") or "OPEN")
    orig_target_px = float(trade.get("orig_target_price") if trade.get("orig_target_price") is not None else trade.get("target_price") or new_target_px)
    orig_sl_px = float(trade.get("orig_sl_price") if trade.get("orig_sl_price") is not None else trade.get("sl_price") or new_sl_px)
    orig_exit_epoch = trade.get("orig_exit_time_epoch")
    orig_exit_time = trade.get("orig_exit_time")
    orig_exit_px = trade.get("orig_exit_price")

    cur_status = str(trade.get("status") or "OPEN")
    new_status = cur_status
    new_exit_px: float | None = float(trade["exit_price"]) if trade.get("exit_price") is not None else None
    new_exit_epoch: int | None = int(trade["exit_time_epoch"]) if trade.get("exit_time_epoch") is not None else None
    new_exit_time: str | None = trade.get("exit_time")

    if cur_status == "SQUARED_OFF" or orig_status == "SQUARED_OFF":
        # Preserve manual square-off exit while updating qty / fee / P&L
        new_status = "SQUARED_OFF"
    elif (
        orig_status in ("TARGET", "SL HIT")
        and abs(new_target_px - orig_target_px) < 1e-6
        and abs(new_sl_px - orig_sl_px) < 1e-6
    ):
        # Exact match with original live-tick Target/SL: restore original tick-level exit cleanly
        new_status = orig_status
        new_exit_px = float(orig_exit_px) if orig_exit_px is not None else (new_target_px if orig_status == "TARGET" else new_sl_px)
        new_exit_epoch = int(orig_exit_epoch) if orig_exit_epoch is not None else new_exit_epoch
        new_exit_time = orig_exit_time or new_exit_time
    elif candles:
        bars = [c for c in candles if int(c.time) >= entry_bucket]
        resolved = False

        # Intra-minute live-tick hint: if original exit occurred inside the entry bar,
        # tighten SL (for SL HIT) or tighten Target (for TARGET) inherits the known first-touch order.
        if orig_exit_epoch is not None:
            orig_exit_bucket = int(orig_exit_epoch) - (int(orig_exit_epoch) % tf_sec)
            if orig_exit_bucket == entry_bucket:
                if orig_status == "SL HIT" and new_sl_px >= orig_sl_px and new_target_px >= orig_target_px:
                    new_status = "SL HIT"
                    new_exit_px = new_sl_px
                    new_exit_epoch = int(orig_exit_epoch)
                    new_exit_time = orig_exit_time or format_ist_hhmm(entry_bucket)
                    resolved = True
                elif orig_status == "TARGET" and new_target_px <= orig_target_px and new_sl_px <= orig_sl_px:
                    new_status = "TARGET"
                    new_exit_px = new_target_px
                    new_exit_epoch = int(orig_exit_epoch)
                    new_exit_time = orig_exit_time or format_ist_hhmm(entry_bucket)
                    resolved = True

        if not resolved:
            for idx, bar in enumerate(bars):
                hit_tgt = float(bar.high) >= new_target_px
                if idx == 0:
                    # If entry bar opened below entry_px, bar.low could precede the breakout unless close <= sl_px.
                    hit_sl = (float(bar.low) <= new_sl_px) and (
                        float(bar.open) >= entry_px or float(bar.close) <= new_sl_px
                    )
                    sl_first = hit_sl and (not hit_tgt or float(bar.close) < entry_px)
                else:
                    hit_sl = float(bar.low) <= new_sl_px
                    sl_first = hit_sl and (not hit_tgt or float(bar.open) <= entry_px)

                if sl_first:
                    new_status = "SL HIT"
                    new_exit_px = new_sl_px
                    new_exit_epoch = int(bar.time)
                    new_exit_time = format_ist_hhmm(int(bar.time))
                    resolved = True
                    break
                if hit_tgt:
                    new_status = "TARGET"
                    new_exit_px = new_target_px
                    new_exit_epoch = int(bar.time)
                    new_exit_time = format_ist_hhmm(int(bar.time))
                    resolved = True
                    break

        if not resolved:
            new_status = "OPEN"
            new_exit_px = None
            new_exit_epoch = None
            new_exit_time = None
    else:
        # Fallback when historical candles for an old strike are unavailable
        if new_status == "TARGET":
            new_exit_px = new_target_px
        elif new_status == "SL HIT":
            new_exit_px = new_sl_px

    if new_status == "OPEN":
        mtm_px = (
            float(current_ltp)
            if (current_ltp is not None and float(current_ltp) > 0)
            else (float(candles[-1].close) if candles else entry_px)
        )
        pnl = calculate_trade_pnl(
            entry_price=entry_px,
            exit_price=mtm_px,
            lots=lots,
            lot_size=lot_size,
            fee_per_trade=fee_per_trade,
        )
    else:
        exit_for_pnl = float(new_exit_px) if new_exit_px is not None else entry_px
        pnl = calculate_trade_pnl(
            entry_price=entry_px,
            exit_price=exit_for_pnl,
            lots=lots,
            lot_size=lot_size,
            fee_per_trade=fee_per_trade,
        )

    return {
        "id": int(trade["id"]),
        "target_price": new_target_px,
        "sl_price": new_sl_px,
        "exit_time_epoch": new_exit_epoch,
        "exit_time": new_exit_time,
        "exit_price": round(float(new_exit_px), 2) if new_exit_px is not None else None,
        "status": new_status,
        **pnl,
    }


def apply_daily_pnl_lock(
    trades: list[dict[str, Any]],
    *,
    enabled: bool = False,
    profit_target: float = DEFAULT_DAILY_PROFIT_TARGET,
    loss_limit: float = DEFAULT_DAILY_LOSS_LIMIT,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Filter a single day's trades when Daily Profit/Loss Lock is ON.

    Walks trades chronologically (oldest -> newest), accumulating closed Net P&L.
    The moment cumulative Net P&L >= +profit_target OR <= -loss_limit, the day locks
    and all subsequent trades are hidden from the returned list (without deleting DB rows).
    Returns (filtered_trades_desc, lock_info).
    """
    tgt = max(0.0, round(float(profit_target), 2))
    loss = max(0.0, round(float(loss_limit), 2))
    ordered_asc = sorted(
        trades,
        key=lambda t: (int(t.get("entry_time_epoch") or 0), int(t.get("id") or 0)),
    )

    if not enabled:
        ordered_desc = list(reversed(ordered_asc))
        return ordered_desc, {
            "enabled": False,
            "locked": False,
            "reason": None,
            "status_text": "",
            "profit_target": tgt,
            "loss_limit": loss,
            "locked_at": None,
            "locked_net_pnl": None,
            "hidden_count": 0,
            "total_unfiltered": len(ordered_asc),
        }

    kept: list[dict[str, Any]] = []
    running_net = 0.0
    locked = False
    reason: str | None = None
    locked_at: str | None = None
    locked_net_pnl: float | None = None

    for t in ordered_asc:
        if locked:
            break
        kept.append(t)
        if str(t.get("status") or "").upper() != "OPEN":
            running_net = round(running_net + float(t.get("net_pnl") or 0.0), 2)
            if tgt > 0 and running_net >= tgt:
                locked = True
                reason = "TARGET_REACHED"
                locked_at = str(t.get("exit_time") or t.get("entry_time") or "")
                locked_net_pnl = running_net
            elif loss > 0 and running_net <= -loss:
                locked = True
                reason = "LOSS_REACHED"
                locked_at = str(t.get("exit_time") or t.get("entry_time") or "")
                locked_net_pnl = running_net

    status_text = (
        "TODAY TARGET REACHED"
        if reason == "TARGET_REACHED"
        else ("TODAY MAX LOSS REACHED" if reason == "LOSS_REACHED" else "DAILY LOCK ON")
    )
    return list(reversed(kept)), {
        "enabled": True,
        "locked": locked,
        "reason": reason,
        "status_text": status_text,
        "profit_target": tgt,
        "loss_limit": loss,
        "locked_at": locked_at,
        "locked_net_pnl": locked_net_pnl,
        "hidden_count": len(ordered_asc) - len(kept),
        "total_unfiltered": len(ordered_asc),
    }


def _avg(vals: list[float]) -> float:
    return round(sum(vals) / len(vals), 2) if vals else 0.0


def _median(vals: list[float]) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    n = len(s)
    mid = n // 2
    if n % 2 == 1:
        return round(s[mid], 2)
    return round(0.5 * (s[mid - 1] + s[mid]), 2)


def _percentile(vals: list[float], pct: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((pct / 100.0) * (len(s) - 1)))))
    return round(s[idx], 2)


def compute_trade_excursion(
    trade: dict[str, Any],
    *,
    candles: list[Candle] | None = None,
    timeframe_minutes: int = 1,
) -> dict[str, Any]:
    """Compute Max Favorable Excursion (upside pts) and Max Adverse Excursion (SL dip pts) for a trade."""
    entry_px = round(float(trade["entry_price"]), 2)
    target_px = round(float(trade.get("target_price") or entry_px), 2)
    sl_px = round(float(trade.get("sl_price") or entry_px), 2)
    exit_px = float(trade["exit_price"]) if trade.get("exit_price") is not None else entry_px
    status = str(trade.get("status") or "OPEN").upper()

    target_pts = max(0.0, round(target_px - entry_px, 2))
    sl_pts = max(0.0, round(entry_px - sl_px, 2))

    tick_hi = float(trade["max_high_price"]) if trade.get("max_high_price") is not None else None
    tick_lo = float(trade["min_low_price"]) if trade.get("min_low_price") is not None else None
    has_tick_excursion = (
        tick_hi is not None
        and tick_lo is not None
        and (tick_hi > entry_px + 1e-6 or tick_lo < entry_px - 1e-6)
    )

    max_hi = max(entry_px, exit_px)
    min_lo = min(entry_px, exit_px)
    source = "exit"

    if has_tick_excursion and tick_hi is not None and tick_lo is not None:
        max_hi = max(max_hi, tick_hi)
        min_lo = min(min_lo, tick_lo)
        source = "tick"
    elif candles:
        entry_epoch = int(trade.get("entry_time_epoch") or 0)
        exit_epoch = int(trade.get("exit_time_epoch") or entry_epoch)
        tf_sec = max(60, int(timeframe_minutes) * 60)
        entry_bucket = entry_epoch - (entry_epoch % tf_sec)
        exit_bucket = exit_epoch - (exit_epoch % tf_sec) if status != "OPEN" else int(candles[-1].time)

        span_bars = [c for c in candles if entry_bucket <= int(c.time) <= max(entry_bucket, exit_bucket)]
        if span_bars:
            source = "candle"
            for idx, bar in enumerate(span_bars):
                b_hi = float(bar.high)
                b_lo = float(bar.low)
                if idx == 0:
                    # Entry candle: high after breakout is valid upside; low before breakout (when open < entry) isn't post-entry dip
                    if b_hi > max_hi:
                        max_hi = b_hi
                    if float(bar.open) >= entry_px or float(bar.close) < entry_px:
                        if b_lo < min_lo:
                            min_lo = b_lo
                else:
                    if b_hi > max_hi:
                        max_hi = b_hi
                    if b_lo < min_lo:
                        min_lo = b_lo

            # Sanity-bound same-bar/candle ambiguity so SL-hit doesn't claim >= Target and Target doesn't claim >= SL
            if status == "SL HIT" and target_pts > 0 and (max_hi - entry_px) >= target_pts:
                max_hi = round(entry_px + max(0.0, target_pts - 0.05), 2)
            if status == "TARGET" and sl_pts > 0 and (entry_px - min_lo) >= sl_pts:
                min_lo = round(entry_px - max(0.0, sl_pts - 0.05), 2)

    mfe_pts = round(max(0.0, max_hi - entry_px), 2)
    mae_pts = round(max(0.0, entry_px - min_lo), 2)

    if status == "SL HIT" and sl_pts > 0 and mae_pts < sl_pts:
        mae_pts = sl_pts
        min_lo = round(entry_px - sl_pts, 2)
    if status == "TARGET" and target_pts > 0 and mfe_pts < target_pts:
        mfe_pts = target_pts
        max_hi = round(entry_px + target_pts, 2)

    return {
        "max_high_price": round(max_hi, 2),
        "min_low_price": round(min_lo, 2),
        "mfe_pts": mfe_pts,
        "mae_pts": mae_pts,
        "excursion_source": source,
    }


TARGET_LADDER_LEVELS: tuple[float, ...] = (1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 5.0)
PREMIUM_BANDS: tuple[tuple[str, float, float], ...] = (
    ("₹240–250", 240.0, 250.0),
    ("₹250–260", 250.0, 260.0),
    ("₹260–270", 260.0, 270.0),
    ("₹270–280", 270.0, 280.01),
)


def build_day_end_analytics(
    trades: list[dict[str, Any]],
    candles_by_trade_id: dict[int, list[Candle]] | None = None,
    *,
    target_pts: float = DEFAULT_TARGET_PTS,
    sl_pts: float = DEFAULT_SL_PTS,
    lots: int = DEFAULT_LOTS,
    lot_size: int = NIFTY_LOT_SIZE,
    fee_per_trade: float = DEFAULT_FEE_PER_TRADE,
    timeframe_minutes: int = 1,
) -> dict[str, Any]:
    """Build Day-End MFE/MAE excursion report, Target-Points Accuracy Ladder, and Premium Range suggestions."""
    candles_map = candles_by_trade_id or {}
    ordered_asc = sorted(
        trades,
        key=lambda t: (int(t.get("entry_time_epoch") or 0), int(t.get("id") or 0)),
    )

    enriched_rows: list[dict[str, Any]] = []
    for t in ordered_asc:
        tid = int(t.get("id") or 0)
        c_list = candles_map.get(tid)
        t_tf = int(t.get("timeframe") or timeframe_minutes) if str(t.get("timeframe") or "").isdigit() else timeframe_minutes
        exc = compute_trade_excursion(t, candles=c_list, timeframe_minutes=t_tf)
        enriched_rows.append({**t, **exc})

    closed = [r for r in enriched_rows if str(r.get("status") or "").upper() in ("TARGET", "SL HIT", "SQUARED_OFF")]
    wins = [r for r in closed if str(r.get("status") or "").upper() == "TARGET"]
    losses = [r for r in closed if str(r.get("status") or "").upper() == "SL HIT"]

    all_mfe = [float(r["mfe_pts"]) for r in closed]
    all_mae = [float(r["mae_pts"]) for r in closed]
    sl_mfe = [float(r["mfe_pts"]) for r in losses]
    sl_mae = [float(r["mae_pts"]) for r in losses]
    win_mfe = [float(r["mfe_pts"]) for r in wins]
    win_mae = [float(r["mae_pts"]) for r in wins]

    excursion_summary = {
        "total_trades": len(enriched_rows),
        "closed_trades": len(closed),
        "target_count": len(wins),
        "sl_count": len(losses),
        "all_avg_mfe_pts": _avg(all_mfe),
        "all_median_mfe_pts": _median(all_mfe),
        "all_avg_mae_pts": _avg(all_mae),
        "sl_avg_mfe_pts": _avg(sl_mfe),
        "sl_median_mfe_pts": _median(sl_mfe),
        "sl_max_mfe_pts": round(max(sl_mfe), 2) if sl_mfe else 0.0,
        "sl_avg_mae_pts": _avg(sl_mae),
        "win_avg_mfe_pts": _avg(win_mfe),
        "win_avg_mae_pts": _avg(win_mae),
        "win_p80_mae_pts": _percentile(win_mae, 80.0),
    }

    # 1. Target-Points Accuracy Ladder (using current SL, Lots, Fee)
    ladder: list[dict[str, Any]] = []
    for cand_tgt in TARGET_LADDER_LEVELS:
        w_cnt = 0
        l_cnt = 0
        o_cnt = 0
        gross_sum = 0.0
        fee_sum = 0.0
        net_sum = 0.0
        reached_cnt = 0

        for r in closed:
            tid = int(r.get("id") or 0)
            c_list = candles_map.get(tid)
            t_tf = int(r.get("timeframe") or timeframe_minutes) if str(r.get("timeframe") or "").isdigit() else timeframe_minutes
            if c_list:
                sim = simulate_trade_with_candles(
                    r,
                    target_pts=cand_tgt,
                    sl_pts=sl_pts,
                    lots=lots,
                    lot_size=lot_size,
                    fee_per_trade=fee_per_trade,
                    candles=c_list,
                    timeframe_minutes=t_tf,
                )
                st = sim["status"]
                if st == "TARGET":
                    w_cnt += 1
                    reached_cnt += 1
                    gross_sum += float(sim["gross_pnl"])
                    fee_sum += float(sim["fee"])
                    net_sum += float(sim["net_pnl"])
                elif st == "SL HIT":
                    l_cnt += 1
                    if float(r["mfe_pts"]) >= cand_tgt:
                        reached_cnt += 1
                    gross_sum += float(sim["gross_pnl"])
                    fee_sum += float(sim["fee"])
                    net_sum += float(sim["net_pnl"])
                elif st == "SQUARED_OFF":
                    gross_sum += float(sim["gross_pnl"])
                    fee_sum += float(sim["fee"])
                    net_sum += float(sim["net_pnl"])
                    if float(r["mfe_pts"]) >= cand_tgt:
                        reached_cnt += 1
                else:
                    o_cnt += 1
                    if float(r["mfe_pts"]) >= cand_tgt:
                        reached_cnt += 1
            else:
                # Fallback without candles: use recorded MFE/MAE
                if float(r["mfe_pts"]) >= cand_tgt:
                    w_cnt += 1
                    reached_cnt += 1
                    pnl = calculate_trade_pnl(
                        entry_price=float(r["entry_price"]),
                        exit_price=float(r["entry_price"]) + cand_tgt,
                        lots=lots,
                        lot_size=lot_size,
                        fee_per_trade=fee_per_trade,
                    )
                else:
                    l_cnt += 1
                    pnl = calculate_trade_pnl(
                        entry_price=float(r["entry_price"]),
                        exit_price=float(r["entry_price"]) - sl_pts,
                        lots=lots,
                        lot_size=lot_size,
                        fee_per_trade=fee_per_trade,
                    )
                gross_sum += float(pnl["gross_pnl"])
                fee_sum += float(pnl["fee"])
                net_sum += float(pnl["net_pnl"])

        decided = w_cnt + l_cnt
        acc = round((w_cnt / decided) * 100.0, 1) if decided > 0 else 0.0
        reached_pct = round((reached_cnt / len(closed)) * 100.0, 1) if closed else 0.0
        net_r = round(net_sum, 2)
        ladder.append(
            {
                "target_pts": cand_tgt,
                "sl_pts": sl_pts,
                "wins": w_cnt,
                "losses": l_cnt,
                "open_count": o_cnt,
                "accuracy_pct": acc,
                "reached_count": reached_cnt,
                "reached_pct": reached_pct,
                "gross_pnl": round(gross_sum, 2),
                "total_fees": round(fee_sum, 2),
                "net_pnl": net_r,
                "avg_net_per_trade": round(net_r / decided, 2) if decided > 0 else 0.0,
                "is_current": abs(cand_tgt - float(target_pts)) < 1e-6,
                "is_best_accuracy": False,
                "is_best_profit": False,
            }
        )

    best_profit_row: dict[str, Any] | None = None
    best_acc_row: dict[str, Any] | None = None
    if closed and ladder:
        best_profit_row = max(ladder, key=lambda x: (x["net_pnl"], x["accuracy_pct"]))
        best_profit_row["is_best_profit"] = True
        profitable = [x for x in ladder if x["net_pnl"] > 0]
        acc_pool = profitable if profitable else ladder
        best_acc_row = max(acc_pool, key=lambda x: (x["accuracy_pct"], x["net_pnl"]))
        best_acc_row["is_best_accuracy"] = True

    # 2. Strike Premium Price Range Analysis (₹240-250, ₹250-260, ₹260-270, ₹270-280)
    range_buckets: list[dict[str, Any]] = []
    for label, lo_px, hi_px in PREMIUM_BANDS:
        items = [r for r in closed if lo_px <= float(r["entry_price"]) < hi_px]
        r_wins = sum(1 for r in items if str(r.get("status") or "").upper() == "TARGET")
        r_losses = sum(1 for r in items if str(r.get("status") or "").upper() == "SL HIT")
        r_decided = r_wins + r_losses
        r_net = round(sum(float(r.get("net_pnl") or 0.0) for r in items), 2)
        r_pts = round(sum(float(r.get("points") or 0.0) for r in items), 2)
        range_buckets.append(
            {
                "range_label": label,
                "min_px": lo_px,
                "max_px": round(hi_px, 0) if hi_px > 280 else hi_px,
                "total_trades": len(items),
                "wins": r_wins,
                "losses": r_losses,
                "accuracy_pct": round((r_wins / r_decided) * 100.0, 1) if r_decided > 0 else 0.0,
                "avg_mfe_pts": _avg([float(r["mfe_pts"]) for r in items]),
                "avg_mae_pts": _avg([float(r["mae_pts"]) for r in items]),
                "total_points": r_pts,
                "net_pnl": r_net,
                "avg_net_per_trade": round(r_net / len(items), 2) if items else 0.0,
                "is_best_range": False,
            }
        )

    populated_ranges = [b for b in range_buckets if b["total_trades"] > 0]
    best_range_row: dict[str, Any] | None = None
    if populated_ranges:
        # Prefer bands with >=2 trades if available, else best single band
        multi = [b for b in populated_ranges if b["total_trades"] >= 2]
        pool = multi if multi else populated_ranges
        best_range_row = max(pool, key=lambda x: (x["net_pnl"], x["accuracy_pct"], x["total_trades"]))
        best_range_row["is_best_range"] = True

    # 3. CE vs PE Breakdown
    side_breakdown: list[dict[str, Any]] = []
    for side in ("CE", "PE"):
        items = [r for r in closed if str(r.get("side") or "").upper() == side]
        s_wins = sum(1 for r in items if str(r.get("status") or "").upper() == "TARGET")
        s_losses = sum(1 for r in items if str(r.get("status") or "").upper() == "SL HIT")
        s_decided = s_wins + s_losses
        s_net = round(sum(float(r.get("net_pnl") or 0.0) for r in items), 2)
        side_breakdown.append(
            {
                "side": side,
                "total_trades": len(items),
                "wins": s_wins,
                "losses": s_losses,
                "accuracy_pct": round((s_wins / s_decided) * 100.0, 1) if s_decided > 0 else 0.0,
                "avg_mfe_pts": _avg([float(r["mfe_pts"]) for r in items]),
                "avg_mae_pts": _avg([float(r["mae_pts"]) for r in items]),
                "net_pnl": s_net,
            }
        )

    # 4. Smart Actionable Suggestions
    suggested_sl = round(max(1.5, min(5.0, round((excursion_summary["win_p80_mae_pts"] + 0.5) * 2.0) / 2.0)), 1) if win_mae else float(sl_pts)
    headline_notes: list[str] = []
    if losses:
        headline_notes.append(
            f"SL-hit trades ({len(losses)}) moved an average of +{excursion_summary['sl_avg_mfe_pts']:.2f} pts UP before reversing to SL (max +{excursion_summary['sl_max_mfe_pts']:.2f} pts)."
        )
    if closed:
        headline_notes.append(
            f"Across all {len(closed)} closed trades, average upside move is +{excursion_summary['all_avg_mfe_pts']:.2f} pts and winning trades dipped only -{excursion_summary['win_avg_mae_pts']:.2f} pts on average before hitting target."
        )
    if best_profit_row:
        headline_notes.append(
            f"Best Net Profit Target: +{best_profit_row['target_pts']} pts ({best_profit_row['accuracy_pct']}% accuracy, Net ₹{best_profit_row['net_pnl']:,.0f})."
        )
    if best_acc_row and (not best_profit_row or best_acc_row["target_pts"] != best_profit_row["target_pts"]):
        headline_notes.append(
            f"Highest Accuracy Target: +{best_acc_row['target_pts']} pts ({best_acc_row['accuracy_pct']}% accuracy, Net ₹{best_acc_row['net_pnl']:,.0f})."
        )
    if best_range_row:
        headline_notes.append(
            f"Most Profitable Premium Band: {best_range_row['range_label']} ({best_range_row['total_trades']} trades, {best_range_row['accuracy_pct']}% accuracy, Net ₹{best_range_row['net_pnl']:,.0f})."
        )

    return {
        "excursion_summary": excursion_summary,
        "target_ladder": ladder,
        "premium_ranges": range_buckets,
        "side_breakdown": side_breakdown,
        "suggestions": {
            "best_profit_target": best_profit_row,
            "best_accuracy_target": best_acc_row,
            "suggested_sl_pts": suggested_sl,
            "best_premium_range": best_range_row,
            "headline_notes": headline_notes,
        },
        "trades": list(reversed(enriched_rows)),
    }
