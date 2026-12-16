"""Unit tests for Strict Flat-Top Hammer strategy, 240-280 strike picker, P&L math, and PaperJournal."""

from datetime import datetime
from pathlib import Path
import asyncio

import app.server as srv
from app.paper_journal import PaperJournal
from app.server import (
    SettingsRequest,
    clear_demo_trades,
    demo_trigger_signal,
    get_daily_journal,
    get_journal_analytics,
    get_monthly_journal,
    get_state,
    get_weekly_journal,
    service,
    update_settings,
)
from app.strategy_engine import (
    IST,
    Candle,
    StrikeRow,
    build_day_end_analytics,
    calculate_trade_pnl,
    compute_trade_excursion,
    evaluate_candles_for_chart,
    is_strict_flat_top_hammer,
    is_within_entry_window,
    pick_range_strike,
    simulate_trade_with_candles,
)


def _ts(hh: int, mm: int, day: int = 11) -> int:
    return int(datetime(2026, 12, day, hh, mm, 0, tzinfo=IST).timestamp())


def test_flat_top_hammer_detection() -> None:
    valid = Candle(time=_ts(10, 0), open=250.0, high=253.0, low=247.5, close=253.0)
    assert is_strict_flat_top_hammer(valid) is True

    upper_wick = Candle(time=_ts(10, 1), open=250.0, high=253.5, low=247.5, close=253.0)
    assert is_strict_flat_top_hammer(upper_wick) is False

    no_lower_wick = Candle(time=_ts(10, 2), open=250.0, high=253.0, low=250.0, close=253.0)
    assert is_strict_flat_top_hammer(no_lower_wick) is False

    red_candle = Candle(time=_ts(10, 3), open=253.0, high=253.0, low=248.0, close=250.0)
    assert is_strict_flat_top_hammer(red_candle) is False


def test_next_candle_high_plus_1_buffer_and_time_window() -> None:
    candles = [
        # 09:18 signal -> next bar 09:19 is BEFORE 09:20, must be skipped!
        Candle(time=_ts(9, 18), open=250.0, high=252.0, low=248.0, close=252.0),
        Candle(time=_ts(9, 19), open=252.5, high=256.0, low=252.0, close=255.0),
        # 09:22 signal (high=252.0 -> buffer trigger=253.0): next bar 09:23 high=252.8 (<253.0) -> INVALID!
        # Even though 09:24 goes to 258.0, it must NOT trigger!
        Candle(time=_ts(9, 22), open=250.0, high=252.0, low=248.5, close=252.0),
        Candle(time=_ts(9, 23), open=252.1, high=252.8, low=251.5, close=252.4),
        Candle(time=_ts(9, 24), open=252.5, high=258.0, low=252.4, close=257.5),
        # 09:25 signal (high=253.5 -> buffer trigger=254.5): next bar 09:26 high=257.6 -> ENTERS at 254.5 & hits TGT 257.5!
        Candle(time=_ts(9, 25), open=251.0, high=253.5, low=249.0, close=253.5),
        Candle(time=_ts(9, 26), open=253.8, high=257.6, low=253.6, close=257.5),
        # 14:30 signal -> next bar 14:31 is AFTER 14:30 cutoff, must be skipped!
        Candle(time=_ts(14, 30), open=260.0, high=262.0, low=258.5, close=262.0),
        Candle(time=_ts(14, 31), open=262.2, high=266.0, low=262.0, close=265.0),
        # Forming live candle
        Candle(time=_ts(14, 32), open=265.0, high=265.5, low=264.8, close=265.1),
    ]
    res = evaluate_candles_for_chart(candles, buffer_pts=1.0, cutoff_time="14:30")
    assert len(res["trades"]) == 1
    t = res["trades"][0]
    assert t["signal_time"] == "09:25"
    assert t["entry_time"] == "09:26"
    assert t["entry_price"] == 254.5
    assert t["target_price"] == 257.5
    assert t["sl_price"] == 251.5
    assert t["status"] == "TARGET"
    assert t["points"] == 3.0
    assert t["gross_pnl"] == 390.0
    assert t["fee"] == 50.0
    assert t["net_pnl"] == 340.0


def test_live_tick_buffer_breakout_and_expiry(tmp_path: Path) -> None:
    orig_journal = service.journal
    test_journal = PaperJournal(tmp_path / "tick_test.db")
    service.journal = test_journal
    srv.journal = test_journal
    try:
        service.update_settings(data_source="demo", buffer_pts=1.0, target_pts=3.0, sl_pts=3.0, cutoff_time="15:15")
        ch = service.option_charts["CE"]
        sym = ch.symbol
        # Seed a clean Flat-Top Hammer at 10:00 (high=255.0 -> trigger=256.0)
        t0 = _ts(10, 0)
        t1 = _ts(10, 1)
        t2 = _ts(10, 2)
        ch.candles = [Candle(time=t0, open=252.0, high=255.0, low=250.0, close=255.0)]
        ch.pending_setup = None

        # 10:01 opens at 255.1 (< 256.0): arms pending_setup, does NOT enter yet
        service._on_option_tick(sym, 255.1, 0.0, epoch_override=t1 + 2)
        assert ch.pending_setup is not None
        assert ch.pending_setup["trigger_price"] == 256.0
        assert test_journal.get_open_trade_for_side("CE", "DEMO") is None

        # 10:02 opens without 10:01 ever breaking 256.0 -> pending_setup MUST expire & vanish!
        service._on_option_tick(sym, 255.4, 0.0, epoch_override=t2 + 2)
        assert ch.pending_setup is None
        assert test_journal.get_open_trade_for_side("CE", "DEMO") is None

        # Now seed another Flat-Top Hammer at 10:03 (high=255.0 -> trigger=256.0)
        t3 = _ts(10, 3)
        t4 = _ts(10, 4)
        ch.candles = [Candle(time=t3, open=252.0, high=255.0, low=250.0, close=255.0)]
        service._on_option_tick(sym, 255.2, 0.0, epoch_override=t4 + 2)
        assert ch.pending_setup is not None

        # Immediate next candle ticks up to 256.1 -> triggers entry at 256.0!
        service._on_option_tick(sym, 256.1, 0.0, epoch_override=t4 + 15)
        assert ch.pending_setup is None
        open_t = test_journal.get_open_trade_for_side("CE", "DEMO")
        assert open_t is not None
        assert open_t["entry_price"] == 256.0
        assert open_t["target_price"] == 259.0
        assert open_t["sl_price"] == 253.0
    finally:
        service.journal = orig_journal
        srv.journal = orig_journal


