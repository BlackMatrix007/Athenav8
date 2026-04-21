from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
import base64

from models.models import (
    get_db, User, Portfolio, Trade, UserAPIKeys,
    OrderSideEnum, BrokerModeEnum
)
from api.auth import get_current_user
from broker.binance import BinanceBroker, fetch_klines_public
from engine.grs import compute_returns
from engine.pipeline import run_pipeline, SafetyConfig
from engine.rl2 import RL2State
from config import settings

router = APIRouter(prefix="/portfolio", tags=["portfolio"])

# ── SCHEMAS ──────────────────────────────────────────
class OrderRequest(BaseModel):
    symbol: str = "BTCUSDT"
    side: OrderSideEnum
    size_usd: float
    signal_id: Optional[int] = None

class APIKeyRequest(BaseModel):
    binance_api_key: str
    binance_secret: str
    testnet: bool = True

class SafetyRequest(BaseModel):
    max_pos_usd: float = 50.0
    daily_loss_limit: float = 100.0
    stop_loss_pct: float = 2.0
    take_profit_pct: float = 4.0
    min_confidence: float = 0.65

# ── GET PORTFOLIO ────────────────────────────────────
@router.get("/")
async def get_portfolio(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Portfolio).where(Portfolio.user_id == user.id))
    port = result.scalar_one_or_none()
    if not port:
        raise HTTPException(status_code=404, detail="Portfolio not found")

    wins = port.wins
    losses = port.losses
    wr = wins / (wins + losses) * 100 if (wins + losses) > 0 else 0
    ret_pct = (port.equity - port.start_balance) / port.start_balance * 100

    return {
        "cash": port.cash,
        "equity": port.equity,
        "start_balance": port.start_balance,
        "total_profit": port.total_profit,
        "wins": wins,
        "losses": losses,
        "win_rate": round(wr, 1),
        "return_pct": round(ret_pct, 2),
        "daily_loss": port.daily_loss,
        "equity_curve": port.equity_curve[-200:] if port.equity_curve else [port.start_balance],
        "open_positions": port.open_positions or {},
        "broker_mode": port.broker_mode.value,
    }

# ── SAVE API KEYS (encrypted in production) ──────────
@router.post("/api-keys")
async def save_api_keys(
    req: APIKeyRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(UserAPIKeys).where(UserAPIKeys.user_id == user.id))
    keys = result.scalar_one_or_none()

    # In production: encrypt with a server-side key (Fernet/AES)
    # Here: base64 encode (use proper encryption in prod)
    enc_key = base64.b64encode(req.binance_api_key.encode()).decode()
    enc_sec = base64.b64encode(req.binance_secret.encode()).decode()

    if keys:
        keys.binance_api_key_enc = enc_key
        keys.binance_secret_enc = enc_sec
        keys.binance_testnet = req.testnet
        keys.updated_at = datetime.utcnow()
    else:
        keys = UserAPIKeys(
            user_id=user.id,
            binance_api_key_enc=enc_key,
            binance_secret_enc=enc_sec,
            binance_testnet=req.testnet,
        )
        db.add(keys)

    await db.commit()
    return {"message": "API keys saved", "testnet": req.testnet}

# ── PLACE ORDER ─────────────────────────────────────
@router.post("/order")
async def place_order(
    req: OrderRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Load keys
    keys_result = await db.execute(select(UserAPIKeys).where(UserAPIKeys.user_id == user.id))
    keys = keys_result.scalar_one_or_none()
    if not keys or not keys.binance_api_key_enc:
        raise HTTPException(status_code=400, detail="Binance API keys not configured")

    api_key = base64.b64decode(keys.binance_api_key_enc).decode()
    secret   = base64.b64decode(keys.binance_secret_enc).decode()

    # Get portfolio
    port_result = await db.execute(select(Portfolio).where(Portfolio.user_id == user.id))
    port = port_result.scalar_one_or_none()

    broker = BinanceBroker(api_key, secret, testnet=keys.binance_testnet)
    if not await broker.test_connection():
        raise HTTPException(status_code=503, detail="Cannot connect to Binance")

    price = await broker.get_price(req.symbol)
    qty = req.size_usd / price

    order = await broker.place_market_order(req.symbol, req.side.value, qty)

    # Record trade
    trade = Trade(
        user_id=user.id,
        symbol=req.symbol,
        side=req.side,
        entry_price=order.price,
        quantity=order.qty,
        size_usd=req.size_usd,
        fee=order.fee,
        broker_order_id=order.order_id,
        signal_id=req.signal_id,
        is_open=req.side == OrderSideEnum.BUY,
    )

    if req.side == OrderSideEnum.SELL and port:
        # Calculate PnL for closing trade
        open_trades_result = await db.execute(
            select(Trade).where(
                Trade.user_id == user.id,
                Trade.symbol == req.symbol,
                Trade.is_open == True
            )
        )
        open_trade = open_trades_result.scalar_one_or_none()
        if open_trade:
            gross = order.qty * order.price
            pnl = gross - order.fee - open_trade.size_usd - open_trade.fee
            trade.pnl = pnl
            trade.exit_price = order.price
            trade.closed_at = datetime.utcnow()
            trade.is_open = False
            open_trade.is_open = False
            open_trade.exit_price = order.price
            open_trade.pnl = pnl
            open_trade.closed_at = datetime.utcnow()
            if pnl > 0:
                port.wins += 1
                port.total_profit += pnl
            else:
                port.losses += 1
                port.daily_loss += abs(pnl)

    db.add(trade)

    if port:
        port.updated_at = datetime.utcnow()
        equity_curve = port.equity_curve or []
        equity_curve.append(round(port.equity, 2))
        port.equity_curve = equity_curve[-500:]

    await db.commit()
    return {
        "order_id": order.order_id,
        "symbol": order.symbol,
        "side": order.side,
        "qty": order.qty,
        "price": order.price,
        "fee": order.fee,
        "status": order.status,
    }

# ── TRADE HISTORY ────────────────────────────────────
@router.get("/trades")
async def get_trades(
    limit: int = 50,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Trade)
        .where(Trade.user_id == user.id)
        .order_by(desc(Trade.opened_at))
        .limit(limit)
    )
    trades = result.scalars().all()
    return [
        {
            "id": t.id,
            "symbol": t.symbol,
            "side": t.side.value,
            "entry_price": t.entry_price,
            "exit_price": t.exit_price,
            "qty": t.quantity,
            "size_usd": t.size_usd,
            "pnl": t.pnl,
            "fee": t.fee,
            "is_open": t.is_open,
            "regime": t.regime,
            "opened_at": t.opened_at.isoformat(),
            "closed_at": t.closed_at.isoformat() if t.closed_at else None,
        }
        for t in trades
    ]
