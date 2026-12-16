"""FastAPI server for Hammer Option Scalp (port 8140)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.fyers_service import FyersHammerService
from app.paper_journal import PaperJournal
from app.strategy_engine import SideKey

PROJECT_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = PROJECT_DIR / "static"
DATA_DIR = PROJECT_DIR / "data"
LOCAL_ENV = PROJECT_DIR / ".env"

MY_ORDERBOOK_ROOT = Path(r"C:\Users\kingp\OneDrive\Desktop\my-orderbook")
FALLBACK_ENVS = [
    MY_ORDERBOOK_ROOT / "nifty-reversal-radar-NSC-Option" / ".env",
    MY_ORDERBOOK_ROOT / "stock-screener-pro-1.0" / ".env",
    MY_ORDERBOOK_ROOT / "my-orderbook" / ".env",
    MY_ORDERBOOK_ROOT / "algo-trader" / ".env",
]


class SettingsRequest(BaseModel):
    timeframe: str | None = None
    expiry: str | None = None
    data_source: str | None = None
    ce_strike: int | None = None
    pe_strike: int | None = None
    buffer_pts: float | None = None
    target_pts: float | None = None
    sl_pts: float | None = None
    lots: int | None = None
    fee_per_trade: float | None = None
    cutoff_time: str | None = None
    auto_paper_trade: bool | None = None
    daily_lock_enabled: bool | None = None
    daily_profit_target: float | None = None
    daily_loss_limit: float | None = None
    signal_cooldown_mins: int | None = None
    min_premium: float | None = None
    max_premium: float | None = None
    trade_date: str | None = None


class ExchangeRequest(BaseModel):
    auth_code_or_url: str


class ConnectionManager:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    def broadcast_from_thread(self, payload: dict[str, Any]) -> None:
        if self.loop is None or self.loop.is_closed():
            return
        asyncio.run_coroutine_threadsafe(self.broadcast(payload), self.loop)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self.clients):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


ws_manager = ConnectionManager()
journal = PaperJournal(DATA_DIR / "paper_trades.db")
service = FyersHammerService(
    local_env=LOCAL_ENV,
    fallback_envs=FALLBACK_ENVS,
    journal=journal,
    on_update=ws_manager.broadcast_from_thread,
    settings_file=DATA_DIR / "user_settings.json",
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ws_manager.set_loop(asyncio.get_running_loop())
    service.start()
    try:
        yield
    finally:
        service.stop()


app = FastAPI(title="Hammer Option Scalp", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/state")
async def get_state() -> dict[str, Any]:
    return service.snapshot()


@app.post("/api/settings")
async def update_settings(req: SettingsRequest) -> dict[str, Any]:
    return service.update_settings(
        timeframe=req.timeframe,
        expiry=req.expiry,
        data_source=req.data_source,
        ce_strike=req.ce_strike,
        pe_strike=req.pe_strike,
        buffer_pts=req.buffer_pts,
        target_pts=req.target_pts,
        sl_pts=req.sl_pts,
        lots=req.lots,
        fee_per_trade=req.fee_per_trade,
        cutoff_time=req.cutoff_time,
        auto_paper_trade=req.auto_paper_trade,
        daily_lock_enabled=req.daily_lock_enabled,
        daily_profit_target=req.daily_profit_target,
        daily_loss_limit=req.daily_loss_limit,
        signal_cooldown_mins=req.signal_cooldown_mins,
        min_premium=req.min_premium,
        max_premium=req.max_premium,
        recalc_date=req.trade_date,
    )


@app.post("/api/refresh")
async def refresh_now() -> dict[str, Any]:
    service.refresh_option_chain()
    service.refresh_candles()
    return service.snapshot()


@app.get("/api/journal/daily")
async def get_daily_journal(trade_date: str | None = None, source_mode: str = "LIVE") -> dict[str, Any]:
    if trade_date and service.journal is journal and source_mode == service._source_mode_key():
        service.recalculate_trades_for_date(trade_date=trade_date, source_mode=source_mode)
    return journal.get_daily_report(
        trade_date=trade_date,
        source_mode=source_mode,
        daily_lock_enabled=service.daily_lock_enabled,
        daily_profit_target=service.daily_profit_target,
        daily_loss_limit=service.daily_loss_limit,
    )


@app.get("/api/journal/weekly")
async def get_weekly_journal(source_mode: str = "LIVE") -> dict[str, Any]:
    return {
        "weeks": journal.get_weekly_report(
            source_mode=source_mode,
            daily_lock_enabled=service.daily_lock_enabled,
            daily_profit_target=service.daily_profit_target,
            daily_loss_limit=service.daily_loss_limit,
        )
    }


@app.get("/api/journal/monthly")
async def get_monthly_journal(source_mode: str = "LIVE") -> dict[str, Any]:
    return {
        "months": journal.get_monthly_report(
            source_mode=source_mode,
            daily_lock_enabled=service.daily_lock_enabled,
            daily_profit_target=service.daily_profit_target,
            daily_loss_limit=service.daily_loss_limit,
        )
    }


@app.get("/api/journal/analytics")
async def get_journal_analytics(
    trade_date: str | None = None,
    scope: str = "day",
    source_mode: str = "LIVE",
) -> dict[str, Any]:
    return service.get_day_end_analytics(
        trade_date=trade_date,
        scope=scope,
        source_mode=source_mode,
    )


@app.post("/api/journal/square-off/{trade_id}")
async def square_off_trade(trade_id: int) -> dict[str, Any]:
    return service.manual_square_off(trade_id)


@app.post("/api/journal/clear-demo")
async def clear_demo_trades() -> dict[str, Any]:
    deleted = journal.clear_trades("DEMO")
    return {"ok": True, "deleted": deleted, "state": service.snapshot()}


@app.post("/api/journal/sync-replay")
async def sync_replay_trades() -> dict[str, Any]:
    return service.sync_replay_to_journal()


@app.post("/api/demo/signal/{side}")
async def demo_trigger_signal(side: SideKey) -> dict[str, Any]:
    return service.trigger_demo_signal(side)


@app.post("/api/fyers/sync")
async def sync_fyers() -> dict[str, Any]:
    return service.sync_fyers_token()


@app.get("/api/fyers/login-url")
async def fyers_login_url() -> dict[str, Any]:
    return service.get_login_url()


@app.post("/api/fyers/exchange")
async def fyers_exchange(req: ExchangeRequest) -> dict[str, Any]:
    return service.exchange_auth_code(req.auth_code_or_url)


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws_manager.connect(ws)
    try:
        await ws.send_json(service.snapshot())
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)
    except Exception:
        ws_manager.disconnect(ws)