def test_official_candle_reconciliation_recovers_missed_ws_signal(tmp_path: Path) -> None:
    orig_journal = service.journal
    test_journal = PaperJournal(tmp_path / "reconcile_test.db")
    service.journal = test_journal
    srv.journal = test_journal
    try:
        service.update_settings(data_source="demo", buffer_pts=1.0, target_pts=3.0, sl_pts=3.0, cutoff_time="15:15")
        ch = service.option_charts["PE"]
        ch.mode = "auto"
        now = int(datetime.now(IST).timestamp())
        # Anchor a recent signal within today's valid window (or test reconciliation with max_age_override)
        sig_t = _ts(9, 57)
        ent_t = _ts(9, 58)
        official = [
            Candle(time=sig_t, open=260.0, high=263.6, low=255.0, close=263.6),
            Candle(time=ent_t, open=264.15, high=271.3, low=262.8, close=269.35),
            Candle(time=ent_t + 60, open=269.35, high=270.0, low=268.0, close=269.0),
        ]
        # Simulate WS having missed the exact flat top on sig_t
        ch.candles = [
            Candle(time=sig_t, open=260.0, high=263.6, low=255.0, close=263.55),
            Candle(time=ent_t + 60, open=269.0, high=269.5, low=268.5, close=269.2),
        ]
        service._merge_official_candles_locked(ch, official)
        service._recompute_chart_analysis_locked("PE")
        service._reconcile_recent_chart_trades_locked("PE", max_age_override=86400 * 30)
        # Re-running reconciliation must NOT duplicate
        service._reconcile_recent_chart_trades_locked("PE", max_age_override=86400 * 30)

        daily = test_journal.get_daily_report("2026-12-11", source_mode="DEMO")
        assert len(daily["trades"]) == 1
        t = daily["trades"][0]
        assert t["signal_time"] == "09:57"
        assert t["entry_price"] == 264.6
        assert t["exit_price"] == 267.6
        assert t["status"] == "TARGET"
        assert t["net_pnl"] == 340.0
    finally:
        service.journal = orig_journal
        srv.journal = orig_journal


def test_strict_240_280_auto_only_blocks_manual_and_out_of_range(tmp_path: Path) -> None:
    orig_journal = service.journal
    test_journal = PaperJournal(tmp_path / "strict_range.db")
    service.journal = test_journal
    srv.journal = test_journal
    try:
        service.update_settings(data_source="demo", buffer_pts=1.0, target_pts=3.0, sl_pts=3.0, cutoff_time="15:15")
        ch = service.option_charts["CE"]
        sym = ch.symbol
        t0, t1 = _ts(10, 5), _ts(10, 6)

        # 1) Manual mode must block chart signals, live auto-execution, and sync_replay_to_journal
        ch.mode = "manual"
        ch.candles = [
            Candle(time=t0, open=252.0, high=255.0, low=250.0, close=255.0),
            Candle(time=t1, open=255.2, high=259.5, low=255.0, close=259.0),
            Candle(time=t1 + 60, open=259.0, high=259.2, low=258.5, close=258.8),
        ]
        service._recompute_chart_analysis_locked("CE")
        assert ch.analysis["signals"] == []
        assert ch.analysis["trades"] == []
        service._arm_or_expire_pending_setup_locked("CE")
        assert ch.pending_setup is None
        service._on_option_tick(sym, 256.5, 0.0, epoch_override=t1 + 10)
        assert test_journal.get_open_trade_for_side("CE", "DEMO") is None
        service.sync_replay_to_journal()
        ce_trades = [t for t in test_journal.get_daily_report("2026-12-11", source_mode="DEMO")["trades"] if t["side"] == "CE"]
        assert ce_trades == []

        # 2) Auto mode with out-of-range trigger (>280 or <240) must NOT generate signals or execute
        ch.mode = "auto"
        ch.candles = [
            Candle(time=t0, open=320.0, high=333.85, low=318.0, close=333.85),
            Candle(time=t1, open=334.0, high=338.0, low=333.5, close=337.0),
            Candle(time=t1 + 60, open=337.0, high=337.5, low=336.5, close=337.0),
        ]
        service._recompute_chart_analysis_locked("CE")
        assert ch.analysis["signals"] == []
        assert ch.analysis["trades"] == []
        service._arm_or_expire_pending_setup_locked("CE")
        assert ch.pending_setup is None
        service.sync_replay_to_journal()
        ce_trades = [t for t in test_journal.get_daily_report("2026-12-11", source_mode="DEMO")["trades"] if t["side"] == "CE"]
        assert ce_trades == []
    finally:
        service.journal = orig_journal
        srv.journal = orig_journal


