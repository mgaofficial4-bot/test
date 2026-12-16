"""Fyers live NIFTY option chain + 240-280 strike selector + Flat-Top Hammer paper execution service."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
import hashlib
import json
import logging
from pathlib import Path
import random
import secrets
import threading
import time
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

from app.paper_journal import PaperJournal
from app.strategy_engine import (
    DEFAULT_BUFFER_PTS,
    DEFAULT_CUTOFF_TIME,
    DEFAULT_DAILY_LOSS_LIMIT,
    DEFAULT_DAILY_PROFIT_TARGET,
    DEFAULT_FEE_PER_TRADE,
    DEFAULT_LOTS,
    DEFAULT_MAX_PREMIUM,
    DEFAULT_MIN_PREMIUM,
    DEFAULT_SIGNAL_COOLDOWN_MINS,
    DEFAULT_SL_PTS,
    DEFAULT_START_TIME,
    DEFAULT_TARGET_PTS,
    IST,
    NIFTY_LOT_SIZE,
    Candle,
    SideKey,
    StrikeRow,
    build_day_end_analytics,
    evaluate_candles_for_chart,
    format_ist_date,
    format_ist_hhmm,
    is_strict_flat_top_hammer,
    is_within_entry_window,
    normalize_hhmm,
    pick_range_strike,
    simulate_trade_with_candles,
)

FYERS_NIFTY_INDEX = "NSE:NIFTY50-INDEX"
FYERS_TOKEN_URL = "https://api-t1.fyers.in/api/v3/validate-authcode"
FYERS_HTTP_USER_AGENT = "FlatTopHammerDesk/1.0"

VALID_TIMEFRAMES: dict[str, int] = {
    "1": 1,
    "3": 3,
    "5": 5,
    "15": 15,
}

_SDK_LOG_LOCK = threading.Lock()


@dataclass
class OptionChartState:
    side: SideKey
    symbol: str = ""
    strike: int = 0
    mode: str = "auto"  # "auto" (240-280) | "manual"
    ltp: float = 0.0
    prev_close: float = 0.0
    change: float = 0.0
    change_pct: float = 0.0
    candles: list[Candle] = field(default_factory=list)
    analysis: dict[str, Any] = field(default_factory=lambda: {"signals": [], "trades": [], "summary": {}})
    pending_setup: dict[str, Any] | None = None

    def reset(self) -> None:
        self.symbol = ""
        self.strike = 0
        self.mode = "auto"
        self.ltp = 0.0
        self.prev_close = 0.0
        self.change = 0.0
        self.change_pct = 0.0
        self.candles = []
        self.analysis = {"signals": [], "trades": [], "summary": {}}
        self.pending_setup = None

    def to_dict(
        self,
        active_trade: dict[str, Any] | None = None,
        min_premium: float = DEFAULT_MIN_PREMIUM,
        max_premium: float = DEFAULT_MAX_PREMIUM,
    ) -> dict[str, Any]:
        return {
            "side": self.side,
            "symbol": self.symbol,
            "strike": self.strike,
            "mode": self.mode,
            "ltp": self.ltp,
            "change": self.change,
            "change_pct": self.change_pct,
            "in_target_range": min_premium <= self.ltp <= max_premium if self.ltp > 0 else False,
            "candles": [c.to_dict() for c in self.candles],
            "analysis": self.analysis,
            "active_trade": active_trade,
            "pending_setup": self.pending_setup,
        }

    def tick_dict(
        self,
        active_trade: dict[str, Any] | None = None,
        min_premium: float = DEFAULT_MIN_PREMIUM,
        max_premium: float = DEFAULT_MAX_PREMIUM,
    ) -> dict[str, Any]:
        return {
            "side": self.side,
            "symbol": self.symbol,
            "strike": self.strike,
            "mode": self.mode,
            "ltp": self.ltp,
            "change": self.change,
            "change_pct": self.change_pct,
            "in_target_range": min_premium <= self.ltp <= max_premium if self.ltp > 0 else False,
            "last_candle": self.candles[-1].to_dict() if self.candles else None,
            "active_trade": active_trade,
            "pending_setup": self.pending_setup,
        }


def _without_sdk_file_logs(module: Any, factory: Callable[[], Any]) -> Any:
    with _SDK_LOG_LOCK:
        original = module.logging.FileHandler
        module.logging.FileHandler = lambda *args, **kwargs: logging.NullHandler()
        try:
            return factory()
        finally:
            module.logging.FileHandler = original


def _is_fyers_success(resp: Any) -> bool:
    return isinstance(resp, dict) and (resp.get("s") == "ok" or resp.get("code") == 200)


def _is_token_error(payload: Any) -> bool:
    text = str(payload).lower()
    return any(tok in text for tok in ("token", "expired", "invalid", "unauth", "-15", "-16", "-17"))


def _read_env_file(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    if not path.exists():
        return result
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, sep, val = line.partition("=")
        if not sep:
            continue
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if key in ("FYERS_CLIENT_ID", "FYERS_SECRET_ID", "FYERS_REDIRECT_URI", "FYERS_ACCESS_TOKEN"):
            if val:
                result[key] = val
    return result


def load_fyers_credentials(local_env: Path, fallback_envs: list[Path]) -> dict[str, str]:
    creds: dict[str, str] = {}
    for path in [*reversed(fallback_envs), local_env]:
        creds.update(_read_env_file(path))
    return creds


def save_local_fyers_token(local_env: Path, token: str) -> None:
    if not token or "\n" in token or "\r" in token:
        raise ValueError("Invalid access token")
    lines = local_env.read_text(encoding="utf-8").splitlines() if local_env.exists() else []
    updated = False
    for idx, line in enumerate(lines):
        key, sep, _ = line.strip().partition("=")
        if sep and key.strip() == "FYERS_ACCESS_TOKEN":
            lines[idx] = f"FYERS_ACCESS_TOKEN={token}"
            updated = True
    if not updated:
        lines.append(f"FYERS_ACCESS_TOKEN={token}")
    local_env.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _extract_auth_code(raw_input: str) -> str:
    text = raw_input.strip()
    if not text:
        return ""
    if "auth_code=" in text:
        parsed = urlsplit(text)
        vals = parse_qs(parsed.query).get("auth_code") or parse_qs(text).get("auth_code") or []
        if vals:
            return vals[0].strip()
    return text


class FyersHammerService:
    """Manages Fyers NIFTY Option Chain, 240-280 strike selection, and Flat-Top Hammer paper trades."""

    def __init__(
        self,
        local_env: Path,
        fallback_envs: list[Path],
        journal: PaperJournal,
        on_update: Callable[[dict[str, Any]], None] | None = None,
        settings_file: Path | None = None,
    ) -> None:
        self.local_env = local_env
        self.fallback_envs = fallback_envs
        self.journal = journal
        self.on_update = on_update
        self.settings_file = settings_file

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._rollover_event = threading.Event()
        self._socket_thread: threading.Thread | None = None
        self._chain_thread: threading.Thread | None = None
        self._demo_thread: threading.Thread | None = None
        self._socket: Any = None
        self._api: Any = None

        # Strategy & Trade Settings (user defaults)
        self.timeframe: str = "1"
        self.selected_expiry: str = ""
        self.poll_interval_seconds: int = 3
        self.data_source: str = "fyers"  # "fyers" | "demo"
        self.min_premium: float = DEFAULT_MIN_PREMIUM
        self.max_premium: float = DEFAULT_MAX_PREMIUM
        self.buffer_pts: float = DEFAULT_BUFFER_PTS
        self.target_pts: float = DEFAULT_TARGET_PTS
        self.sl_pts: float = DEFAULT_SL_PTS
        self.lots: int = DEFAULT_LOTS
        self.lot_size: int = NIFTY_LOT_SIZE
        self.fee_per_trade: float = DEFAULT_FEE_PER_TRADE
        self.start_time: str = DEFAULT_START_TIME
        self.cutoff_time: str = DEFAULT_CUTOFF_TIME
        self.auto_paper_trade: bool = True
        self.daily_lock_enabled: bool = False
        self.daily_profit_target: float = DEFAULT_DAILY_PROFIT_TARGET
        self.daily_loss_limit: float = DEFAULT_DAILY_LOSS_LIMIT
        self.signal_cooldown_mins: int = DEFAULT_SIGNAL_COOLDOWN_MINS
        self._load_persisted_settings()

        # Connection state
        self.fyers_connected: bool = False
        self.login_required: bool = False
        self.status_message: str = "Initializing Fyers connection..."
        self.last_tick_at: str | None = None
        self.last_chain_at: str | None = None

        # Market state (Spot shown only as compact header badge; no spot chart!)
        self.spot_price: float = 0.0
        self.spot_change: float = 0.0
        self.spot_change_pct: float = 0.0
        self.prev_close: float = 0.0
        self.expiries: list[dict[str, Any]] = []
        self.active_expiry_label: str = "--"
        self.option_chain: list[StrikeRow] = []
        self._option_meta: dict[str, dict[str, float]] = {}

        self.option_charts: dict[SideKey, OptionChartState] = {
            "CE": OptionChartState(side="CE"),
            "PE": OptionChartState(side="PE"),
        }
        self.manual_strikes: dict[SideKey, int | None] = {"CE": None, "PE": None}
        self._demo_rng = random.Random(42)
        self._candle_cache: dict[tuple[str, str, str], tuple[float, list[Candle]]] = {}

    def _load_persisted_settings(self) -> None:
        if not self.settings_file or not self.settings_file.exists():
            return
        try:
            data = json.loads(self.settings_file.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return
            if "buffer_pts" in data and float(data["buffer_pts"]) >= 0:
                self.buffer_pts = round(float(data["buffer_pts"]), 2)
            if "target_pts" in data and float(data["target_pts"]) > 0:
                self.target_pts = round(float(data["target_pts"]), 2)
            if "sl_pts" in data and float(data["sl_pts"]) > 0:
                self.sl_pts = round(float(data["sl_pts"]), 2)
            if "lots" in data and int(data["lots"]) >= 1:
                self.lots = int(data["lots"])
            if "fee_per_trade" in data and float(data["fee_per_trade"]) >= 0:
                self.fee_per_trade = round(float(data["fee_per_trade"]), 2)
            if "cutoff_time" in data:
                self.cutoff_time = normalize_hhmm(str(data["cutoff_time"]), self.cutoff_time)
            if "auto_paper_trade" in data:
                self.auto_paper_trade = bool(data["auto_paper_trade"])
            if "daily_lock_enabled" in data:
                self.daily_lock_enabled = bool(data["daily_lock_enabled"])
            if "daily_profit_target" in data and float(data["daily_profit_target"]) >= 0:
                self.daily_profit_target = round(float(data["daily_profit_target"]), 2)
            if "daily_loss_limit" in data and float(data["daily_loss_limit"]) >= 0:
                self.daily_loss_limit = round(float(data["daily_loss_limit"]), 2)
            if "signal_cooldown_mins" in data and int(data["signal_cooldown_mins"]) >= 0:
                self.signal_cooldown_mins = int(data["signal_cooldown_mins"])
            if "min_premium" in data and "max_premium" in data:
                lo = round(float(data["min_premium"]), 2)
                hi = round(float(data["max_premium"]), 2)
                if lo >= 1.0 and hi > lo:
                    self.min_premium = lo
                    self.max_premium = hi
        except Exception:
            pass

    def _save_persisted_settings_locked(self) -> None:
        if not self.settings_file:
            return
        # Avoid overwriting live user settings during isolated unit tests using tmp_path journals
        if self.journal.db_path.parent != self.settings_file.parent:
            return
        try:
            self.settings_file.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "buffer_pts": self.buffer_pts,
                "target_pts": self.target_pts,
                "sl_pts": self.sl_pts,
                "lots": self.lots,
                "fee_per_trade": self.fee_per_trade,
                "cutoff_time": self.cutoff_time,
                "auto_paper_trade": self.auto_paper_trade,
                "daily_lock_enabled": self.daily_lock_enabled,
                "daily_profit_target": self.daily_profit_target,
                "daily_loss_limit": self.daily_loss_limit,
                "signal_cooldown_mins": self.signal_cooldown_mins,
                "min_premium": self.min_premium,
                "max_premium": self.max_premium,
            }
            self.settings_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except Exception:
            pass

    def start(self) -> None:
        self._stop_event.clear()
        self._rollover_event.clear()
        # Preserve historical trades inside either the default 240-280 band or the user's configured band
        clean_lo = min(DEFAULT_MIN_PREMIUM, self.min_premium)
        clean_hi = max(DEFAULT_MAX_PREMIUM, self.max_premium)
        self.journal.cleanup_out_of_range_trades(clean_lo, clean_hi)
        self._connect_and_seed()
        self._socket_thread = threading.Thread(target=self._socket_loop, daemon=True, name="fyers-ws")
        self._chain_thread = threading.Thread(target=self._chain_loop, daemon=True, name="fyers-chain")
        self._demo_thread = threading.Thread(target=self._demo_loop, daemon=True, name="demo-sim")
        self._socket_thread.start()
        self._chain_thread.start()
        self._demo_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._rollover_event.set()
        if self._socket is not None:
            try:
                self._socket.close_connection()
            except Exception:
                pass

    def _source_mode_key(self) -> str:
        return "DEMO" if self.data_source == "demo" else "LIVE"

    def _make_api(self, creds: dict[str, str]) -> Any:
        from fyers_apiv3 import fyersModel

        return _without_sdk_file_logs(
            fyersModel,
            lambda: fyersModel.FyersModel(
                client_id=creds["FYERS_CLIENT_ID"],
                token=creds["FYERS_ACCESS_TOKEN"],
                is_async=False,
                log_path="",
            ),
        )

    def _connect_and_seed(self) -> bool:
        creds = load_fyers_credentials(self.local_env, self.fallback_envs)
        if not all(creds.get(k) for k in ("FYERS_CLIENT_ID", "FYERS_SECRET_ID", "FYERS_REDIRECT_URI")):
            with self._lock:
                self.fyers_connected = False
                self.login_required = True
                self.status_message = "Fyers API credentials missing in .env — connect or switch to Demo"
            return False

        if not creds.get("FYERS_ACCESS_TOKEN"):
            with self._lock:
                self.fyers_connected = False
                self.login_required = True
                self.status_message = "Fyers access token missing — sync token or login"
            return False

        try:
            api = self._make_api(creds)
        except Exception as exc:
            with self._lock:
                self.fyers_connected = False
                self.login_required = True
                self.status_message = f"Fyers SDK init error: {exc}"
            return False

        with self._lock:
            self._api = api
            self.login_required = False
            self.status_message = "Loading NIFTY Option Chain (240–280 strikes)..."

        ok_chain = self.refresh_option_chain()
        self.refresh_candles()
        return ok_chain

    def _fetch_candles_for_symbol(self, api: Any, fyers_sym: str, tf: str) -> tuple[list[Candle], bool]:
        if api is None or not fyers_sym:
            return [], False
        now = int(time.time())
        days_back = 4 if tf in ("1", "3") else 10
        range_from = str(now - days_back * 86400)
        range_to = str(now)

        resp = None
        for attempt in range(3):
            try:
                resp = api.history(
                    {
                        "symbol": fyers_sym,
                        "resolution": tf,
                        "date_format": "0",
                        "range_from": range_from,
                        "range_to": range_to,
                        "cont_flag": "1",
                    }
                )
            except Exception as exc:
                resp = {"s": "error", "message": str(exc)}
            if _is_fyers_success(resp):
                break
            time.sleep(0.35 * (attempt + 1))

        if not _is_fyers_success(resp):
            return [], _is_token_error(resp)

        raw = resp.get("candles", [])[-300:]
        parsed: list[Candle] = []
        for row in raw:
            try:
                parsed.append(
                    Candle(
                        time=int(row[0]),
                        open=float(row[1]),
                        high=float(row[2]),
                        low=float(row[3]),
                        close=float(row[4]),
                        volume=int(float(row[5])) if len(row) > 5 else 0,
                    )
                )
            except (IndexError, TypeError, ValueError):
                continue
        return parsed, False

    def refresh_candles(self, sides: tuple[SideKey, ...] = ("CE", "PE")) -> bool:
        with self._lock:
            if self.data_source == "demo":
                self._seed_demo_data()
                return True
            api = self._api
            tf = self.timeframe
            targets = [
                (side, self.option_charts[side].symbol)
                for side in sides
                if self.option_charts[side].symbol
            ]
        if api is None or not targets:
            return False

        updated_any = False
        pending_events: list[dict[str, Any]] = []

        for side, sym in targets:
            parsed, token_expired = self._fetch_candles_for_symbol(api, sym, tf)
            if token_expired:
                with self._lock:
                    self.login_required = True
                    self.fyers_connected = False
                    self.status_message = "Fyers session expired — please re-login"
                return False
            if parsed:
                updated_any = True
                with self._lock:
                    chart = self.option_charts[side]
                    if chart.symbol == sym:
                        self._merge_official_candles_locked(chart, parsed)
                        if chart.candles:
                            today_ist = datetime.now(IST).strftime("%Y-%m-%d")
                            self._candle_cache[(sym, today_ist, tf)] = (time.time(), list(chart.candles))
                        if chart.ltp <= 0:
                            chart.ltp = round(chart.candles[-1].close, 2)
                        self._recompute_chart_analysis_locked(side)
                        evt = self._check_latest_closed_candle_entry_locked(side)
                        if evt is not None:
                            pending_events.append(evt)
                        pending_events.extend(self._reconcile_recent_chart_trades_locked(side))

        for evt in pending_events:
            self._emit_trade_event(evt)
        if updated_any:
            self._emit_update("snapshot")
        return updated_any

    def refresh_option_chain(self) -> bool:
        with self._lock:
            if self.data_source == "demo":
                self._seed_demo_data()
                return True
            api = self._api
            expiry = self.selected_expiry

        if api is None:
            return False

        resp = None
        for strike_count in (22, 18):
            try:
                resp = api.optionchain(
                    {
                        "symbol": FYERS_NIFTY_INDEX,
                        "strikecount": strike_count,
                        "timestamp": expiry,
                        "greeks": "0",
                    }
                )
            except Exception as exc:
                resp = {"s": "error", "message": str(exc)}
            if _is_fyers_success(resp):
                break
            time.sleep(0.3)

        if not _is_fyers_success(resp):
            msg = str(resp.get("message") if isinstance(resp, dict) else resp)
            if _is_token_error(resp):
                with self._lock:
                    self.login_required = True
                    self.fyers_connected = False
                    self.status_message = "Fyers session expired — please re-login"
            else:
                with self._lock:
                    self.status_message = f"Option chain error: {msg}"
            return False

        data = resp.get("data", {})
        expiries: list[dict[str, Any]] = []
        for item in data.get("expiryData", []):
            exp_val = str(item.get("expiry") or "")
            exp_date = str(item.get("date") or exp_val)
            if exp_val:
                expiries.append({"expiry": exp_val, "date": exp_date})

        by_strike: dict[int, StrikeRow] = {}
        option_meta: dict[str, dict[str, float]] = {}
        spot_from_chain = 0.0
        spot_chg = 0.0
        spot_chgp = 0.0
        prev_close = 0.0

        for item in data.get("optionsChain", []):
            opt_type = item.get("option_type")
            if opt_type not in ("CE", "PE"):
                if item.get("symbol") == FYERS_NIFTY_INDEX or int(float(item.get("strike_price") or 0)) == -1:
                    try:
                        spot_from_chain = float(item.get("ltp") or 0.0)
                        spot_chg = float(item.get("ltpch") or 0.0)
                        spot_chgp = float(item.get("ltpchp") or 0.0)
                        prev_close = float(item.get("prev_close_price") or 0.0)
                    except (TypeError, ValueError):
                        pass
                continue

            try:
                strike = int(float(item["strike_price"]))
            except (KeyError, TypeError, ValueError):
                continue

            vol = float(item.get("volume") or item.get("vol_traded_today") or 0.0)
            oi = float(item.get("oi") or 0.0)
            ltp = float(item.get("ltp") or 0.0)
            opt_sym = str(item.get("symbol") or "").strip()
            opt_chg = float(item.get("ltpch") or 0.0)
            opt_chgp = float(item.get("ltpchp") or 0.0)
            opt_prev = float(item.get("prev_close_price") or 0.0)
            if opt_prev <= 0 and ltp > 0 and opt_chg != 0:
                opt_prev = ltp - opt_chg
            if opt_sym:
                option_meta[opt_sym] = {"prev_close": opt_prev, "chg": opt_chg, "chgp": opt_chgp}

            row = by_strike.setdefault(strike, StrikeRow(strike=strike))
            if opt_type == "CE":
                row.ce_ltp = ltp
                row.ce_volume = vol
                row.ce_oi = oi
                row.ce_symbol = opt_sym
            else:
                row.pe_ltp = ltp
                row.pe_volume = vol
                row.pe_oi = oi
                row.pe_symbol = opt_sym

        rows = [by_strike[s] for s in sorted(by_strike)]
        now_ist = datetime.now(IST).strftime("%H:%M:%S")
        changed_sides: list[SideKey] = []

        with self._lock:
            if expiries:
                self.expiries = expiries
                if not self.selected_expiry:
                    self.active_expiry_label = expiries[0]["date"]
                else:
                    match = next((e["date"] for e in expiries if e["expiry"] == self.selected_expiry), self.selected_expiry)
                    self.active_expiry_label = match

            if spot_from_chain > 0:
                self.spot_price = round(spot_from_chain, 2)
                if prev_close > 0:
                    self.prev_close = round(prev_close, 2)
                self.spot_change = round(spot_chg, 2)
                self.spot_change_pct = round(spot_chgp, 2)

            self.option_chain = rows
            self._option_meta = option_meta
            self.last_chain_at = now_ist
            self.login_required = False
            self.status_message = "Fyers Live Feed Active" if self.fyers_connected else "Fyers NIFTY Chain Connected"
            changed_sides = self._sync_option_charts_locked()

        if changed_sides:
            self.refresh_candles(tuple(changed_sides))
        else:
            self._emit_update("snapshot")
        return True

    def _select_strike_row_locked(self, side: SideKey, require_sym: bool) -> tuple[StrikeRow | None, str]:
        chart = self.option_charts[side]
        manual = self.manual_strikes.get(side)
        if manual is not None:
            sym_attr = "ce_symbol" if side == "CE" else "pe_symbol"
            for row in self.option_chain:
                if row.strike == manual and (not require_sym or bool(getattr(row, sym_attr, ""))):
                    return row, "manual"
            if self.option_chain:
                self.manual_strikes[side] = None

        open_trade = self.journal.get_open_trade_for_side(side, self._source_mode_key())
        keep_locked = open_trade is not None and open_trade.get("symbol") == chart.symbol
        chosen = pick_range_strike(
            rows=self.option_chain,
            side=side,
            current_symbol=chart.symbol if chart.mode == "auto" else "",
            current_ltp=chart.ltp if chart.mode == "auto" else None,
            min_premium=self.min_premium,
            max_premium=self.max_premium,
            require_symbol=require_sym,
            keep_current_locked=keep_locked,
        )
        return chosen, "auto"

    def _sync_option_charts_locked(self) -> list[SideKey]:
        changed: list[SideKey] = []
        require_sym = self.data_source == "fyers"
        for side in ("CE", "PE"):
            chart = self.option_charts[side]
            chosen, mode = self._select_strike_row_locked(side, require_sym=require_sym)
            if chosen is None:
                chart.reset()
                continue

            new_sym = (chosen.ce_symbol if side == "CE" else chosen.pe_symbol) or f"NIFTY_DEMO_{chosen.strike}{side}"
            chain_ltp = float(chosen.ce_ltp if side == "CE" else chosen.pe_ltp)
            meta = self._option_meta.get(new_sym, {})
            chart.mode = mode

            if new_sym != chart.symbol:
                chart.symbol = new_sym
                chart.strike = chosen.strike
                chart.ltp = round(chain_ltp, 2)
                chart.prev_close = round(float(meta.get("prev_close") or 0.0), 2)
                chart.change = round(float(meta.get("chg") or 0.0), 2)
                chart.change_pct = round(float(meta.get("chgp") or 0.0), 2)
                chart.candles = []
                chart.analysis = {"signals": [], "trades": [], "summary": {}}
                chart.pending_setup = None
                changed.append(side)
            else:
                if chain_ltp > 0 and (chart.ltp <= 0 or not self.fyers_connected):
                    chart.ltp = round(chain_ltp, 2)
                if meta.get("prev_close"):
                    chart.prev_close = round(float(meta["prev_close"]), 2)
                if chart.prev_close > 0 and chart.ltp > 0:
                    chart.change = round(chart.ltp - chart.prev_close, 2)
                    chart.change_pct = round((chart.change / chart.prev_close) * 100.0, 2)
        return changed

    def _recompute_chart_analysis_locked(self, side: SideKey) -> None:
        chart = self.option_charts[side]
        if not chart.candles or chart.mode != "auto":
            chart.analysis = {
                "signals": [],
                "trades": [],
                "summary": {},
                "manual_view_only": chart.mode != "auto",
            }
            return
        chart.analysis = evaluate_candles_for_chart(
            candles=chart.candles,
            buffer_pts=self.buffer_pts,
            target_pts=self.target_pts,
            sl_pts=self.sl_pts,
            lots=self.lots,
            lot_size=self.lot_size,
            fee_per_trade=self.fee_per_trade,
            start_time=self.start_time,
            cutoff_time=self.cutoff_time,
            filter_today_only=True,
            min_entry_price=self.min_premium,
            max_entry_price=self.max_premium,
            cooldown_minutes=self.signal_cooldown_mins,
        )

    def _get_today_lock_state_locked(self) -> dict[str, Any]:
        today_ist = datetime.now(IST).strftime("%Y-%m-%d")
        source_mode = self._source_mode_key()
        report = self.journal.get_daily_report(
            trade_date=today_ist,
            source_mode=source_mode,
            daily_lock_enabled=self.daily_lock_enabled,
            daily_profit_target=self.daily_profit_target,
            daily_loss_limit=self.daily_loss_limit,
        )
        return report["daily_lock"]

    def _get_cooldown_status_locked(self, now_epoch: int | None = None) -> dict[str, Any]:
        now_ep = int(now_epoch if now_epoch is not None else time.time())
        trade_date = format_ist_date(now_ep)
        source_mode = self._source_mode_key()
        cooldown_mins = max(0, int(self.signal_cooldown_mins))
        cooldown_sec = cooldown_mins * 60
        last_ep = self.journal.get_last_trade_entry_epoch(
            trade_date=trade_date,
            source_mode=source_mode,
            max_epoch=now_ep,
        )
        remaining = 0
        unlock_epoch: int | None = None
        if cooldown_sec > 0 and last_ep is not None:
            unlock_epoch = last_ep + cooldown_sec
            remaining = max(0, unlock_epoch - now_ep)
        return {
            "enabled": cooldown_sec > 0,
            "active": remaining > 0,
            "cooldown_mins": cooldown_mins,
            "remaining_sec": remaining,
            "last_entry_epoch": last_ep,
            "unlock_epoch": unlock_epoch,
        }

    def _arm_or_expire_pending_setup_locked(self, side: SideKey, now_epoch: int | None = None) -> None:
        """Arm pending (High + buffer) setup only on default auto 240-280 charts."""
        chart = self.option_charts[side]
        if chart.mode != "auto" or len(chart.candles) < 2 or not chart.symbol:
            chart.pending_setup = None
            return
        if self.daily_lock_enabled and self._get_today_lock_state_locked().get("locked"):
            chart.pending_setup = None
            return
        now_ep = int(now_epoch if now_epoch is not None else time.time())
        if self._get_cooldown_status_locked(now_ep)["active"]:
            chart.pending_setup = None
            return

        sig_bar = chart.candles[-2]
        entry_bar = chart.candles[-1]

        # Expire any setup belonging to an older candle
        if chart.pending_setup is not None and chart.pending_setup["next_bucket_epoch"] != entry_bar.time:
            chart.pending_setup = None

        if not self.auto_paper_trade:
            chart.pending_setup = None
            return

        tf_sec = VALID_TIMEFRAMES.get(self.timeframe, 1) * 60
        if self.data_source == "fyers" and (now_ep - entry_bar.time) > tf_sec:
            return
        if format_ist_date(sig_bar.time) != format_ist_date(entry_bar.time):
            return
        if not is_strict_flat_top_hammer(sig_bar):
            return

        entry_hhmm = format_ist_hhmm(entry_bar.time)
        if not is_within_entry_window(entry_hhmm, start_time=self.start_time, cutoff_time=self.cutoff_time):
            return

        source_mode = self._source_mode_key()
        if self.journal.get_open_trade_for_side(side, source_mode) is not None:
            return

        # Do not re-arm if this exact signal already triggered a trade today
        if chart.pending_setup and chart.pending_setup["signal_time_epoch"] == sig_bar.time:
            return

        trigger_px = round(float(sig_bar.high) + self.buffer_pts, 2)
        if not (self.min_premium <= trigger_px <= self.max_premium):
            return

        chart.pending_setup = {
            "signal_time_epoch": sig_bar.time,
            "signal_hhmm": format_ist_hhmm(sig_bar.time),
            "signal_high": round(float(sig_bar.high), 2),
            "trigger_price": trigger_px,
            "target_price": round(trigger_px + self.target_pts, 2),
            "sl_price": round(trigger_px - self.sl_pts, 2),
            "next_bucket_epoch": entry_bar.time,
        }

    def _try_trigger_pending_setup_locked(self, side: SideKey, ltp: float, now_epoch: int) -> dict[str, Any] | None:
        """If immediate next candle crosses (signal.high + buffer_pts) inside 240-280 on auto chart, enter."""
        chart = self.option_charts[side]
        pending = chart.pending_setup
        if chart.mode != "auto" or not pending or not chart.candles:
            chart.pending_setup = None
            return None
        if self.daily_lock_enabled and self._get_today_lock_state_locked().get("locked"):
            chart.pending_setup = None
            return None
        if self._get_cooldown_status_locked(now_epoch)["active"]:
            chart.pending_setup = None
            return None

        cur_bar = chart.candles[-1]
        if cur_bar.time != pending["next_bucket_epoch"]:
            chart.pending_setup = None
            return None

        trigger_px = float(pending["trigger_price"])
        if not (self.min_premium <= trigger_px <= self.max_premium):
            chart.pending_setup = None
            return None
        if max(float(ltp), float(cur_bar.high)) < trigger_px:
            return None

        entry_hhmm = format_ist_hhmm(now_epoch)
        if not is_within_entry_window(entry_hhmm, start_time=self.start_time, cutoff_time=self.cutoff_time):
            chart.pending_setup = None
            return None

        source_mode = self._source_mode_key()
        if self.journal.get_open_trade_for_side(side, source_mode) is not None:
            chart.pending_setup = None
            return None

        chart.pending_setup = None
        trade = self.journal.open_trade(
            side=side,
            strike=chart.strike,
            symbol=chart.symbol,
            timeframe=self.timeframe,
            signal_time_epoch=int(pending["signal_time_epoch"]),
            entry_time_epoch=now_epoch,
            entry_price=trigger_px,
            target_price=float(pending["target_price"]),
            sl_price=float(pending["sl_price"]),
            lots=self.lots,
            lot_size=self.lot_size,
            fee_per_trade=self.fee_per_trade,
            source_mode=source_mode,
        )
        if trade is None:
            return None
        if self.signal_cooldown_mins > 0:
            self.option_charts["CE"].pending_setup = None
            self.option_charts["PE"].pending_setup = None
        return {"event": "ENTRY", "side": side, "strike": chart.strike, "trade": trade}

    def _merge_official_candles_locked(self, chart: OptionChartState, official: list[Candle]) -> None:
        """Replace closed bars with exact Fyers exchange OHLC while preserving live forming WS tick state."""
        if not official:
            return
        if not chart.candles:
            chart.candles = list(official)
            return
        live_last = chart.candles[-1]
        merged = list(official)
        if live_last.time == merged[-1].time:
            cur = merged[-1]
            cur.high = round(max(cur.high, live_last.high), 2)
            cur.low = round(min(cur.low, live_last.low), 2)
            if chart.ltp > 0:
                cur.close = round(chart.ltp, 2)
        elif live_last.time > merged[-1].time:
            merged.append(live_last)
        chart.candles = merged[-320:]

    def _reconcile_recent_chart_trades_locked(self, side: SideKey, max_age_override: int | None = None) -> list[dict[str, Any]]:
        """Backfill any confirmed recent trade on active auto 240-280 strike missed by WS tick gaps."""
        if not self.auto_paper_trade and max_age_override is None:
            return []
        if max_age_override is None and self.daily_lock_enabled and self._get_today_lock_state_locked().get("locked"):
            return []
        chart = self.option_charts[side]
        if chart.mode != "auto" or not chart.symbol or not chart.analysis:
            return []
        source_mode = self._source_mode_key()
        now_epoch = int(time.time())
        max_age = max_age_override if max_age_override is not None else 1800
        events: list[dict[str, Any]] = []

        for t in chart.analysis.get("trades", []):
            entry_epoch = int(t.get("entry_time_epoch") or 0)
            sig_epoch = int(t.get("signal_time_epoch") or 0)
            entry_px = float(t.get("entry_price") or 0.0)
            if entry_epoch <= 0 or sig_epoch <= 0:
                continue
            if not (self.min_premium <= entry_px <= self.max_premium):
                continue
            if (now_epoch - entry_epoch) > max_age:
                continue
            trade_date = format_ist_date(entry_epoch)
            if self.journal.trade_exists(trade_date, chart.symbol, sig_epoch, source_mode):
                continue
            cooldown_sec = max(0, int(self.signal_cooldown_mins)) * 60
            if cooldown_sec > 0 and self.journal.has_trade_within_cooldown(
                trade_date, entry_epoch, cooldown_sec, source_mode
            ):
                continue
            if t.get("status") == "OPEN" and self.journal.get_open_trade_for_side(side, source_mode) is not None:
                continue

            opened = self.journal.open_trade(
                side=side,
                strike=chart.strike,
                symbol=chart.symbol,
                timeframe=self.timeframe,
                signal_time_epoch=sig_epoch,
                entry_time_epoch=entry_epoch,
                entry_price=float(t["entry_price"]),
                target_price=float(t["target_price"]),
                sl_price=float(t["sl_price"]),
                lots=self.lots,
                lot_size=self.lot_size,
                fee_per_trade=self.fee_per_trade,
                source_mode=source_mode,
            )
            if opened is None:
                continue

            status = str(t.get("status") or "OPEN")
            if status in ("TARGET", "SL HIT") and t.get("exit_price") is not None:
                closed = self.journal.close_trade(
                    int(opened["id"]),
                    exit_price=float(t["exit_price"]),
                    status=status,
                    exit_time_epoch=int(t.get("exit_time_epoch") or entry_epoch),
                )
                if closed and (now_epoch - entry_epoch) <= 180:
                    events.append({"event": status, "side": side, "strike": chart.strike, "trade": closed})
            elif status == "OPEN" and (now_epoch - entry_epoch) <= 180:
                events.append({"event": "ENTRY", "side": side, "strike": chart.strike, "trade": opened})

        return events

    def sync_replay_to_journal(self) -> dict[str, Any]:
        """Manually sync all confirmed Chart Replay signals from active CE/PE charts into today's Paper Journal."""
        with self._lock:
            events: list[dict[str, Any]] = []
            for side in ("CE", "PE"):
                self._recompute_chart_analysis_locked(side)
                events.extend(self._reconcile_recent_chart_trades_locked(side, max_age_override=86400))
        self._emit_update("snapshot")
        return {"ok": True, "synced_events": len(events), "state": self.snapshot()}

    def _check_latest_closed_candle_entry_locked(self, side: SideKey) -> dict[str, Any] | None:
        """Arm pending setup on latest closed Flat-Top Hammer and trigger if current bar already crossed High + buffer."""
        self._arm_or_expire_pending_setup_locked(side)
        chart = self.option_charts[side]
        if chart.pending_setup is None or not chart.candles:
            return None
        cur_bar = chart.candles[-1]
        return self._try_trigger_pending_setup_locked(side, cur_bar.high, int(time.time()))

    def _process_open_trades_on_tick_locked(self, symbol: str, ltp: float, now_epoch: int) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        source_mode = self._source_mode_key()
        for open_t in self.journal.get_open_trades(source_mode):
            if open_t["symbol"] != symbol:
                continue
            target_px = float(open_t["target_price"])
            sl_px = float(open_t["sl_price"])
            if ltp >= target_px:
                closed = self.journal.close_trade(
                    int(open_t["id"]),
                    exit_price=target_px,
                    status="TARGET",
                    exit_time_epoch=now_epoch,
                )
                if closed:
                    events.append(
                        {"event": "TARGET", "side": closed["side"], "strike": closed["strike"], "trade": closed}
                    )
                    self._rollover_event.set()
            elif ltp <= sl_px:
                closed = self.journal.close_trade(
                    int(open_t["id"]),
                    exit_price=sl_px,
                    status="SL HIT",
                    exit_time_epoch=now_epoch,
                )
                if closed:
                    events.append(
                        {"event": "SL HIT", "side": closed["side"], "strike": closed["strike"], "trade": closed}
                    )
                    self._rollover_event.set()
            else:
                self.journal.update_open_trade_mtm(int(open_t["id"]), ltp)
        if events and self.daily_lock_enabled and self._get_today_lock_state_locked().get("locked"):
            self.option_charts["CE"].pending_setup = None
            self.option_charts["PE"].pending_setup = None
        return events

    def _desired_ws_symbols_locked(self) -> list[str]:
        symbols = [FYERS_NIFTY_INDEX]
        for side in ("CE", "PE"):
            sym = self.option_charts[side].symbol
            if sym and sym not in symbols:
                symbols.append(sym)
        for t in self.journal.get_open_trades("LIVE"):
            sym = t["symbol"]
            if sym and sym not in symbols:
                symbols.append(sym)
        return symbols

    def _socket_loop(self) -> None:
        from fyers_apiv3.FyersWebsocket import data_ws

        while not self._stop_event.is_set():
            with self._lock:
                should_wait = self.data_source == "demo" or self.login_required
            if should_wait:
                self._stop_event.wait(1.5)
                continue

            creds = load_fyers_credentials(self.local_env, self.fallback_envs)
            token = creds.get("FYERS_ACCESS_TOKEN", "")
            client_id = creds.get("FYERS_CLIENT_ID", "")
            if not token or not client_id:
                self._stop_event.wait(3.0)
                continue

            ws_token = f"{client_id}:{token}" if ":" not in token else token
            disconnected = threading.Event()
            holder: dict[str, Any] = {}
            subscribed: set[str] = set()

            def on_connect() -> None:
                if self._stop_event.is_set():
                    disconnected.set()
                    return
                with self._lock:
                    self.fyers_connected = True
                    self.login_required = False
                    self.status_message = "Fyers Live Feed Active"
                    initial = self._desired_ws_symbols_locked()
                subscribed.update(initial)
                holder["socket"].subscribe(symbols=initial, data_type="SymbolUpdate")

            def on_message(message: Any) -> None:
                if self._stop_event.is_set() or not isinstance(message, dict):
                    return
                msg_sym = message.get("symbol")
                if not msg_sym:
                    return
                try:
                    ltp = float(message.get("ltp") or 0.0)
                except (TypeError, ValueError):
                    return
                if ltp <= 0:
                    return
                prev_close = float(message.get("prev_close_price") or 0.0)
                if msg_sym == FYERS_NIFTY_INDEX:
                    self._on_spot_tick(ltp, prev_close)
                else:
                    self._on_option_tick(msg_sym, ltp, prev_close)

            def on_error(error: Any) -> None:
                with self._lock:
                    self.fyers_connected = False
                    if _is_token_error(error):
                        self.login_required = True
                        self.status_message = "Fyers session expired — please re-login"
                    else:
                        self.status_message = "Fyers WebSocket reconnecting..."
                disconnected.set()

            def on_close(_msg: Any) -> None:
                with self._lock:
                    self.fyers_connected = False
                disconnected.set()

            sock = None
            try:
                sock = _without_sdk_file_logs(
                    data_ws,
                    lambda: data_ws.FyersDataSocket(
                        access_token=ws_token,
                        log_path="",
                        litemode=False,
                        write_to_file=False,
                        reconnect=False,
                        reconnect_retry=0,
                        on_connect=on_connect,
                        on_close=on_close,
                        on_error=on_error,
                        on_message=on_message,
                    ),
                )
                holder["socket"] = sock
                self._socket = sock
                sock.connect()
                while not self._stop_event.is_set() and not disconnected.wait(0.4):
                    if not sock.is_connected():
                        break
                    with self._lock:
                        desired = set(self._desired_ws_symbols_locked())
                    missing = sorted(desired - subscribed)
                    if missing:
                        sock.subscribe(symbols=missing, data_type="SymbolUpdate")
                        subscribed.update(missing)
            except Exception:
                with self._lock:
                    self.fyers_connected = False
            finally:
                if sock is not None:
                    try:
                        sock.close_connection()
                    except Exception:
                        pass
                self._socket = None

            if not self._stop_event.is_set():
                self._stop_event.wait(3.0)

    def _on_spot_tick(self, ltp: float, prev_close: float) -> None:
        now_ist = datetime.now(IST).strftime("%H:%M:%S")
        with self._lock:
            self.spot_price = round(ltp, 2)
            self.last_tick_at = now_ist
            if prev_close > 0:
                self.prev_close = round(prev_close, 2)
            if self.prev_close > 0:
                self.spot_change = round(ltp - self.prev_close, 2)
                self.spot_change_pct = round((self.spot_change / self.prev_close) * 100.0, 2)
        self._emit_update("tick")

    def _on_option_tick(self, msg_sym: str, ltp: float, prev_close: float, epoch_override: int | None = None) -> None:
        now_epoch = int(epoch_override or time.time())
        now_ist = datetime.fromtimestamp(now_epoch, tz=IST).strftime("%H:%M:%S")
        needs_rollover = False
        trade_events: list[dict[str, Any]] = []

        with self._lock:
            self.last_tick_at = now_ist
            # Check open trades first for exact Target / SL execution
            trade_events.extend(self._process_open_trades_on_tick_locked(msg_sym, ltp, now_epoch))

            tf_sec = VALID_TIMEFRAMES.get(self.timeframe, 1) * 60
            bucket = now_epoch - (now_epoch % tf_sec)

            for side in ("CE", "PE"):
                chart = self.option_charts[side]
                if chart.symbol != msg_sym:
                    continue
                chart.ltp = round(ltp, 2)
                if prev_close > 0:
                    chart.prev_close = round(prev_close, 2)
                if chart.prev_close > 0:
                    chart.change = round(ltp - chart.prev_close, 2)
                    chart.change_pct = round((chart.change / chart.prev_close) * 100.0, 2)

                is_new_candle = not chart.candles or chart.candles[-1].time != bucket
                if is_new_candle:
                    chart.candles.append(
                        Candle(
                            time=bucket,
                            open=round(ltp, 2),
                            high=round(ltp, 2),
                            low=round(ltp, 2),
                            close=round(ltp, 2),
                        )
                    )
                    if len(chart.candles) > 320:
                        chart.candles.pop(0)
                    # Previous candle just closed -> expire old pending setup & arm new High + buffer setup if valid
                    self._arm_or_expire_pending_setup_locked(side, now_epoch=now_epoch)
                else:
                    bar = chart.candles[-1]
                    bar.high = round(max(bar.high, ltp), 2)
                    bar.low = round(min(bar.low, ltp), 2)
                    bar.close = round(ltp, 2)

                # Check if this immediate next candle just crossed (signal.high + buffer_pts)
                evt = self._try_trigger_pending_setup_locked(side, ltp, now_epoch)
                if evt is not None:
                    trade_events.append(evt)

                self._recompute_chart_analysis_locked(side)

                if self.manual_strikes.get(side) is None and (ltp < self.min_premium or ltp > self.max_premium):
                    if self.journal.get_open_trade_for_side(side, self._source_mode_key()) is None:
                        needs_rollover = True

        for evt in trade_events:
            self._emit_trade_event(evt)
        if needs_rollover:
            self._rollover_event.set()
        self._emit_update("tick")

    def _chain_loop(self) -> None:
        last_candle_sync_bucket = -1
        last_candle_sync_at = 0.0
        while not self._stop_event.is_set():
            with self._lock:
                interval = max(2, min(30, self.poll_interval_seconds))
                source = self.data_source
                login_req = self.login_required
                tf_sec = VALID_TIMEFRAMES.get(self.timeframe, 1) * 60
            if source == "fyers" and not login_req:
                self.refresh_option_chain()
                now_ts = time.time()
                now_epoch = int(now_ts)
                cur_bucket = now_epoch // tf_sec
                sec_into_bar = now_epoch % tf_sec
                # Reconcile official Fyers OHLC candles right after each candle closes (sec >= 2) and every 12s
                if (cur_bucket != last_candle_sync_bucket and sec_into_bar >= 2) or (now_ts - last_candle_sync_at >= 12.0):
                    if self.refresh_candles(("CE", "PE")):
                        last_candle_sync_bucket = cur_bucket
                        last_candle_sync_at = now_ts
            self._rollover_event.wait(timeout=interval)
            self._rollover_event.clear()

    def _demo_loop(self) -> None:
        """Simulates live option ticks when data_source == 'demo' so alerts/paper trades can be tested anytime."""
        step = 0
        while not self._stop_event.is_set():
            self._stop_event.wait(1.2)
            if self._stop_event.is_set():
                break
            with self._lock:
                if self.data_source != "demo":
                    continue
                ce_sym = self.option_charts["CE"].symbol
                pe_sym = self.option_charts["PE"].symbol
                ce_ltp = self.option_charts["CE"].ltp or 258.0
                pe_ltp = self.option_charts["PE"].ltp or 261.0
                step += 1
                ce_next = round(max(220.0, min(295.0, ce_ltp + self._demo_rng.uniform(-1.35, 1.55))), 2)
                pe_next = round(max(220.0, min(295.0, pe_ltp + self._demo_rng.uniform(-1.35, 1.55))), 2)

            if ce_sym:
                self._on_option_tick(ce_sym, ce_next, 0.0)
            if pe_sym:
                self._on_option_tick(pe_sym, pe_next, 0.0)

    def _seed_demo_data(self) -> None:
        """Seed realistic NIFTY Option Chain with CE & PE strikes in 240-280 range and Flat-Top Hammer candles."""
        spot = 24720.0
        demo_rows = [
            StrikeRow(24450, 342.50, 1_200_000, 1_900_000, "NIFTY_DEMO_24450CE", 128.40, 2_100_000, 3_400_000, "NIFTY_DEMO_24450PE"),
            StrikeRow(24500, 304.20, 1_950_000, 2_600_000, "NIFTY_DEMO_24500CE", 156.80, 2_400_000, 3_900_000, "NIFTY_DEMO_24500PE"),
            StrikeRow(24550, 274.60, 2_450_000, 3_100_000, "NIFTY_DEMO_24550CE", 184.25, 2_900_000, 4_200_000, "NIFTY_DEMO_24550PE"),
            StrikeRow(24600, 256.80, 3_820_000, 4_550_000, "NIFTY_DEMO_24600CE", 214.10, 3_400_000, 4_800_000, "NIFTY_DEMO_24600PE"),
            StrikeRow(24650, 224.30, 4_100_000, 5_100_000, "NIFTY_DEMO_24650CE", 246.40, 4_050_000, 5_000_000, "NIFTY_DEMO_24650PE"),
            StrikeRow(24700, 194.15, 5_600_000, 6_800_000, "NIFTY_DEMO_24700CE", 263.90, 4_900_000, 5_750_000, "NIFTY_DEMO_24700PE"),
            StrikeRow(24750, 166.40, 4_900_000, 6_200_000, "NIFTY_DEMO_24750CE", 296.50, 3_100_000, 4_100_000, "NIFTY_DEMO_24750PE"),
            StrikeRow(24800, 141.20, 5_100_000, 7_100_000, "NIFTY_DEMO_24800CE", 332.10, 2_200_000, 3_100_000, "NIFTY_DEMO_24800PE"),
        ]

        now_dt = datetime.now(IST)
        # Anchor demo candles around today's active session (at least 10:30 IST if tested before 09:20)
        session_start = now_dt.replace(hour=9, minute=25, second=0, microsecond=0)
        tf_sec = VALID_TIMEFRAMES.get(self.timeframe, 1) * 60
        base_epoch = int(session_start.timestamp())

        with self._lock:
            self.spot_price = spot
            self.spot_change = 84.50
            self.spot_change_pct = 0.34
            self.prev_close = round(spot - self.spot_change, 2)
            self.option_chain = demo_rows
            self.expiries = [{"expiry": "DEMO_WEEKLY", "date": now_dt.strftime("%d-%b-%Y")}]
            self.active_expiry_label = f"Demo ({now_dt.strftime('%d-%b')})"
            self.status_message = "Demo Simulator Active (240–280 Range)"
            self._sync_option_charts_locked()

            for side in ("CE", "PE"):
                chart = self.option_charts[side]
                if not chart.symbol:
                    continue
                px = chart.ltp if chart.ltp > 0 else 258.0
                candles: list[Candle] = []
                # Generate 45 realistic bars with 3 clear Flat-Top Hammer signals
                hammer_indices = {10, 22, 34} if side == "CE" else {14, 27, 38}
                cur = round(px - 6.0, 2)
                for i in range(45):
                    t = base_epoch + i * tf_sec
                    if i in hammer_indices:
                        o = round(cur, 2)
                        c = round(o + 2.4, 2)
                        l = round(o - 2.6, 2)
                        h = c  # Strict Flat-Top!
                    elif i - 1 in hammer_indices:
                        # Next candle crosses High + 1pt buffer and hits +3 Target or -3 SL
                        o = round(cur, 2)
                        delta = 4.4 if (i % 4 != 0) else -3.6
                        c = round(o + (delta * 0.75 if delta > 0 else -2.5), 2)
                        h = round(max(o, c) + (4.3 if delta > 0 else 1.25), 2)
                        l = round(min(o, c) - (0.3 if delta > 0 else 2.5), 2)
                    else:
                        o = round(cur, 2)
                        step_d = ((i * 7 + (3 if side == "CE" else 5)) % 5 - 2) * 0.85
                        c = round(o + step_d, 2)
                        h = round(max(o, c) + 0.9, 2)
                        l = round(min(o, c) - 0.8, 2)
                    candles.append(Candle(time=t, open=o, high=h, low=l, close=c, volume=1500 + i * 40))
                    cur = c

                # Align current live bar to now
                now_bucket = int(time.time()) - (int(time.time()) % tf_sec)
                if candles[-1].time < now_bucket:
                    candles[-1].time = now_bucket
                chart.candles = candles
                today_ist = datetime.now(IST).strftime("%Y-%m-%d")
                self._candle_cache[(chart.symbol, today_ist, self.timeframe)] = (time.time(), list(candles))
                chart.ltp = round(candles[-1].close, 2)
                chart.prev_close = round(chart.ltp - 8.5, 2)
                chart.change = 8.5
                chart.change_pct = round((8.5 / chart.prev_close) * 100.0, 2)
                self._recompute_chart_analysis_locked(side)

    def trigger_demo_signal(self, side: SideKey) -> dict[str, Any]:
        """Inject a completed Strict Flat-Top Hammer + Next-Candle Open entry in Demo mode for instant UI/alert testing."""
        with self._lock:
            if self.data_source != "demo":
                return {"ok": False, "error": "Switch to Demo Simulator mode to inject a test signal."}
            chart = self.option_charts[side]
            if not chart.symbol or len(chart.candles) < 2:
                return {"ok": False, "error": f"No {side} chart loaded."}
            tf_sec = VALID_TIMEFRAMES.get(self.timeframe, 1) * 60
            now_epoch = int(time.time())
            bucket = now_epoch - (now_epoch % tf_sec)
            prev_bucket = bucket - tf_sec

            base = round(chart.ltp or 256.0, 2)
            # Replace/append a strict Flat-Top Hammer as the closed candle just before `bucket`
            hammer = Candle(
                time=prev_bucket,
                open=base,
                high=round(base + 2.5, 2),
                low=round(base - 2.4, 2),
                close=round(base + 2.5, 2),  # Strict Flat-Top!
                volume=4200,
            )
            if chart.candles[-1].time >= bucket:
                chart.candles[-1] = hammer
            else:
                chart.candles.append(hammer)

            entry_open = round(base + 2.50, 2)
            trigger_px = round(float(hammer.high) + self.buffer_pts, 2)
            # Override time check if tested outside 09:20-cutoff so user can test alerts anytime
            now_hhmm = format_ist_hhmm(bucket)
            sim_epoch = bucket
            if not is_within_entry_window(now_hhmm, self.start_time, self.cutoff_time):
                dt_today = datetime.now(IST).replace(hour=10, minute=30, second=0, microsecond=0)
                sim_epoch = int(dt_today.timestamp())
                chart.candles[-1].time = sim_epoch - tf_sec

            # Next candle opens at hammer close, then breaks High + 1pt buffer!
            chart.candles.append(
                Candle(
                    time=sim_epoch,
                    open=entry_open,
                    high=round(trigger_px + 0.15, 2),
                    low=entry_open,
                    close=round(trigger_px + 0.10, 2),
                    volume=800,
                )
            )
            chart.ltp = round(trigger_px + 0.10, 2)
            chart.pending_setup = None
            self._recompute_chart_analysis_locked(side)

            if self.journal.get_open_trade_for_side(side, "DEMO") is not None:
                return {"ok": False, "error": f"{side} already has an OPEN demo trade. Close or wait for TGT/SL."}

            trade = self.journal.open_trade(
                side=side,
                strike=chart.strike,
                symbol=chart.symbol,
                timeframe=self.timeframe,
                signal_time_epoch=chart.candles[-2].time,
                entry_time_epoch=sim_epoch,
                entry_price=trigger_px,
                target_price=round(trigger_px + self.target_pts, 2),
                sl_price=round(trigger_px - self.sl_pts, 2),
                lots=self.lots,
                lot_size=self.lot_size,
                fee_per_trade=self.fee_per_trade,
                source_mode="DEMO",
            )
        if trade:
            self._emit_trade_event({"event": "ENTRY", "side": side, "strike": chart.strike, "trade": trade})
            self._emit_update("snapshot")
            return {"ok": True, "trade": trade}
        return {"ok": False, "error": "Duplicate signal timestamp; wait a moment and try again."}

    def manual_square_off(self, trade_id: int) -> dict[str, Any]:
        with self._lock:
            source_mode = self._source_mode_key()
            open_trades = self.journal.get_open_trades(source_mode)
            target_t = next((t for t in open_trades if int(t["id"]) == int(trade_id)), None)
            if not target_t:
                return {"ok": False, "error": "Open trade not found."}
            side: SideKey = "CE" if target_t["side"] == "CE" else "PE"
            ltp = self.option_charts[side].ltp if self.option_charts[side].symbol == target_t["symbol"] else float(target_t["entry_price"])
            closed = self.journal.close_trade(int(trade_id), exit_price=ltp, status="SQUARED_OFF")
        if closed:
            self._emit_trade_event({"event": "SQUARED_OFF", "side": closed["side"], "strike": closed["strike"], "trade": closed})
            self._emit_update("snapshot")
            return {"ok": True, "trade": closed}
        return {"ok": False, "error": "Unable to square off trade."}

    def _fetch_candles_for_date_sync(self, api: Any, fyers_sym: str, trade_date: str, tf: str) -> list[Candle]:
        """Fetch full-day candles for a specific YYYY-MM-DD date from Fyers."""
        if api is None or not fyers_sym:
            return []
        try:
            day_dt = datetime.strptime(trade_date, "%Y-%m-%d").replace(tzinfo=IST)
        except ValueError:
            return []
        range_from = str(int(day_dt.replace(hour=9, minute=15, second=0).timestamp()))
        range_to = str(int(day_dt.replace(hour=15, minute=35, second=0).timestamp()))
        resp = None
        for attempt in range(3):
            try:
                resp = api.history(
                    {
                        "symbol": fyers_sym,
                        "resolution": tf,
                        "date_format": "0",
                        "range_from": range_from,
                        "range_to": range_to,
                        "cont_flag": "1",
                    }
                )
            except Exception as exc:
                resp = {"s": "error", "message": str(exc)}
            if _is_fyers_success(resp):
                break
            time.sleep(0.25 * (attempt + 1))

        if not _is_fyers_success(resp):
            return []

        parsed: list[Candle] = []
        for row in resp.get("candles", []):
            try:
                parsed.append(
                    Candle(
                        time=int(row[0]),
                        open=float(row[1]),
                        high=float(row[2]),
                        low=float(row[3]),
                        close=float(row[4]),
                        volume=int(float(row[5])) if len(row) > 5 else 0,
                    )
                )
            except (IndexError, TypeError, ValueError):
                continue
        return parsed

    def recalculate_trades_for_date(self, trade_date: str | None = None, source_mode: str | None = None) -> int:
        """Recalculate all trades on trade_date according to current Target, SL, Lots, and Fee settings."""
        target_date = trade_date or datetime.now(IST).strftime("%Y-%m-%d")
        today_ist = datetime.now(IST).strftime("%Y-%m-%d")
        with self._lock:
            mode = source_mode or self._source_mode_key()
            api = self._api if self.data_source == "fyers" else None
            target_pts = self.target_pts
            sl_pts = self.sl_pts
            lots = self.lots
            lot_size = self.lot_size
            fee_per_trade = self.fee_per_trade
            tf = self.timeframe
            tf_minutes = VALID_TIMEFRAMES.get(tf, 1)

            live_candles_map: dict[str, list[Candle]] = {}
            live_ltp_map: dict[str, float] = {}
            for side in ("CE", "PE"):
                ch = self.option_charts[side]
                if ch.symbol:
                    if ch.candles and target_date == today_ist:
                        live_candles_map[ch.symbol] = list(ch.candles)
                    if ch.ltp > 0:
                        live_ltp_map[ch.symbol] = ch.ltp
            for row in self.option_chain:
                if row.ce_symbol and row.ce_ltp > 0 and row.ce_symbol not in live_ltp_map:
                    live_ltp_map[row.ce_symbol] = row.ce_ltp
                if row.pe_symbol and row.pe_ltp > 0 and row.pe_symbol not in live_ltp_map:
                    live_ltp_map[row.pe_symbol] = row.pe_ltp

        trades = self.journal.get_trades_for_date(target_date, mode)
        if not trades:
            return 0

        now_ts = time.time()
        candles_by_sym: dict[str, list[Candle]] = {}
        symbols_needed = sorted({str(t["symbol"]) for t in trades if t.get("symbol")})

        for sym in symbols_needed:
            if sym in live_candles_map:
                candles_by_sym[sym] = live_candles_map[sym]
                continue
            cached = self._candle_cache.get((sym, target_date, tf))
            # Cache today's off-chart symbols for 20s and past dates for 300s for instant slider/input updates
            ttl = 20.0 if target_date == today_ist else 300.0
            if cached and (now_ts - cached[0]) <= ttl:
                candles_by_sym[sym] = cached[1]
                continue
            if api is not None:
                fetched = self._fetch_candles_for_date_sync(api, sym, target_date, tf)
                if fetched:
                    self._candle_cache[(sym, target_date, tf)] = (time.time(), fetched)
                    candles_by_sym[sym] = fetched
                    continue
            if cached:
                candles_by_sym[sym] = cached[1]

        updates: list[dict[str, Any]] = []
        for t in trades:
            sym = str(t.get("symbol") or "")
            trade_tf = VALID_TIMEFRAMES.get(str(t.get("timeframe") or tf), tf_minutes)
            updated = simulate_trade_with_candles(
                t,
                target_pts=target_pts,
                sl_pts=sl_pts,
                lots=lots,
                lot_size=lot_size,
                fee_per_trade=fee_per_trade,
                candles=candles_by_sym.get(sym),
                current_ltp=live_ltp_map.get(sym),
                timeframe_minutes=trade_tf,
            )
            updates.append(updated)

        return self.journal.apply_recalculated_trades(updates)

    def get_day_end_analytics(
        self,
        *,
        trade_date: str | None = None,
        scope: str = "day",
        source_mode: str | None = None,
    ) -> dict[str, Any]:
        """Compute Day-End (or All-Days) MFE/MAE excursion stats, Target Accuracy Ladder, and Premium Range suggestions."""
        today_ist = datetime.now(IST).strftime("%Y-%m-%d")
        target_date = trade_date or today_ist
        use_all = str(scope or "day").lower() == "all"

        with self._lock:
            mode = source_mode or self._source_mode_key()
            api = self._api if self.data_source == "fyers" else None
            target_pts = self.target_pts
            sl_pts = self.sl_pts
            lots = self.lots
            lot_size = self.lot_size
            fee_per_trade = self.fee_per_trade
            tf = self.timeframe
            tf_minutes = VALID_TIMEFRAMES.get(tf, 1)
            live_candles_map: dict[str, list[Candle]] = {}
            for side in ("CE", "PE"):
                ch = self.option_charts[side]
                if ch.symbol and ch.candles:
                    live_candles_map[ch.symbol] = list(ch.candles)

        trades = (
            self.journal.get_all_trades(mode)
            if use_all
            else self.journal.get_trades_for_date(target_date, mode)
        )

        # Fetch/reuse cached candles for every (symbol, trade_date, timeframe) needed
        now_ts = time.time()
        candles_by_key: dict[tuple[str, str, str], list[Candle]] = {}
        keys_needed = sorted(
            {
                (str(t["symbol"]), str(t["trade_date"]), str(t.get("timeframe") or tf))
                for t in trades
                if t.get("symbol") and t.get("trade_date")
            }
        )
        for sym, t_date, t_tf in keys_needed:
            if t_date == today_ist and t_tf == tf and sym in live_candles_map:
                candles_by_key[(sym, t_date, t_tf)] = live_candles_map[sym]
                continue
            cached = self._candle_cache.get((sym, t_date, t_tf))
            ttl = 30.0 if t_date == today_ist else 600.0
            if cached and (now_ts - cached[0]) <= ttl:
                candles_by_key[(sym, t_date, t_tf)] = cached[1]
                continue
            if api is not None:
                fetched = self._fetch_candles_for_date_sync(api, sym, t_date, t_tf)
                if fetched:
                    self._candle_cache[(sym, t_date, t_tf)] = (time.time(), fetched)
                    candles_by_key[(sym, t_date, t_tf)] = fetched
                    continue
            if cached:
                candles_by_key[(sym, t_date, t_tf)] = cached[1]

        candles_by_trade_id: dict[int, list[Candle]] = {}
        for t in trades:
            key = (str(t.get("symbol") or ""), str(t.get("trade_date") or ""), str(t.get("timeframe") or tf))
            if key in candles_by_key:
                candles_by_trade_id[int(t["id"])] = candles_by_key[key]

        report = build_day_end_analytics(
            trades,
            candles_by_trade_id,
            target_pts=target_pts,
            sl_pts=sl_pts,
            lots=lots,
            lot_size=lot_size,
            fee_per_trade=fee_per_trade,
            timeframe_minutes=tf_minutes,
        )
        return {
            "scope": "all" if use_all else "day",
            "date": target_date,
            "source_mode": mode,
            "settings": {
                "target_pts": target_pts,
                "sl_pts": sl_pts,
                "lots": lots,
                "lot_size": lot_size,
                "fee_per_trade": fee_per_trade,
            },
            **report,
        }

    def update_settings(
        self,
        *,
        timeframe: str | None = None,
        expiry: str | None = None,
        data_source: str | None = None,
        ce_strike: int | None = None,
        pe_strike: int | None = None,
        buffer_pts: float | None = None,
        target_pts: float | None = None,
        sl_pts: float | None = None,
        lots: int | None = None,
        fee_per_trade: float | None = None,
        cutoff_time: str | None = None,
        auto_paper_trade: bool | None = None,
        daily_lock_enabled: bool | None = None,
        daily_profit_target: float | None = None,
        daily_loss_limit: float | None = None,
        signal_cooldown_mins: int | None = None,
        min_premium: float | None = None,
        max_premium: float | None = None,
        recalc_date: str | None = None,
    ) -> dict[str, Any]:
        need_candles = False
        need_chain = False
        need_option_sync = False
        need_journal_recalc = False
        changed_sides: list[SideKey] = []

        with self._lock:
            if timeframe is not None and timeframe in VALID_TIMEFRAMES and timeframe != self.timeframe:
                self.timeframe = timeframe
                need_candles = True
            if expiry is not None and expiry != self.selected_expiry:
                self.selected_expiry = expiry
                self.option_charts["CE"].reset()
                self.option_charts["PE"].reset()
                need_chain = True
            if ce_strike is not None:
                self.manual_strikes["CE"] = None if ce_strike <= 0 else int(ce_strike)
                need_option_sync = True
            if pe_strike is not None:
                self.manual_strikes["PE"] = None if pe_strike <= 0 else int(pe_strike)
                need_option_sync = True
            if buffer_pts is not None and buffer_pts >= 0:
                self.buffer_pts = round(float(buffer_pts), 2)
            if target_pts is not None and target_pts > 0:
                self.target_pts = round(float(target_pts), 2)
                need_journal_recalc = True
            if sl_pts is not None and sl_pts > 0:
                self.sl_pts = round(float(sl_pts), 2)
                need_journal_recalc = True
            if lots is not None and lots >= 1:
                self.lots = int(lots)
                need_journal_recalc = True
            if fee_per_trade is not None and fee_per_trade >= 0:
                self.fee_per_trade = round(float(fee_per_trade), 2)
                need_journal_recalc = True
            if cutoff_time is not None:
                self.cutoff_time = normalize_hhmm(cutoff_time, self.cutoff_time)
            if auto_paper_trade is not None:
                self.auto_paper_trade = bool(auto_paper_trade)
            if daily_lock_enabled is not None:
                self.daily_lock_enabled = bool(daily_lock_enabled)
            if daily_profit_target is not None and daily_profit_target >= 0:
                self.daily_profit_target = round(float(daily_profit_target), 2)
            if daily_loss_limit is not None and daily_loss_limit >= 0:
                self.daily_loss_limit = round(float(daily_loss_limit), 2)
            if signal_cooldown_mins is not None and signal_cooldown_mins >= 0:
                self.signal_cooldown_mins = int(signal_cooldown_mins)
            if min_premium is not None or max_premium is not None:
                cand_min = round(float(min_premium), 2) if min_premium is not None else self.min_premium
                cand_max = round(float(max_premium), 2) if max_premium is not None else self.max_premium
                if cand_min >= 1.0 and cand_max > cand_min:
                    if cand_min != self.min_premium or cand_max != self.max_premium:
                        self.min_premium = cand_min
                        self.max_premium = cand_max
                        need_option_sync = True
                        for side in ("CE", "PE"):
                            pending = self.option_charts[side].pending_setup
                            if pending is not None:
                                trig = float(pending["trigger_price"])
                                if not (self.min_premium <= trig <= self.max_premium):
                                    self.option_charts[side].pending_setup = None
            if self.daily_lock_enabled and self._get_today_lock_state_locked().get("locked"):
                self.option_charts["CE"].pending_setup = None
                self.option_charts["PE"].pending_setup = None
            if self._get_cooldown_status_locked()["active"]:
                self.option_charts["CE"].pending_setup = None
                self.option_charts["PE"].pending_setup = None
            self._save_persisted_settings_locked()

            for side in ("CE", "PE"):
                pending = self.option_charts[side].pending_setup
                if pending is not None:
                    trig = float(pending["trigger_price"])
                    pending["target_price"] = round(trig + self.target_pts, 2)
                    pending["sl_price"] = round(trig - self.sl_pts, 2)

            if data_source in ("fyers", "demo") and data_source != self.data_source:
                self.data_source = data_source
                self.manual_strikes = {"CE": None, "PE": None}
                self.option_charts["CE"].reset()
                self.option_charts["PE"].reset()
                if data_source == "demo":
                    self._seed_demo_data()
                else:
                    need_chain = True
                    need_candles = True

            if need_option_sync and self.data_source == "fyers" and not need_chain:
                changed_sides = self._sync_option_charts_locked()

            self._recompute_chart_analysis_locked("CE")
            self._recompute_chart_analysis_locked("PE")

        if self.data_source == "demo":
            if need_candles or need_chain or need_option_sync:
                self._seed_demo_data()
        else:
            if need_chain:
                self.refresh_option_chain()
            elif changed_sides:
                self.refresh_candles(tuple(changed_sides))
            if need_candles:
                self.refresh_candles()

        if need_journal_recalc:
            today_ist = datetime.now(IST).strftime("%Y-%m-%d")
            self.recalculate_trades_for_date(today_ist)
            if recalc_date and recalc_date != today_ist:
                self.recalculate_trades_for_date(recalc_date)

        self._emit_update("snapshot")
        return self.snapshot()

    def sync_fyers_token(self) -> dict[str, Any]:
        with self._lock:
            self.data_source = "fyers"
        ok = self._connect_and_seed()
        return {"ok": ok, "state": self.snapshot()}

    def get_login_url(self) -> dict[str, Any]:
        creds = load_fyers_credentials(self.local_env, self.fallback_envs)
        if not all(creds.get(k) for k in ("FYERS_CLIENT_ID", "FYERS_SECRET_ID", "FYERS_REDIRECT_URI")):
            return {"ok": False, "error": "Missing FYERS_CLIENT_ID / FYERS_SECRET_ID / FYERS_REDIRECT_URI in .env"}

        from fyers_apiv3 import fyersModel

        state = secrets.token_urlsafe(16)
        session = fyersModel.SessionModel(
            client_id=creds["FYERS_CLIENT_ID"],
            secret_key=creds["FYERS_SECRET_ID"],
            redirect_uri=creds["FYERS_REDIRECT_URI"],
            response_type="code",
            grant_type="authorization_code",
            state=state,
        )
        return {"ok": True, "url": session.generate_authcode()}

    def exchange_auth_code(self, raw_input: str) -> dict[str, Any]:
        auth_code = _extract_auth_code(raw_input)
        if not auth_code:
            return {"ok": False, "error": "Please paste the redirect URL or auth_code."}

        creds = load_fyers_credentials(self.local_env, self.fallback_envs)
        if not all(creds.get(k) for k in ("FYERS_CLIENT_ID", "FYERS_SECRET_ID")):
            return {"ok": False, "error": "Missing Fyers API keys in .env"}

        app_id_hash = hashlib.sha256(
            f"{creds['FYERS_CLIENT_ID']}:{creds['FYERS_SECRET_ID']}".encode("utf-8")
        ).hexdigest()
        payload = json.dumps(
            {"grant_type": "authorization_code", "appIdHash": app_id_hash, "code": auth_code}
        ).encode("utf-8")

        req = Request(
            FYERS_TOKEN_URL,
            data=payload,
            headers={"Content-Type": "application/json", "User-Agent": FYERS_HTTP_USER_AGENT},
            method="POST",
        )
        try:
            with urlopen(req, timeout=12) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            return {"ok": False, "error": f"Token exchange failed: {exc}"}

        token = body.get("access_token")
        if not token:
            return {"ok": False, "error": str(body.get("message") or body)}

        save_local_fyers_token(self.local_env, token)
        with self._lock:
            self.data_source = "fyers"
        ok = self._connect_and_seed()
        return {"ok": ok, "state": self.snapshot()}

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            source_mode = self._source_mode_key()
            now_hhmm = datetime.now(IST).strftime("%H:%M")
            ce_active = self.journal.get_open_trade_for_side("CE", source_mode)
            pe_active = self.journal.get_open_trade_for_side("PE", source_mode)

            daily_report = self.journal.get_daily_report(
                source_mode=source_mode,
                daily_lock_enabled=self.daily_lock_enabled,
                daily_profit_target=self.daily_profit_target,
                daily_loss_limit=self.daily_loss_limit,
            )
            weekly_report = self.journal.get_weekly_report(
                source_mode=source_mode,
                daily_lock_enabled=self.daily_lock_enabled,
                daily_profit_target=self.daily_profit_target,
                daily_loss_limit=self.daily_loss_limit,
            )
            monthly_report = self.journal.get_monthly_report(
                source_mode=source_mode,
                daily_lock_enabled=self.daily_lock_enabled,
                daily_profit_target=self.daily_profit_target,
                daily_loss_limit=self.daily_loss_limit,
            )

            return {
                "type": "snapshot",
                "data_source": self.data_source,
                "source_mode": source_mode,
                "fyers_connected": self.fyers_connected,
                "login_required": self.login_required,
                "status_message": self.status_message,
                "timeframe": self.timeframe,
                "selected_expiry": self.selected_expiry,
                "active_expiry_label": self.active_expiry_label,
                "expiries": list(self.expiries),
                "spot_price": self.spot_price,
                "spot_change": self.spot_change,
                "spot_change_pct": self.spot_change_pct,
                "last_tick_at": self.last_tick_at,
                "last_chain_at": self.last_chain_at,
                "settings": {
                    "min_premium": self.min_premium,
                    "max_premium": self.max_premium,
                    "buffer_pts": self.buffer_pts,
                    "target_pts": self.target_pts,
                    "sl_pts": self.sl_pts,
                    "lots": self.lots,
                    "lot_size": self.lot_size,
                    "qty": self.lots * self.lot_size,
                    "fee_per_trade": self.fee_per_trade,
                    "start_time": self.start_time,
                    "cutoff_time": self.cutoff_time,
                    "auto_paper_trade": self.auto_paper_trade,
                    "daily_lock_enabled": self.daily_lock_enabled,
                    "daily_profit_target": self.daily_profit_target,
                    "daily_loss_limit": self.daily_loss_limit,
                    "daily_lock": daily_report["daily_lock"],
                    "signal_cooldown_mins": self.signal_cooldown_mins,
                    "cooldown": self._get_cooldown_status_locked(),
                    "now_ist_hhmm": now_hhmm,
                    "entry_window_open": is_within_entry_window(now_hhmm, self.start_time, self.cutoff_time),
                },
                "option_chain": [asdict(r) for r in self.option_chain],
                "option_charts": {
                    "CE": self.option_charts["CE"].to_dict(ce_active, self.min_premium, self.max_premium),
                    "PE": self.option_charts["PE"].to_dict(pe_active, self.min_premium, self.max_premium),
                },
                "journal": {
                    "daily": daily_report,
                    "weekly": weekly_report,
                    "monthly": monthly_report,
                },
            }

    def tick_payload(self) -> dict[str, Any]:
        with self._lock:
            source_mode = self._source_mode_key()
            now_hhmm = datetime.now(IST).strftime("%H:%M")
            ce_active = self.journal.get_open_trade_for_side("CE", source_mode)
            pe_active = self.journal.get_open_trade_for_side("PE", source_mode)
            return {
                "type": "tick",
                "spot_price": self.spot_price,
                "spot_change": self.spot_change,
                "spot_change_pct": self.spot_change_pct,
                "last_tick_at": self.last_tick_at,
                "fyers_connected": self.fyers_connected,
                "now_ist_hhmm": now_hhmm,
                "entry_window_open": is_within_entry_window(now_hhmm, self.start_time, self.cutoff_time),
                "cooldown": self._get_cooldown_status_locked(),
                "option_ticks": {
                    "CE": self.option_charts["CE"].tick_dict(ce_active, self.min_premium, self.max_premium),
                    "PE": self.option_charts["PE"].tick_dict(pe_active, self.min_premium, self.max_premium),
                },
            }

    def _emit_trade_event(self, evt: dict[str, Any]) -> None:
        if self.on_update is None:
            return
        try:
            self.on_update({"type": "trade_event", **evt})
        except Exception:
            pass

    def _emit_update(self, kind: str) -> None:
        if self.on_update is None:
            return
        try:
            if kind == "tick":
                self.on_update(self.tick_payload())
            else:
                self.on_update(self.snapshot())
        except Exception:
            pass
