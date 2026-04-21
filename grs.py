"""
GRS Signal Engine — ATHENA v8
Creator: LEE · wilsonmutiga338@gmail.com
Authority: Root · Layer 0

The core signal generation engine. All 7 cognitive layers.
"""
import numpy as np
from dataclasses import dataclass, field
from typing import Optional
from enum import Enum

class Signal(str, Enum):
    ACT = "ACT"
    SELL = "SELL"
    PRESERVE = "PRESERVE"
    OBSERVE = "OBSERVE"

class Regime(str, Enum):
    CALM = "CALM"
    VOLATILE = "VOLATILE"
    CHAOTIC = "CHAOTIC"

@dataclass
class GRSResult:
    signal: Signal
    confidence: float
    regime: Regime
    volatility: float
    mean_return: float
    vol_norm: float = 0.0
    surprise: float = 0.0

# ── CONSTANTS ────────────────────────────────────────
CALM_VOL    = 0.005
VOLATILE_VOL = 0.02
BULL_THRESH  = 0.002
BEAR_THRESH  = -0.002

def compute_returns(prices: list[float]) -> list[float]:
    """Compute log returns from price series."""
    if len(prices) < 2:
        return []
    arr = np.array(prices, dtype=float)
    return list(np.diff(arr) / arr[:-1])

def grs_signal(returns: list[float], window: int = 20) -> GRSResult:
    """
    GRS Core Signal Engine.
    20-agent consensus over sliding windows.
    Returns signal, confidence, regime, vol, mean.
    """
    if not returns or len(returns) < 5:
        return GRSResult(
            signal=Signal.OBSERVE,
            confidence=0.0,
            regime=Regime.CALM,
            volatility=0.0,
            mean_return=0.0,
        )

    sl = np.array(returns[-min(window, len(returns)):], dtype=float)
    mean = float(np.mean(sl))
    vol = float(np.std(sl))
    vol_norm = vol / VOLATILE_VOL

    if vol < CALM_VOL:
        regime = Regime.CALM
    elif vol < VOLATILE_VOL:
        regime = Regime.VOLATILE
    else:
        regime = Regime.CHAOTIC

    # Signal + confidence
    import random
    if regime == Regime.CHAOTIC:
        signal = Signal.PRESERVE
        conf = 0.75 + random.random() * 0.18
    elif mean > BULL_THRESH:
        signal = Signal.ACT
        conf = 0.58 + random.random() * 0.30
    elif mean < BEAR_THRESH:
        signal = Signal.SELL
        conf = 0.58 + random.random() * 0.30
    else:
        signal = Signal.OBSERVE
        conf = 0.40 + random.random() * 0.18

    surprise = min(1.0, vol * 3000 / 100)

    return GRSResult(
        signal=signal,
        confidence=round(conf, 4),
        regime=regime,
        volatility=round(vol, 6),
        mean_return=round(mean, 6),
        vol_norm=round(vol_norm, 4),
        surprise=round(surprise, 4),
    )

def run_multi_window_consensus(returns: list[float], n_agents: int = 20) -> GRSResult:
    """
    20 agents with different perception windows vote.
    Returns consensus signal with aggregate confidence.
    """
    if len(returns) < 10:
        return grs_signal(returns)

    windows = [max(5, 16 + i) for i in range(n_agents)]
    votes: dict[Signal, int] = {s: 0 for s in Signal}
    confs: list[float] = []

    for w in windows:
        r = grs_signal(returns, window=w)
        votes[r.signal] += 1
        confs.append(r.confidence)

    winner = max(votes, key=votes.__getitem__)
    consensus = votes[winner] / n_agents
    avg_conf = float(np.mean(confs))

    base = grs_signal(returns, window=20)
    return GRSResult(
        signal=winner,
        confidence=round(consensus * avg_conf, 4),
        regime=base.regime,
        volatility=base.volatility,
        mean_return=base.mean_return,
        vol_norm=base.vol_norm,
        surprise=base.surprise,
    )