def test_cleanup_out_of_range_trades(tmp_path: Path) -> None:
    db = PaperJournal(tmp_path / "cleanup.db")
    db.open_trade(
        side="CE", strike=25500, symbol="CE25500", timeframe="1",
        signal_time_epoch=_ts(9, 25), entry_time_epoch=_ts(9, 26),
        entry_price=262.95, target_price=265.95, sl_price=259.95, source_mode="LIVE",
    )
    db.open_trade(
        side="CE", strike=25500, symbol="CE25500", timeframe="1",
        signal_time_epoch=_ts(9, 55), entry_time_epoch=_ts(9, 56),
        entry_price=334.85, target_price=337.85, sl_price=331.85, source_mode="LIVE",
    )
    db.open_trade(
        side="PE", strike=25900, symbol="PE25900", timeframe="1",
        signal_time_epoch=_ts(9, 57), entry_time_epoch=_ts(9, 58),
        entry_price=232.50, target_price=235.50, sl_price=229.50, source_mode="LIVE",
    )
    removed = db.cleanup_out_of_range_trades(240.0, 280.0)
    assert removed == 2
    remaining = db.get_daily_report("2026-12-11", source_mode="LIVE")["trades"]
    assert len(remaining) == 1
    assert remaining[0]["entry_price"] == 262.95


def test_pnl_calculation_target_and_sl() -> None:
    win = calculate_trade_pnl(entry_price=250.0, exit_price=253.0, lots=2, lot_size=65, fee_per_trade=50.0)
    assert win["qty"] == 130
    assert win["points"] == 3.0
    assert win["gross_pnl"] == 390.0
    assert win["fee"] == 50.0
    assert win["net_pnl"] == 340.0

    loss = calculate_trade_pnl(entry_price=250.0, exit_price=247.0, lots=2, lot_size=65, fee_per_trade=50.0)
    assert loss["points"] == -3.0
    assert loss["gross_pnl"] == -390.0
    assert loss["net_pnl"] == -440.0


def test_strike_selection_240_to_280_range() -> None:
    rows = [
        StrikeRow(24500, ce_ltp=305.0, ce_symbol="CE24500", pe_ltp=150.0, pe_symbol="PE24500"),
        StrikeRow(24550, ce_ltp=276.0, ce_symbol="CE24550", pe_ltp=185.0, pe_symbol="PE24550"),
        StrikeRow(24600, ce_ltp=258.0, ce_symbol="CE24600", pe_symbol="PE24600"),
        StrikeRow(24650, ce_ltp=225.0, ce_symbol="CE24650", pe_ltp=248.0, pe_symbol="PE24650"),
        StrikeRow(24700, ce_ltp=192.0, ce_symbol="CE24700", pe_ltp=264.0, pe_symbol="PE24700"),
    ]
    ce = pick_range_strike(rows, "CE")
    pe = pick_range_strike(rows, "PE")
    assert ce is not None and ce.strike == 24600
    assert pe is not None and pe.strike == 24700

    # If current CE is locked in an open trade and dips below 240, keep it locked
    locked = pick_range_strike(rows, "CE", current_symbol="CE24600", current_ltp=232.0, keep_current_locked=True)
    assert locked is not None and locked.strike == 24600

    # If not locked and outside [240, 280], roll over to [240, 280]
    rolled = pick_range_strike(rows, "CE", current_symbol="CE24600", current_ltp=232.0, keep_current_locked=False)
    assert rolled is not None and rolled.strike == 24600  # row LTP 258 in rows


def test_entry_window_helper() -> None:
    assert is_within_entry_window("09:19", "09:20", "15:15") is False
    assert is_within_entry_window("09:20", "09:20", "15:15") is True
    assert is_within_entry_window("14:30", "09:20", "14:30") is True
    assert is_within_entry_window("14:31", "09:20", "14:30") is False


