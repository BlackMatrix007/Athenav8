"""
ATHENA v8 — FastAPI Application
Creator: LEE · wilsonmutiga338@gmail.com
"""
import asyncio
import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from config import settings
from models.models import Base, engine, get_db, Signal as SignalModel
from api.auth import router as auth_router, get_current_user
from api.signals import router as signals_router
from api.portfolio import router as portfolio_router
from api.backtest import router as backtest_router
from api.subscriptions import router as subscriptions_router

from engine.grs import compute_returns
from engine.pipeline import run_pipeline, SafetyConfig
from engine.rl2 import RL2State
from broker.binance import fetch_klines_public, fetch_multi_asset

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("athena.v8")

# ── WEBSOCKET MANAGER ─────────────────────────────────
class ConnectionManager:
    def __init__(self):
        self.active: list[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.append(ws)
        logger.info(f"WS connected. Total: {len(self.active)}")

    def disconnect(self, ws: WebSocket):
        self.active.remove(ws)
        logger.info(f"WS disconnected. Total: {len(self.active)}")

    async def broadcast(self, data: dict):
        if not self.active:
            return
        message = json.dumps(data)
        dead = []
        for ws in self.active:
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.active.remove(ws)

manager = ConnectionManager()
scheduler = AsyncIOScheduler()

# ── SIGNAL GENERATION TASK ────────────────────────────
SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"]
_shared_rl = RL2State()
_safety_cfg = SafetyConfig()
_last_signals: dict[str, dict] = {}

async def generate_and_broadcast():
    """Runs every 60 seconds. Fetches market data, runs pipeline, broadcasts to all WS clients."""
    for symbol in SYMBOLS:
        try:
            prices = await fetch_klines_public(symbol, "5m", limit=80)
            returns = compute_returns(prices)
            if len(returns) < 10:
                continue

            result = await run_pipeline(
                returns=returns,
                price=prices[-1],
                rl_state=_shared_rl,
                safety_cfg=_safety_cfg,
            )

            signal_data = {
                "type": "signal",
                "symbol": symbol,
                "signal": result.final_signal.value,
                "confidence": result.confidence,
                "regime": result.regime.value,
                "volatility": result.volatility,
                "price": result.price,
                "grs_signal": result.grs_signal.value,
                "galaxy_signal": result.galaxy_signal.value,
                "nnfx_score": result.nnfx_score,
                "rl_gen": result.rl_gen,
                "rl_wr": result.rl_wr,
                "best_skill": result.best_skill,
                "steps": [
                    {"layer": s.layer, "detail": s.detail, "passed": s.passed}
                    for s in result.steps
                ],
                "timestamp": datetime.utcnow().isoformat(),
            }
            _last_signals[symbol] = signal_data
            await manager.broadcast(signal_data)

            logger.info(f"Signal: {symbol} → {result.final_signal.value} ({result.confidence*100:.0f}%)")

        except Exception as e:
            logger.error(f"Signal generation error for {symbol}: {e}")

    # Broadcast multi-asset summary
    try:
        tickers = await fetch_multi_asset(SYMBOLS)
        await manager.broadcast({
            "type": "multi_asset",
            "data": [
                {
                    "symbol": t["symbol"],
                    "price": float(t["lastPrice"]),
                    "change_pct": float(t["priceChangePercent"]),
                }
                for t in tickers
            ],
            "timestamp": datetime.utcnow().isoformat(),
        })
    except Exception as e:
        logger.error(f"Multi-asset update error: {e}")

# ── LIFESPAN ──────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info(f"ATHENA v8 starting — Creator: {settings.CREATOR} · {settings.CREATOR_CONTACT}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database tables created/verified")

    scheduler.add_job(
        generate_and_broadcast,
        "interval",
        seconds=settings.SIGNAL_INTERVAL_SECONDS,
        id="signal_generator",
    )
    scheduler.start()
    logger.info(f"Signal scheduler started (every {settings.SIGNAL_INTERVAL_SECONDS}s)")

    # Run once on startup
    asyncio.create_task(generate_and_broadcast())

    yield

    # Shutdown
    scheduler.shutdown()
    logger.info("ATHENA v8 shutdown complete")

# ── APP ───────────────────────────────────────────────
app = FastAPI(
    title="ATHENA v8 API",
    version=settings.VERSION,
    description=f"Complete AI Trading Intelligence Platform · Creator: {settings.CREATOR}",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── ROUTES ────────────────────────────────────────────
app.include_router(auth_router)
app.include_router(signals_router)
app.include_router(portfolio_router)
app.include_router(backtest_router)
app.include_router(subscriptions_router)

@app.get("/")
async def root():
    return {
        "name": "ATHENA v8",
        "version": settings.VERSION,
        "creator": settings.CREATOR,
        "contact": settings.CREATOR_CONTACT,
        "status": "operational",
        "pipeline": "L1→L2→L3→MetaGalaxy→Claude→NNFX→Kill→Safety→Exec→L5→RL²→L6",
        "active_connections": len(manager.active),
        "timestamp": datetime.utcnow().isoformat(),
    }

@app.get("/health")
async def health():
    try:
        async with AsyncSession(engine) as session:
            await session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    return {
        "status": "healthy" if db_ok else "degraded",
        "database": "connected" if db_ok else "disconnected",
        "websocket_clients": len(manager.active),
        "scheduler": "running" if scheduler.running else "stopped",
    }

# ── WEBSOCKET ─────────────────────────────────────────
@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await manager.connect(ws)

    # Send current state immediately
    await ws.send_text(json.dumps({
        "type": "connected",
        "message": f"ATHENA v8 live feed · Creator: {settings.CREATOR}",
        "last_signals": _last_signals,
        "timestamp": datetime.utcnow().isoformat(),
    }))

    try:
        while True:
            data = await ws.receive_text()
            msg = json.loads(data)

            # Handle client messages
            if msg.get("type") == "ping":
                await ws.send_text(json.dumps({"type": "pong", "ts": datetime.utcnow().isoformat()}))
            elif msg.get("type") == "request_signal":
                symbol = msg.get("symbol", "BTCUSDT")
                if symbol in _last_signals:
                    await ws.send_text(json.dumps(_last_signals[symbol]))
                else:
                    await ws.send_text(json.dumps({"type": "error", "message": "No signal yet"}))

    except WebSocketDisconnect:
        manager.disconnect(ws)
    except Exception as e:
        logger.error(f"WS error: {e}")
        manager.disconnect(ws)
