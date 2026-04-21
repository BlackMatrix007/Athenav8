from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from typing import Optional

from models.models import get_db, Signal as SignalModel, User, AgentMemory
from api.auth import get_current_user
from engine.pipeline import run_pipeline, SafetyConfig
from engine.grs import compute_returns
from engine.rl2 import RL2State
from broker.binance import fetch_klines_public
from config import settings

router = APIRouter(prefix="/signals", tags=["signals"])

# ── GET LATEST SIGNAL ────────────────────────────────
@router.get("/latest")
async def get_latest_signal(
    symbol: str = "BTCUSDT",
    timeframe: str = "5m",
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(SignalModel)
        .where(SignalModel.symbol == symbol)
        .order_by(desc(SignalModel.created_at))
        .limit(1)
    )
    signal = result.scalar_one_or_none()
    if not signal:
        raise HTTPException(status_code=404, detail="No signals yet — activate the system")

    return {
        "signal": signal.signal.value,
        "confidence": signal.confidence,
        "regime": signal.regime.value,
        "volatility": signal.volatility,
        "price": signal.price,
        "grs_signal": signal.grs_signal,
        "galaxy_signal": signal.galaxy_signal,
        "claude_signal": signal.claude_signal,
        "nnfx_score": signal.nnfx_score,
        "rl_generation": signal.rl_generation,
        "rl_win_rate": signal.rl_win_rate,
        "pipeline_log": signal.pipeline_log,
        "created_at": signal.created_at.isoformat(),
    }

# ── GET SIGNAL HISTORY ───────────────────────────────
@router.get("/history")
async def get_signal_history(
    symbol: str = "BTCUSDT",
    limit: int = Query(50, le=500),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(SignalModel)
        .where(SignalModel.symbol == symbol)
        .order_by(desc(SignalModel.created_at))
        .limit(limit)
    )
    signals = result.scalars().all()
    return [
        {
            "signal": s.signal.value,
            "confidence": s.confidence,
            "regime": s.regime.value,
            "price": s.price,
            "nnfx_score": s.nnfx_score,
            "created_at": s.created_at.isoformat(),
        }
        for s in signals
    ]

# ── GENERATE SIGNAL NOW (on-demand) ──────────────────
@router.post("/generate")
async def generate_signal(
    symbol: str = "BTCUSDT",
    timeframe: str = "5m",
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    # Fetch market data
    try:
        prices = await fetch_klines_public(symbol, timeframe, limit=80)
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Market data unavailable: {e}")

    returns = compute_returns(prices)
    if len(returns) < 10:
        raise HTTPException(status_code=422, detail="Insufficient price data")

    # Load user's RL² state
    mem_result = await db.execute(
        select(AgentMemory).where(AgentMemory.user_id == user.id)
    )
    mem = mem_result.scalar_one_or_none()
    rl = RL2State.from_dict(mem.rl_q_table or {}) if mem else RL2State()

    # Run pipeline
    result = await run_pipeline(
        returns=returns,
        price=prices[-1],
        rl_state=rl,
        safety_cfg=SafetyConfig(),
    )

    # Store signal
    signal_row = SignalModel(
        symbol=symbol, timeframe=timeframe,
        signal=result.final_signal,
        confidence=result.confidence,
        regime=result.regime,
        volatility=result.volatility,
        mean_return=returns[-1] if returns else 0.0,
        price=result.price,
        grs_signal=result.grs_signal.value,
        galaxy_signal=result.galaxy_signal.value,
        claude_signal=result.claude_signal.value if result.claude_signal else None,
        nnfx_score=result.nnfx_score,
        pipeline_log=result.to_dict(),
        rl_generation=result.rl_gen,
        rl_win_rate=result.rl_wr,
    )
    db.add(signal_row)

    # Update memory
    if mem:
        mem.rl_gen = rl.generation
        mem.rl_win_rate = rl.win_rate
        mem.rl_q_table = rl.q_table
        mem.stm_count = min(9999, mem.stm_count + 1)
    await db.commit()

    return result.to_dict()

# ── MULTI-ASSET ───────────────────────────────────────
@router.get("/multi-asset")
async def get_multi_asset(
    user: User = Depends(get_current_user),
):
    from broker.binance import fetch_multi_asset
    symbols = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"]
    try:
        tickers = await fetch_multi_asset(symbols)
    except Exception as e:
        raise HTTPException(status_code=503, detail=str(e))

    results = []
    for t in tickers:
        sym = t["symbol"]
        price = float(t["lastPrice"])
        pct = float(t["priceChangePercent"])
        # Quick signal from 24h change
        fake_ret = pct / 100 / 24
        from engine.grs import grs_signal
        sig = grs_signal([fake_ret * (0.8 + 0.4 * __import__("random").random()) for _ in range(25)])
        results.append({
            "symbol": sym,
            "price": price,
            "change_pct": pct,
            "signal": sig.signal.value,
            "confidence": sig.confidence,
            "regime": sig.regime.value,
        })
    return results