def test_paper_journal_daily_weekly_monthly(tmp_path: Path) -> None:
    db = PaperJournal(tmp_path / "test.db")
    t1 = db.open_trade(
        side="CE",
        strike=24600,
        symbol="CE24600",
        timeframe="1",
        signal_time_epoch=_ts(9, 30, day=11),
        entry_time_epoch=_ts(9, 31, day=11),
        entry_price=255.0,
        target_price=258.0,
        sl_price=252.0,
        source_mode="LIVE",
    )
    assert t1 is not None
    closed1 = db.close_trade(t1["id"], exit_price=258.0, status="TARGET", exit_time_epoch=_ts(9, 33, day=11))
    assert closed1 is not None and closed1["net_pnl"] == 340.0

    # Duplicate signal timestamp should be ignored cleanly
    dup = db.open_trade(
        side="CE",
        strike=24600,
        symbol="CE24600",
        timeframe="1",
        signal_time_epoch=_ts(9, 30, day=11),
        entry_time_epoch=_ts(9, 31, day=11),
        entry_price=255.0,
        target_price=258.0,
        sl_price=252.0,
        source_mode="LIVE",
    )
    assert dup is None

    t2 = db.open_trade(
        side="PE",
        strike=24700,
        symbol="PE24700",
        timeframe="1",
        signal_time_epoch=_ts(10, 10, day=11),
        entry_time_epoch=_ts(10, 11, day=11),
        entry_price=262.0,
        target_price=265.0,
        sl_price=259.0,
        source_mode="LIVE",
    )
    assert t2 is not None
    db.close_trade(t2["id"], exit_price=259.0, status="SL HIT", exit_time_epoch=_ts(10, 14, day=11))

    daily = db.get_daily_report("2026-12-11", source_mode="LIVE")
    assert daily["summary"]["total_trades"] == 2
    assert daily["summary"]["accuracy_pct"] == 50.0
    assert daily["summary"]["gross_pnl"] == 0.0
    assert daily["summary"]["total_fees"] == 100.0
    assert daily["summary"]["net_pnl"] == -100.0

    weekly = db.get_weekly_report(source_mode="LIVE")
    assert len(weekly) == 1
    assert weekly[0]["net_pnl"] == -100.0

    monthly = db.get_monthly_report(source_mode="LIVE")
    assert len(monthly) == 1
    assert monthly[0]["month_key"] == "2026-12"
    assert monthly[0]["accuracy_pct"] == 50.0


def test_api_smoke_demo_mode(tmp_path: Path) -> None:
    # Isolate journal DB for test cleanliness
    orig_journal = service.journal
    test_journal = PaperJournal(tmp_path / "api_test.db")
    service.journal = test_journal
    srv.journal = test_journal
    try:
        data = asyncio.run(update_settings(SettingsRequest(data_source="demo", cutoff_time="15:15")))
        assert data["data_source"] == "demo"
        assert 240.0 <= data["option_charts"]["CE"]["ltp"] <= 280.0
        assert 240.0 <= data["option_charts"]["PE"]["ltp"] <= 280.0
        assert data["settings"]["lot_size"] == 65
        assert data["settings"]["lots"] == 2
        assert data["settings"]["fee_per_trade"] == 50.0

        sig = asyncio.run(demo_trigger_signal("CE"))
        assert sig["ok"] is True
        trade = sig["trade"]
        assert trade["status"] == "OPEN"

        # Simulate live tick hitting +3 target exactly
        service._on_option_tick(trade["symbol"], float(trade["target_price"]), 0.0, epoch_override=trade["entry_time_epoch"] + 20)
        snap = asyncio.run(get_state())
        daily = asyncio.run(get_daily_journal(trade_date=trade["trade_date"], source_mode="DEMO"))
        assert daily["summary"]["target_hits"] == 1
        assert daily["summary"]["net_pnl"] == 340.0
        assert len(asyncio.run(get_weekly_journal(source_mode="DEMO"))["weeks"]) == 1
        assert len(asyncio.run(get_monthly_journal(source_mode="DEMO"))["months"]) == 1
        assert snap["option_charts"]["CE"]["active_trade"] is None

        clr = asyncio.run(clear_demo_trades())
        assert clr["ok"] is True
    finally:
        service.journal = orig_journal
        srv.journal = orig_journal


