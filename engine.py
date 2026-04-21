"""
Backtest Engine v2 — ATHENA v8
Runs the FULL signal pipeline on every historical bar.
Real Binance data. Tracks regime performance, P&L, pipeline breakdown.
"""
import asyncio
import httpx
import numpy as np
from dataclasses import dataclass, field
from typing import AsyncGenerator
from datetime import datetime

from engine.grs import compute_returns, Signal, Regime
from engine.pipeline import run_pipeline, SafetyConfig
from engine.rl2 import RL2State

BINANCE_BASE = "https://api.binance.com"
FEE_TAKER = 0.001
FEE_MAKER = 0.0002
SLIPPAGE_BASE = 0.0004
SLIPPAGE_VOL = 0.0008

@dataclass
class BTTrade:
    bar: int
    time: str
    side: str
    entry: float
    exit: float
    qty: float
    size: float
    pnl: float
    pnl_pct: float
    regime: str
    pipeline_signal: str
    grs_signal: str
    nnfx_score: int
    reason: str

@dataclass
class RegimeStats:
    trades: int = 0
    wins: int = 0
    total_pnl: float = 0.0
    avg_conf: float = 0.0

    @property
    def win_rate(self) -> float:
        return (self.wins / self.trades * 100) if self.trades else 0.0

    @property
    def avg_pnl(self) -> float:
        return (self.total_pnl / self.trades) if self.trades else 0.0

@dataclass
class BacktestResult:
    symbol: str
    period: str
    interval: str
    total_bars: int
    start_capital: float
    final_equity: float
    equity_curve: list[float]
    trades: list[BTTrade]
    regime_stats: dict[str, RegimeStats]
    signal_stats: dict[str, dict]
    pipeline_stats: dict[str, int]

    @property
    def total_return_pct(self) -> float:
        return (self.final_equity - self.start_capital) / self.start_capital * 100

    @property
    def total_trades(self) -> int:
        return len(self.trades)

    @property
    def wins(self) -> int:
        return sum(1 for t in self.trades if t.pnl > 0)

    @property
    def win_rate(self) -> float:
        return (self.wins / self.total_trades * 100) if self.total_trades else 0.0

    @property
    def max_drawdown(self) -> float:
        if len(self.equity_curve) < 2:
            return 0.0
        peak = self.equity_curve[0]
        max_dd = 0.0
        for v in self.equity_curve:
            peak = max(peak, v)
            max_dd = max(max_dd, (peak - v) / peak * 100)
        return round(max_dd, 2)

    @property
    def sharpe_ratio(self) -> float:
        if len(self.equity_curve) < 10:
            return 0.0
        rets = [(self.equity_curve[i] - self.equity_curve[i-1]) / self.equity_curve[i-1]
                for i in range(1, len(self.equity_curve))]
        if not rets:
            return 0.0
        mean = np.mean(rets)
        std = np.std(rets)
        return round((mean / std) * np.sqrt(252), 2) if std > 0 else 0.0

    @property
    def grade(self) -> str:
        r = self.total_return_pct
        wr = self.win_rate
        dd = self.max_drawdown
        sh = self.sharpe_ratio
        score = 0
        if r > 50: score += 3
        elif r > 20: score += 2
        elif r > 5: score += 1
        elif r > 0: score += 0
        else: score -= 2
        if wr > 65: score += 3
        elif wr > 55: score += 2
        elif wr > 45: score += 1
        if dd < 5: score += 2
        elif dd < 15: score += 1
        elif dd > 30: score -= 2
        if sh > 2: score += 2
        elif sh > 1: score += 1
        grades = {range(8, 100): "S", range(6, 8): "A", range(4, 6): "B",
                  range(2, 4): "C", range(0, 2): "D", range(-100, 0): "F"}
        for r_range, g in grades.items():
            if score in r_range:
                return g
        return "F"

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "period": self.period,
            "interval": self.interval,
            "total_bars": self.total_bars,
            "start_capital": self.start_capital,
            "final_equity": round(self.final_equity, 2),
            "total_return_pct": round(self.total_return_pct, 2),
            "total_trades": self.total_trades,
            "wins": self.wins,
            "win_rate": round(self.win_rate, 1),
            "max_drawdown": self.max_drawdown,
            "sharpe_ratio": self.sharpe_ratio,
            "grade": self.grade,
            "equity_curve": [round(v, 2) for v in self.equity_curve],
            "trades": [
                {
                    "bar": t.bar, "time": t.time, "side": t.side,
                    "entry": round(t.entry, 2), "exit": round(t.exit, 2),
                    "pnl": round(t.pnl, 2), "pnl_pct": round(t.pnl_pct, 2),
                    "regime": t.regime, "pipeline_signal": t.pipeline_signal,
                    "grs_signal": t.grs_signal, "nnfx_score": t.nnfx_score,
                    "reason": t.reason,
                }
                for t in self.trades[-100:]  # Last 100 trades
            ],
            "regime_stats": {
                regime: {
                    "trades": s.trades, "wins": s.wins,
                    "win_rate": round(s.win_rate, 1),
                    "total_pnl": round(s.total_pnl, 2),
                    "avg_pnl": round(s.avg_pnl, 2),
                }
                for regime, s in self.regime_stats.items()
            },
            "pipeline_stats": self.pipeline_stats,
            "insights": self._generate_insights(),
        }

    def _generate_insights(self) -> list[str]:
        insights = []
        if self.win_rate > 60:
            insights.append(f"✓ Strong win rate {self.win_rate:.1f}% — system has edge in this period")
        elif self.win_rate < 45:
            insights.append(f"⚠ Low win rate {self.win_rate:.1f}% — market not trending enough for GRS")

        best_regime = max(self.regime_stats.items(), key=lambda x: x[1].win_rate, default=None)
        if best_regime and best_regime[1].trades > 3:
            insights.append(f"✓ Best regime: {best_regime[0]} ({best_regime[1].win_rate:.1f}% WR, {best_regime[1].trades} trades)")

        worst_regime = min(self.regime_stats.items(), key=lambda x: x[1].win_rate, default=None)
        if worst_regime and worst_regime[1].trades > 3:
            insights.append(f"⚠ Worst regime: {worst_regime[0]} ({worst_regime[1].win_rate:.1f}% WR) — reduce size here")

        if self.max_drawdown > 20:
            insights.append(f"⚠ Max drawdown {self.max_drawdown:.1f}% — tighten stop loss or reduce position size")
        elif self.max_drawdown < 10:
            insights.append(f"✓ Controlled drawdown {self.max_drawdown:.1f}% — risk management working")

        if self.sharpe_ratio > 1.5:
            insights.append(f"✓ Sharpe {self.sharpe_ratio:.2f} — excellent risk-adjusted returns")
        elif self.sharpe_ratio < 0:
            insights.append(f"✗ Negative Sharpe — returns don't compensate for risk in this period")

        nnfx_block = self.pipeline_stats.get("NNFX_GATE", 0)
        total = self.pipeline_stats.get("total", 1)
        if nnfx_block / total > 0.3:
            insights.append(f"ℹ NNFX blocked {nnfx_block} signals ({nnfx_block/total*100:.0f}%) — quality filter active")

        return insights

