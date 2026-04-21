from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from pydantic import BaseModel
import asyncio
import json

from models.models import get_db, User, BacktestResult as BacktestResultModel
from api.auth import get_current_user
from backtest.engine import run_backtest
from engine.pipeline import SafetyConfig

router = APIRouter(prefix="/backtest", tags=["backtest"])

class BacktestRequest(BaseModel):
    symbol: str = "BTCUSDT"
    period: str = "1w"
    start_capital: float = 1000.0
    max_pos_usd: float = 50.0
    daily_loss_limit: float = 100.0
    stop_loss_pct: float = 2.0

# ── RUN BACKTEST (SSE streaming progress) ────────────
@router.get("/run")
async def run_backtest_sse(
    symbol: str = "BTCUSDT",
    period: str = "1w",
    start_capital: float = 1000.0,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Streams backtest progress via Server-Sent Events.
    Frontend receives: progress%, current_signal, current_price, then final result.
    """
    async def event_stream():
        progress_updates = []

        async def on_progress(pct, signal, price):
            progress_updates.append(
                f"data: {json.dumps({'type':'progress','pct':pct,'signal':signal,'price':price})}\n\n"
            )

        # Send start event
        yield f"data: {json.dumps({'type':'start','symbol':symbol,'period':period})}\n\n"
        await asyncio.sleep(0.01)

        try:
            safety = SafetyConfig(
                max_pos_usd=start_capital * 0.05,
                daily_loss_limit=start_capital * 0.10,
            )
            result = await run_backtest(
                symbol=symbol,
                period=period,
                start_capital=start_capital,
                safety_cfg=safety,
                progress_callback=on_progress,
            )

            # Flush any buffered progress
            for update in progress_updates:
                yield update
                await asyncio.sleep(0.001)

            # Save to DB
            bt_row = BacktestResultModel(
                user_id=user.id,
                symbol=symbol, period=period, interval=result.interval,
                start_capital=start_capital, final_equity=result.final_equity,
                total_return_pct=result.total_return_pct,
                win_rate=result.win_rate, max_drawdown=result.max_drawdown,
                sharpe_ratio=result.sharpe_ratio, total_trades=result.total_trades,
                grade=result.grade,
                equity_curve=result.equity_curve[-200:],
                regime_stats={k: {"trades":v.trades,"wins":v.wins,"total_pnl":v.total_pnl} for k,v in result.regime_stats.items()},
                trades_log=result.to_dict()["trades"],
                pipeline_stats=result.pipeline_stats,
            )
            db.add(bt_row)
            await db.commit()

            # Send final result
            yield f"data: {json.dumps({'type':'result','data':result.to_dict()})}\n\n"

        except Exception as e:
            yield f"data: {json.dumps({'type':'error','message':str(e)})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        }
    )

# ── GET BACKTEST HISTORY ─────────────────────────────
@router.get("/history")
async def get_backtest_history(
    limit: int = 20,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(BacktestResultModel)
        .where(BacktestResultModel.user_id == user.id)
        .order_by(desc(BacktestResultModel.created_at))
        .limit(limit)
    )
    rows = result.scalars().all()
    return [
        {
            "id": r.id,
            "symbol": r.symbol,
            "period": r.period,
            "total_return_pct": r.total_return_pct,
            "win_rate": r.win_rate,
            "max_drawdown": r.max_drawdown,
            "sharpe_ratio": r.sharpe_ratio,
            "total_trades": r.total_trades,
            "grade": r.grade,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]

# ── GET SINGLE BACKTEST ──────────────────────────────
@router.get("/{bt_id}")
async def get_backtest(
    bt_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(BacktestResultModel)
        .where(BacktestResultModel.id == bt_id, BacktestResultModel.user_id == user.id)
    )
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Backtest not found")
    return {
        "id": row.id, "symbol": row.symbol, "period": row.period,
        "start_capital": row.start_capital, "final_equity": row.final_equity,
        "total_return_pct": row.total_return_pct, "win_rate": row.win_rate,
        "max_drawdown": row.max_drawdown, "sharpe_ratio": row.sharpe_ratio,
        "total_trades": row.total_trades, "grade": row.grade,
        "equity_curve": row.equity_curve,
        "regime_stats": row.regime_stats,
        "trades_log": row.trades_log,
        "pipeline_stats": row.pipeline_stats,
        "created_at": row.created_at.isoformat(),
    }