def test_dynamic_sl_target_recalculation_for_day_trades(tmp_path: Path) -> None:
    # 1. Unit-level simulation: SL=3 loss that dipped -3.2 then rallied +4 becomes TARGET under SL=10,
    #    and cleanly reverts to original live-tick SL HIT when switched back to SL=3.
    candles = [
        Candle(time=_ts(9, 26), open=256.75, high=277.1, low=256.75, close=274.65),
        Candle(time=_ts(9, 27), open=274.65, high=275.0, low=272.0, close=273.0),
    ]
    trade_row = {
        "id": 1,
        "entry_price": 262.95,
        "entry_time_epoch": _ts(9, 26) + 1,
        "timeframe": "1",
        "target_price": 265.95,
        "sl_price": 259.95,
        "exit_time_epoch": _ts(9, 26) + 10,
        "exit_time": "09:26:10",
        "exit_price": 259.95,
        "status": "SL HIT",
        "orig_target_price": 265.95,
        "orig_sl_price": 259.95,
        "orig_exit_time_epoch": _ts(9, 26) + 10,
        "orig_exit_time": "09:26:10",
        "orig_exit_price": 259.95,
        "orig_status": "SL HIT",
    }
    sim_sl10 = simulate_trade_with_candles(
        trade_row, target_pts=3.0, sl_pts=10.0, lots=2, lot_size=65, fee_per_trade=50.0, candles=candles
    )
    assert sim_sl10["status"] == "TARGET"
    assert sim_sl10["exit_price"] == 265.95
    assert sim_sl10["points"] == 3.0
    assert sim_sl10["net_pnl"] == 340.0

    # Widening Target beyond high (e.g. TGT=20) leaves trade OPEN with MTM
    sim_open = simulate_trade_with_candles(
        trade_row, target_pts=20.0, sl_pts=10.0, lots=2, lot_size=65, fee_per_trade=50.0, candles=candles, current_ltp=273.0
    )
    assert sim_open["status"] == "OPEN"
    assert sim_open["exit_price"] is None
    assert sim_open["points"] == 10.05

    # Reverting to original TGT=3, SL=3 restores exact live-tick SL HIT
    sim_revert = simulate_trade_with_candles(
        trade_row, target_pts=3.0, sl_pts=3.0, lots=4, lot_size=65, fee_per_trade=40.0, candles=candles
    )
    assert sim_revert["status"] == "SL HIT"
    assert sim_revert["exit_price"] == 259.95
    assert sim_revert["qty"] == 260
    assert sim_revert["gross_pnl"] == -780.0
    assert sim_revert["net_pnl"] == -820.0

    # 2. End-to-end API settings update recalculates journal trades immediately
    orig_journal = service.journal
    test_journal = PaperJournal(tmp_path / "recalc_api.db")
    service.journal = test_journal
    srv.journal = test_journal
    try:
        asyncio.run(update_settings(SettingsRequest(data_source="demo", target_pts=3.0, sl_pts=3.0, lots=2, fee_per_trade=50.0, cutoff_time="15:15")))
        ch = service.option_charts["CE"]
        today_str = datetime.now(IST).strftime("%Y-%m-%d")
        today_dt = datetime.now(IST).replace(hour=10, minute=10, second=0, microsecond=0)
        ep0 = int(today_dt.timestamp())
        ch.candles = [
            Candle(time=ep0 - 60, open=252.0, high=255.0, low=250.0, close=255.0),
            Candle(time=ep0, open=255.5, high=261.0, low=251.5, close=260.0),
            Candle(time=ep0 + 60, open=260.0, high=262.0, low=259.0, close=261.5),
        ]
        service._candle_cache[(ch.symbol, today_str, "1")] = (today_dt.timestamp(), list(ch.candles))

        opened = test_journal.open_trade(
            side="CE",
            strike=ch.strike,
            symbol=ch.symbol,
            timeframe="1",
            signal_time_epoch=ep0 - 60,
            entry_time_epoch=ep0 + 1,
            entry_price=256.0,
            target_price=259.0,
            sl_price=253.0,
            lots=2,
            lot_size=65,
            fee_per_trade=50.0,
            source_mode="DEMO",
        )
        assert opened is not None
        test_journal.close_trade(int(opened["id"]), exit_price=253.0, status="SL HIT", exit_time_epoch=ep0 + 12)

        # Change SL to 10 pts, Target to 5 pts, Lots to 4, Fee to 40 -> should flip from SL HIT to TARGET (+5 pts * 260 - 40 = 1260)!
        snap = asyncio.run(update_settings(SettingsRequest(target_pts=5.0, sl_pts=10.0, lots=4, fee_per_trade=40.0)))
        daily = snap["journal"]["daily"]
        assert daily["summary"]["target_hits"] == 1
        assert daily["summary"]["sl_hits"] == 0
        assert daily["summary"]["total_points"] == 5.0
        assert daily["summary"]["gross_pnl"] == 1300.0
        assert daily["summary"]["total_fees"] == 40.0
        assert daily["summary"]["net_pnl"] == 1260.0
        assert daily["trades"][0]["status"] == "TARGET"
        assert daily["trades"][0]["target_price"] == 261.0
        assert daily["trades"][0]["sl_price"] == 246.0

        # Revert back to SL=3, TGT=3, Lots=2, Fee=50 -> restores SL HIT (-440.0)
        snap_rev = asyncio.run(update_settings(SettingsRequest(target_pts=3.0, sl_pts=3.0, lots=2, fee_per_trade=50.0)))
        assert snap_rev["journal"]["daily"]["summary"]["sl_hits"] == 1
        assert snap_rev["journal"]["daily"]["summary"]["net_pnl"] == -440.0
    finally:
        service.journal = orig_journal
        srv.journal = orig_journal