# ── FETCH KLINES ─────────────────────────────────────
async def fetch_klines(symbol: str, interval: str, limit: int) -> list[dict]:
    url = f"{BINANCE_BASE}/api/v3/klines"
    params = {"symbol": symbol, "interval": interval, "limit": limit}
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(url, params=params)
        resp.raise_for_status()
        data = resp.json()
    return [
        {
            "open_time": d[0],
            "open": float(d[1]),
            "high": float(d[2]),
            "low": float(d[3]),
            "close": float(d[4]),
            "volume": float(d[5]),
            "close_time": d[6],
        }
        for d in data
    ]

# ── MAIN BACKTEST ─────────────────────────────────────
async def run_backtest(
    symbol: str,
    period: str,
    start_capital: float = 1000.0,
    safety_cfg: Optional[SafetyConfig] = None,
    progress_callback=None,
) -> BacktestResult:
    """
    Full pipeline backtest on historical data.
    Every bar runs through: GRS→Galaxy→NNFX→Safety→Exec→RL²
    """
    from engine.pipeline import run_pipeline, SafetyConfig

    if safety_cfg is None:
        safety_cfg = SafetyConfig(
            max_pos_usd=start_capital * 0.05,
            daily_loss_limit=start_capital * 0.10,
        )

    period_cfg = {
        "1d": ("1m",  1440),
        "1w": ("15m",  672),
        "1M": ("1h",   720),
        "3M": ("4h",   540),
    }
    interval, limit = period_cfg.get(period, ("15m", 672))

    # Fetch real data
    klines = await fetch_klines(symbol, interval, limit)
    closes = [k["close"] for k in klines]
    times  = [datetime.fromtimestamp(k["open_time"] / 1000).strftime("%m/%d %H:%M") for k in klines]

    # State
    cash = start_capital
    holdings = 0.0
    open_trade = None
    equity_curve = [start_capital]
    trades: list[BTTrade] = []
    rl = RL2State()
    pipeline_stats: dict[str, int] = {"total": 0}
    regime_stats: dict[str, RegimeStats] = {r: RegimeStats() for r in ["CALM","VOLATILE","CHAOTIC"]}
    signal_stats: dict[str, dict] = {}
    daily_loss = 0.0

    warmup = 30  # Need at least 30 bars for signal
    total_bars = len(closes) - warmup

    for i in range(warmup, len(closes)):
        price = closes[i]
        rets = compute_returns(closes[max(0, i - 80):i + 1])
        if len(rets) < 5:
            continue

        # Run full pipeline
        result = await run_pipeline(
            returns=rets,
            price=price,
            rl_state=rl,
            safety_cfg=safety_cfg,
            current_drawdown=_calc_dd(equity_curve),
            daily_loss=daily_loss,
            open_trade_count=1 if open_trade else 0,
            killed=False,
        )

        pipeline_stats["total"] = pipeline_stats.get("total", 0) + 1
        for step in result.steps:
            if not step.passed or step.override:
                key = step.layer.replace("·", "_")
                pipeline_stats[key] = pipeline_stats.get(key, 0) + 1

        # Track by regime
        rs = regime_stats[result.regime.value]

        # Execute trade simulation
        signal = result.final_signal
        slippage = SLIPPAGE_VOL if result.volatility > 0.02 else SLIPPAGE_BASE

        if signal == Signal.ACT and not open_trade and cash > safety_cfg.max_pos_usd:
            entry = price * (1 + slippage)
            size = min(safety_cfg.max_pos_usd, cash * 0.05)
            qty = size / entry
            fee = size * FEE_TAKER
            cash -= size + fee
            holdings = qty
            open_trade = {
                "entry": entry, "qty": qty, "size": size, "fee": fee,
                "bar": i, "time": times[i],
                "regime": result.regime.value,
                "grs": result.grs_signal.value,
                "nnfx": result.nnfx_score,
                "reason": result.reason,
            }

        elif signal in (Signal.SELL, Signal.PRESERVE) and open_trade:
            exit_p = price * (1 - slippage)
            gross = open_trade["qty"] * exit_p
            exit_fee = gross * FEE_TAKER
            pnl = gross - exit_fee - open_trade["size"] - open_trade["fee"]
            cash += gross - exit_fee
            holdings = 0.0
            pnl_pct = pnl / open_trade["size"] * 100

            trade = BTTrade(
                bar=i, time=times[i], side="LONG",
                entry=open_trade["entry"], exit=exit_p,
                qty=open_trade["qty"], size=open_trade["size"],
                pnl=pnl, pnl_pct=pnl_pct,
                regime=open_trade["regime"],
                pipeline_signal=signal.value,
                grs_signal=open_trade["grs"],
                nnfx_score=open_trade["nnfx"],
                reason=open_trade["reason"],
            )
            trades.append(trade)
            rs.trades += 1
            if pnl > 0: rs.wins += 1
            rs.total_pnl += pnl
            if pnl < 0: daily_loss += abs(pnl)
            open_trade = None

        equity = cash + holdings * price
        equity_curve.append(equity)

        if progress_callback:
            pct = int((i - warmup) / total_bars * 100)
            await progress_callback(pct, result.final_signal.value, price)

    # Close any open trade at last price
    if open_trade:
        price = closes[-1]
        exit_p = price * (1 - SLIPPAGE_BASE)
        gross = open_trade["qty"] * exit_p
        exit_fee = gross * FEE_TAKER
        pnl = gross - exit_fee - open_trade["size"] - open_trade["fee"]
        cash += gross - exit_fee
        pnl_pct = pnl / open_trade["size"] * 100
        trades.append(BTTrade(
            bar=len(closes)-1, time=times[-1], side="LONG",
            entry=open_trade["entry"], exit=exit_p,
            qty=open_trade["qty"], size=open_trade["size"],
            pnl=pnl, pnl_pct=pnl_pct,
            regime=open_trade["regime"],
            pipeline_signal="FORCED_CLOSE",
            grs_signal=open_trade["grs"],
            nnfx_score=open_trade["nnfx"],
            reason="END_OF_PERIOD",
        ))

    final_equity = cash + holdings * (closes[-1] if closes else 0)

    return BacktestResult(
        symbol=symbol, period=period, interval=interval,
        total_bars=total_bars,
        start_capital=start_capital,
        final_equity=final_equity,
        equity_curve=equity_curve,
        trades=trades,
        regime_stats=regime_stats,
        signal_stats=signal_stats,
        pipeline_stats=pipeline_stats,
    )

def _calc_dd(equity_curve: list[float]) -> float:
    if len(equity_curve) < 2:
        return 0.0
    peak = equity_curve[0]
    max_dd = 0.0
    for v in equity_curve:
        peak = max(peak, v)
        max_dd = max(max_dd, (peak - v) / peak * 100)
    return max_dd

from typing import Optional