def test_daily_lock_profit_target_and_loss_limit_toggle(tmp_path: Path) -> None:
    db = PaperJournal(tmp_path / "daily_lock.db")

    # Day 1 (2026-12-10): 6 wins (+340 each) followed by 2 losses (-505 each).
    # After 5 wins -> +1700 (>= 1600) -> TODAY TARGET REACHED, remaining 3 trades hidden when lock ON.
    day1_base = _ts(9, 25, day=10)
    for i in range(8):
        is_win = i < 6
        entry_ep = day1_base + i * 180
        t = db.open_trade(
            side="CE",
            strike=25600,
            symbol="NIFTY25600CE",
            timeframe="1",
            signal_time_epoch=entry_ep - 60,
            entry_time_epoch=entry_ep,
            entry_price=260.0,
            target_price=263.0,
            sl_price=256.5,
            lots=2,
            lot_size=65,
            fee_per_trade=50.0,
            source_mode="LIVE",
        )
        assert t is not None
        db.close_trade(
            int(t["id"]),
            exit_price=263.0 if is_win else 256.5,
            status="TARGET" if is_win else "SL HIT",
            exit_time_epoch=entry_ep + 30,
        )

    # Day 2 (2026-12-11): 3 losses (-505 each -> -1515 <= -1500) followed by 2 wins (+340 each).
    # When lock ON -> TODAY MAX LOSS REACHED after 3rd trade, remaining 2 trades hidden.
    day2_base = _ts(9, 30, day=11)
    for i in range(5):
        is_win = i >= 3
        entry_ep = day2_base + i * 180
        t = db.open_trade(
            side="PE",
            strike=26100,
            symbol="NIFTY26100PE",
            timeframe="1",
            signal_time_epoch=entry_ep - 60,
            entry_time_epoch=entry_ep,
            entry_price=255.0,
            target_price=258.0,
            sl_price=251.5,
            lots=2,
            lot_size=65,
            fee_per_trade=50.0,
            source_mode="LIVE",
        )
        assert t is not None
        db.close_trade(
            int(t["id"]),
            exit_price=258.0 if is_win else 251.5,
            status="TARGET" if is_win else "SL HIT",
            exit_time_epoch=entry_ep + 30,
        )

    # Lock OFF -> all trades visible
    d1_off = db.get_daily_report("2026-12-10", "LIVE", daily_lock_enabled=False)
    assert len(d1_off["trades"]) == 8
    assert d1_off["daily_lock"]["locked"] is False

    # Lock ON -> Day 1 stops at trade #5 (+1700), hides remaining 3 trades
    d1_on = db.get_daily_report(
        "2026-12-10",
        "LIVE",
        daily_lock_enabled=True,
        daily_profit_target=1600.0,
        daily_loss_limit=1500.0,
    )
    assert len(d1_on["trades"]) == 5
    assert d1_on["summary"]["net_pnl"] == 1700.0
    assert d1_on["daily_lock"]["locked"] is True
    assert d1_on["daily_lock"]["reason"] == "TARGET_REACHED"
    assert d1_on["daily_lock"]["status_text"] == "TODAY TARGET REACHED"
    assert d1_on["daily_lock"]["hidden_count"] == 3

    # Lock ON -> Day 2 stops at trade #3 (-1515), hides remaining 2 trades
    d2_on = db.get_daily_report(
        "2026-12-11",
        "LIVE",
        daily_lock_enabled=True,
        daily_profit_target=1600.0,
        daily_loss_limit=1500.0,
    )
    assert len(d2_on["trades"]) == 3
    assert d2_on["summary"]["net_pnl"] == -1515.0
    assert d2_on["daily_lock"]["locked"] is True
    assert d2_on["daily_lock"]["reason"] == "LOSS_REACHED"
    assert d2_on["daily_lock"]["status_text"] == "TODAY MAX LOSS REACHED"
    assert d2_on["daily_lock"]["hidden_count"] == 2

    # Weekly report respects lock ON vs OFF
    wk_off = db.get_weekly_report("LIVE", daily_lock_enabled=False)
    wk_on = db.get_weekly_report(
        "LIVE",
        daily_lock_enabled=True,
        daily_profit_target=1600.0,
        daily_loss_limit=1500.0,
    )
    assert wk_off[0]["total_trades"] == 13
    assert wk_on[0]["total_trades"] == 8  # 5 from Day 1 + 3 from Day 2
    assert wk_on[0]["net_pnl"] == 185.0  # +1700 - 1515

    # Toggling lock back OFF still returns all 8 trades on Day 1 (DB untouched)
    d1_back_off = db.get_daily_report("2026-12-10", "LIVE", daily_lock_enabled=False)
    assert len(d1_back_off["trades"]) == 8


def test_signal_cooldown_3_minutes_chart_and_live_cross_side(tmp_path: Path) -> None:
    # 1. Chart replay: 3-minute cooldown blocks signals < 3 mins after previous entry, allows >= 3 mins
    candles = [
        # Signal 1 at 10:00 -> Entry at 10:01 (hits target immediately on 10:01)
        Candle(time=_ts(10, 0), open=250.0, high=252.0, low=248.0, close=252.0),
        Candle(time=_ts(10, 1), open=252.5, high=257.0, low=252.0, close=256.5),
        # Signal 2 at 10:02 -> Entry would be 10:03 (only 2 mins after 10:01) -> MUST BE BLOCKED!
        Candle(time=_ts(10, 2), open=255.0, high=257.0, low=253.0, close=257.0),
        Candle(time=_ts(10, 3), open=257.5, high=262.0, low=257.0, close=261.5),
        # Signal 3 at 10:03 -> Entry at 10:04 (3 mins after 10:01) -> ALLOWED!
        Candle(time=_ts(10, 3), open=256.0, high=258.0, low=254.0, close=258.0),
        Candle(time=_ts(10, 4), open=258.5, high=263.0, low=258.0, close=262.5),
        # Live forming candle
        Candle(time=_ts(10, 5), open=262.5, high=263.0, low=262.0, close=262.5),
    ]
    res = evaluate_candles_for_chart(candles, buffer_pts=1.0, target_pts=3.0, sl_pts=3.0, cooldown_minutes=3)
    assert len(res["trades"]) == 2
    assert res["trades"][0]["entry_time"] == "10:01"
    assert res["trades"][1]["entry_time"] == "10:04"

    # With cooldown=0, all 3 would trigger
    res_no_cd = evaluate_candles_for_chart(candles, buffer_pts=1.0, target_pts=3.0, sl_pts=3.0, cooldown_minutes=0)
    assert len(res_no_cd["trades"]) == 3

    # 2. Live tick cross-side cooldown: CE enters at 10:01:10 -> PE is blocked at 10:02:15 -> PE allowed at 10:04:15
    orig_journal = service.journal
    test_journal = PaperJournal(tmp_path / "cooldown_live.db")
    service.journal = test_journal
    srv.journal = test_journal
    try:
        service.update_settings(
            data_source="demo",
            buffer_pts=1.0,
            target_pts=3.0,
            sl_pts=3.0,
            cutoff_time="15:15",
            signal_cooldown_mins=3,
        )
        ce = service.option_charts["CE"]
        pe = service.option_charts["PE"]
        t0, t1, t2, t3, t4 = _ts(10, 0), _ts(10, 1), _ts(10, 2), _ts(10, 3), _ts(10, 4)

        ce.candles = [Candle(time=t0, open=252.0, high=255.0, low=250.0, close=255.0)]
        ce.pending_setup = None
        service._on_option_tick(ce.symbol, 255.2, 0.0, epoch_override=t1 + 2)
        assert ce.pending_setup is not None
        service._on_option_tick(ce.symbol, 256.2, 0.0, epoch_override=t1 + 10)
        assert test_journal.get_open_trade_for_side("CE", "DEMO") is not None

        # PE forms a flat-top hammer at 10:01, next bar 10:02 -> MUST NOT arm or enter (only ~60s elapsed < 180s)
        pe.candles = [Candle(time=t1, open=254.0, high=257.0, low=252.0, close=257.0)]
        pe.pending_setup = None
        service._on_option_tick(pe.symbol, 257.2, 0.0, epoch_override=t2 + 5)
        assert pe.pending_setup is None
        service._on_option_tick(pe.symbol, 258.5, 0.0, epoch_override=t2 + 15)
        assert test_journal.get_open_trade_for_side("PE", "DEMO") is None

        # At 10:04:15 (185s after CE entry at 10:01:10), PE hammer at 10:03 MUST arm and trigger!
        pe.candles = [Candle(time=t3, open=254.0, high=257.0, low=252.0, close=257.0)]
        pe.pending_setup = None
        service._on_option_tick(pe.symbol, 257.2, 0.0, epoch_override=t4 + 15)
        assert pe.pending_setup is not None
        service._on_option_tick(pe.symbol, 258.5, 0.0, epoch_override=t4 + 20)
        assert test_journal.get_open_trade_for_side("PE", "DEMO") is not None
    finally:
        service.journal = orig_journal
        srv.journal = orig_journal


def test_editable_profit_lock_amount_via_settings_api(tmp_path: Path) -> None:
    orig_journal = service.journal
    test_journal = PaperJournal(tmp_path / "profit_lock_edit.db")
    service.journal = test_journal
    srv.journal = test_journal
    try:
        asyncio.run(update_settings(SettingsRequest(data_source="demo", daily_lock_enabled=True, daily_profit_target=1600.0, daily_loss_limit=1500.0)))
        today_dt = datetime.now(IST).replace(hour=10, minute=0, second=0, microsecond=0)
        base_ep = int(today_dt.timestamp())
        # Insert 3 wins (+340 each -> +1020 total)
        for i in range(3):
            ep = base_ep + i * 240
            t = test_journal.open_trade(
                side="CE",
                strike=24600,
                symbol="NIFTY_DEMO_24600CE",
                timeframe="1",
                signal_time_epoch=ep - 60,
                entry_time_epoch=ep,
                entry_price=255.0,
                target_price=258.0,
                sl_price=252.0,
                lots=2,
                lot_size=65,
                fee_per_trade=50.0,
                source_mode="DEMO",
            )
            assert t is not None
            test_journal.close_trade(int(t["id"]), exit_price=258.0, status="TARGET", exit_time_epoch=ep + 20)

        # At 1600 profit lock -> not locked yet (1020 < 1600)
        snap1 = asyncio.run(get_state())
        assert snap1["settings"]["daily_lock"]["locked"] is False
        assert len(snap1["journal"]["daily"]["trades"]) == 3

        # User edits Profit Lock amount to ₹650 -> locks after 2nd trade (+680 >= 650)!
        snap2 = asyncio.run(update_settings(SettingsRequest(daily_profit_target=650.0)))
        assert snap2["settings"]["daily_profit_target"] == 650.0
        assert snap2["settings"]["daily_lock"]["locked"] is True
        assert snap2["settings"]["daily_lock"]["reason"] == "TARGET_REACHED"
        assert len(snap2["journal"]["daily"]["trades"]) == 2
        assert snap2["journal"]["daily"]["summary"]["net_pnl"] == 680.0

        # User raises Profit Lock amount to ₹2000 -> unlocks immediately!
        snap3 = asyncio.run(update_settings(SettingsRequest(daily_profit_target=2000.0)))
        assert snap3["settings"]["daily_profit_target"] == 2000.0
        assert snap3["settings"]["daily_lock"]["locked"] is False
        assert len(snap3["journal"]["daily"]["trades"]) == 3
    finally:
        service.journal = orig_journal
        srv.journal = orig_journal


def test_day_end_excursion_target_ladder_and_premium_range_analytics(tmp_path: Path) -> None:
    db = PaperJournal(tmp_path / "analytics.db")
    # Trade 1 (₹255 band, TARGET): entry 255, dipped -1.0 (254.0), hit target +3.0 (258.0)
    t1 = db.open_trade(
        side="CE", strike=25600, symbol="NIFTY25600CE", timeframe="1",
        signal_time_epoch=_ts(9, 25), entry_time_epoch=_ts(9, 26),
        entry_price=255.0, target_price=258.0, sl_price=252.0,
        lots=2, lot_size=65, fee_per_trade=50.0, source_mode="LIVE",
    )
    assert t1 is not None
    db.update_open_trade_mtm(int(t1["id"]), 254.0)
    db.update_open_trade_mtm(int(t1["id"]), 258.0)
    db.close_trade(int(t1["id"]), exit_price=258.0, status="TARGET", exit_time_epoch=_ts(9, 27))

    # Trade 2 (₹255 band, SL HIT): entry 256, moved UP +2.2 pts (258.2) BEFORE reversing to SL 253.0!
    t2 = db.open_trade(
        side="CE", strike=25600, symbol="NIFTY25600CE", timeframe="1",
        signal_time_epoch=_ts(9, 35), entry_time_epoch=_ts(9, 36),
        entry_price=256.0, target_price=259.0, sl_price=253.0,
        lots=2, lot_size=65, fee_per_trade=50.0, source_mode="LIVE",
    )
    assert t2 is not None
    db.update_open_trade_mtm(int(t2["id"]), 258.2)
    db.close_trade(int(t2["id"]), exit_price=253.0, status="SL HIT", exit_time_epoch=_ts(9, 38))

    # Trade 3 (₹275 band, SL HIT): entry 275, moved UP +1.4 pts (276.4) BEFORE hitting SL 272.0!
    t3 = db.open_trade(
        side="PE", strike=26150, symbol="NIFTY26150PE", timeframe="1",
        signal_time_epoch=_ts(9, 45), entry_time_epoch=_ts(9, 46),
        entry_price=275.0, target_price=278.0, sl_price=272.0,
        lots=2, lot_size=65, fee_per_trade=50.0, source_mode="LIVE",
    )
    assert t3 is not None
    db.update_open_trade_mtm(int(t3["id"]), 276.4)
    db.close_trade(int(t3["id"]), exit_price=272.0, status="SL HIT", exit_time_epoch=_ts(9, 48))

    trades = db.get_trades_for_date("2026-12-11", "LIVE")
    report = build_day_end_analytics(trades, {}, target_pts=3.0, sl_pts=3.0, lots=2, lot_size=65, fee_per_trade=50.0)
    exc = report["excursion_summary"]
    assert exc["closed_trades"] == 3
    assert exc["sl_count"] == 2
    assert exc["sl_avg_mfe_pts"] == 1.8  # avg(2.2, 1.4)
    assert exc["sl_max_mfe_pts"] == 2.2
    assert exc["win_avg_mae_pts"] == 1.0

    # Target ladder: at +1.0 pt all 3 trades reached >= 1.0 -> 100% accuracy!
    row_1pt = next(r for r in report["target_ladder"] if r["target_pts"] == 1.0)
    assert row_1pt["wins"] == 3
    assert row_1pt["accuracy_pct"] == 100.0

    # At +2.0 pts: Trade 1 (+3.0) and Trade 2 (+2.2) win; Trade 3 (+1.4) loses -> 66.7% accuracy!
    row_2pt = next(r for r in report["target_ladder"] if r["target_pts"] == 2.0)
    assert row_2pt["wins"] == 2
    assert row_2pt["losses"] == 1
    assert row_2pt["accuracy_pct"] == 66.7

    # Premium range: ₹250-260 (2 trades, 1W/1L, Net -100) beats ₹270-280 (1 trade, 0W/1L, Net -440)
    best_band = report["suggestions"]["best_premium_range"]
    assert best_band is not None
    assert best_band["range_label"] == "₹250–260"
    assert len(report["suggestions"]["headline_notes"]) >= 3

    # API endpoint smoke check
    orig_journal = service.journal
    service.journal = db
    srv.journal = db
    try:
        api_res = asyncio.run(get_journal_analytics(trade_date="2026-12-11", scope="day", source_mode="LIVE"))
        assert api_res["excursion_summary"]["sl_avg_mfe_pts"] == 1.8
        assert api_res["scope"] == "day"
    finally:
        service.journal = orig_journal
        srv.journal = orig_journal


def test_editable_premium_range_updates_settings_and_strike_selection(tmp_path: Path) -> None:
    orig_journal = service.journal
    orig_min, orig_max = service.min_premium, service.max_premium
    test_journal = PaperJournal(tmp_path / "range_edit.db")
    service.journal = test_journal
    srv.journal = test_journal
    try:
        asyncio.run(update_settings(SettingsRequest(data_source="demo", min_premium=240.0, max_premium=280.0)))
        # Ensure current PE strike's LTP is above 260 so narrowing to 240-260 triggers rollover to 24650 (₹246.40)
        service.option_charts["PE"].ltp = 263.90
        snap = asyncio.run(update_settings(SettingsRequest(min_premium=240.0, max_premium=260.0)))
        assert snap["settings"]["min_premium"] == 240.0
        assert snap["settings"]["max_premium"] == 260.0
        # Demo PE 24650 is ₹246.40 (inside 240-260), whereas 24700 is ₹263.90 (outside 240-260)
        assert snap["option_charts"]["PE"]["strike"] == 24650
        assert snap["option_charts"]["CE"]["strike"] == 24600

        # Invalid range (max <= min) is ignored cleanly
        snap_bad = asyncio.run(update_settings(SettingsRequest(min_premium=270.0, max_premium=250.0)))
        assert snap_bad["settings"]["min_premium"] == 240.0
        assert snap_bad["settings"]["max_premium"] == 260.0
    finally:
        service.min_premium = orig_min
        service.max_premium = orig_max
        service.journal = orig_journal
        srv.journal = orig_journal




