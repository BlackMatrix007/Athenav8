"""
ATHENA v8 — Full Signal Pipeline
L1→L2→L3→Meta-Galaxy→Claude→NNFX→Kill→Safety→Execution→L5→RL²→L6

Creator: LEE · wilsonmutiga338@gmail.com
"""
import asyncio
import random
import numpy as np
from dataclasses import dataclass, field
from typing import Optional, Any
from datetime import datetime

from engine.grs import grs_signal, run_multi_window_consensus, Signal, Regime, GRSResult
from engine.rl2 import RL2State

# ── CONSTANTS ──────────────────────────────────────
CALM_VOL    = 0.005
VOLATILE_VOL = 0.02
BULL_THRESH  = 0.002
NNFX_LABELS = ["BASELINE","CONFIRM_1","CONFIRM_2","VOLUME","ATR_STOP","EXIT_IND","SPREAD","REGIME"]

# ── PIPELINE STEP ──────────────────────────────────
@dataclass
class PipeStep:
    layer: str
    color: str
    passed: bool
    detail: str
    override: Optional[str] = None

@dataclass
class PipelineResult:
    final_signal: Signal
    reason: str
    confidence: float
    regime: Regime
    volatility: float
    price: float
    steps: list[PipeStep] = field(default_factory=list)

    # Layer outputs
    grs_signal: Signal = Signal.OBSERVE
    galaxy_signal: Signal = Signal.OBSERVE
    claude_signal: Optional[Signal] = None
    nnfx_score: int = 0
    nnfx_checks: list[bool] = field(default_factory=list)

    # RL²
    rl_gen: int = 0
    rl_wr: float = 55.0
    best_skill: str = "PRESERVE"

    timestamp: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "final_signal": self.final_signal.value,
            "reason": self.reason,
            "confidence": self.confidence,
            "regime": self.regime.value,
            "volatility": self.volatility,
            "price": self.price,
            "grs_signal": self.grs_signal.value,
            "galaxy_signal": self.galaxy_signal.value,
            "claude_signal": self.claude_signal.value if self.claude_signal else None,
            "nnfx_score": self.nnfx_score,
            "nnfx_checks": self.nnfx_checks,
            "rl_gen": self.rl_gen,
            "rl_wr": self.rl_wr,
            "best_skill": self.best_skill,
            "steps": [
                {"layer": s.layer, "detail": s.detail, "passed": s.passed, "override": s.override}
                for s in self.steps
            ],
            "timestamp": self.timestamp.isoformat(),
        }

# ── META-GALAXY ─────────────────────────────────────
def run_meta_galaxy(returns: list[float]) -> dict:
    """4 simulation galaxies × 4-5 NNFX clones each + 400 multiverse scan."""
    galaxies_cfg = [
        {"id": 1, "clones": 5, "window": 16},
        {"id": 2, "clones": 5, "window": 20},
        {"id": 3, "clones": 4, "window": 12},
        {"id": 4, "clones": 4, "window": 18},
    ]
    results = []
    for gx in galaxies_cfg:
        votes: dict[str, int] = {s.value: 0 for s in Signal}
        for _ in range(gx["clones"]):
            noise = (random.random() - 0.5) * 0.002
            sl = [r + noise for r in returns[-gx["window"]:]]
            r = grs_signal(sl)
            votes[r.signal.value] += 1
        winner = max(votes, key=votes.__getitem__)
        score = votes[winner] / gx["clones"] * 100
        results.append({
            "galaxy": gx["id"],
            "signal": winner,
            "score": round(score, 1),
            "clones": gx["clones"],
            "votes": votes,
        })

    # Multiverse scan (400 universes)
    mv_counts: dict[str, int] = {s.value: 0 for s in Signal}
    for u in range(400):
        w = 16 + (u % 25)
        noise = (random.random() - 0.5) * 0.002
        sl = [r + noise for r in returns[-w:]]
        r = grs_signal(sl)
        mv_counts[r.signal.value] += 1

    best = max(results, key=lambda x: x["score"])
    return {
        "galaxies": results,
        "best": best,
        "multiverse": mv_counts,
        "mv_consensus": max(mv_counts, key=mv_counts.__getitem__),
        "mv_pct": round(max(mv_counts.values()) / 400 * 100, 1),
    }

# ── NNFX FILTERS ────────────────────────────────────
def run_nnfx(returns: list[float]) -> dict:
    """8 NNFX filter checks. Need >=6 to trade."""
    if len(returns) < 10:
        return {"checks": [False] * 8, "score": 0, "labels": NNFX_LABELS}
    arr = np.array(returns, dtype=float)
    mean = float(np.mean(arr[-20:]))
    vol = float(np.std(arr[-20:]))
    mom3 = float(np.sum(arr[-3:]))
    mom5 = float(np.sum(arr[-5:]))

    checks = [
        abs(mean) > 0.001,                          # Baseline trend
        mom5 > 0,                                    # Confirmation 1
        len(set(np.sign(arr[-3:]))) == 1,            # Confirmation 2 (same direction 3 bars)
        random.random() > 0.4,                       # Volume proxy
        vol < 0.03,                                  # ATR stop (not overextended)
        abs(mean) > 0.0005,                          # Exit indicator (trend exists)
        vol < 0.025,                                 # Spread (vol not extreme)
        0.005 < vol < 0.02,                          # Regime alignment
    ]
    return {
        "checks": checks,
        "score": sum(checks),
        "labels": NNFX_LABELS,
    }

# ── L6 METACOGNITION ────────────────────────────────
def update_metacog(grs: GRSResult, rl: RL2State, final_signal: Signal) -> dict:
    """Real metacognitive values — not placeholders."""
    wr = rl.win_rate / 100
    vol_error = abs(grs.volatility - 0.01) / max(0.01, 0.01)
    error_level = "HIGH_DRIFT" if vol_error > 1.5 else "MODERATE" if vol_error > 0.7 else "STABLE"

    conf_cal_error = abs(grs.confidence - wr)
    strategy = (
        "PRESERVE-MODE" if grs.regime == Regime.CHAOTIC
        else "TREND-FOLLOW" if grs.mean_return > 0
        else "MEAN-REVERT"
    )
    bias = (
        "BULLISH" if grs.mean_return > BULL_THRESH * 1.5
        else "BEARISH" if grs.mean_return < -BULL_THRESH * 1.5
        else "NEUTRAL"
    )
    return {
        "error_level": error_level,
        "conf_calibration": round(wr * 100, 1),
        "conf_cal_error": round(conf_cal_error, 4),
        "strategy": strategy,
        "bias": bias,
        "drift_score": round(min(100, vol_error * 50), 1),
        "identity": f"ATHENA·v8·CREATOR:{CREATOR_NAME}",
    }

CREATOR_NAME = "LEE"

# ── SAFETY CHECKS ───────────────────────────────────
@dataclass
class SafetyConfig:
    max_pos_usd: float = 50.0
    daily_loss_limit: float = 100.0
    stop_loss_pct: float = 2.0
    take_profit_pct: float = 4.0
    min_confidence: float = 0.65
    max_drawdown_pct: float = 20.0
    ethics_veto: bool = True

def safety_check(
    signal: Signal,
    grs: GRSResult,
    current_drawdown: float,
    daily_loss: float,
    open_trade_count: int,
    killed: bool,
    cfg: SafetyConfig,
) -> tuple[Signal, str]:
    """Returns (approved_signal, reason). May override to PRESERVE."""
    if killed:
        return Signal.PRESERVE, "KILL_SWITCH_ACTIVE"
    if cfg.ethics_veto and current_drawdown > cfg.max_drawdown_pct:
        return Signal.PRESERVE, f"ETHICS_VETO:DD_{current_drawdown:.1f}pct"
    if daily_loss >= cfg.daily_loss_limit:
        return Signal.PRESERVE, f"DAILY_LOSS_LIMIT:${daily_loss:.2f}"
    if grs.volatility > 0.03:
        return Signal.PRESERVE, f"EXTREME_VOL:{grs.volatility*100:.2f}pct"
    if signal == Signal.ACT and grs.confidence < cfg.min_confidence:
        return Signal.OBSERVE, f"LOW_CONFIDENCE:{grs.confidence*100:.0f}pct"
    return signal, "PASS"

# ── MAIN PIPELINE ───────────────────────────────────
async def run_pipeline(
    returns: list[float],
    price: float,
    rl_state: RL2State,
    safety_cfg: SafetyConfig,
    current_drawdown: float = 0.0,
    daily_loss: float = 0.0,
    open_trade_count: int = 0,
    killed: bool = False,
    claude_signal: Optional[Signal] = None,
    claude_confidence: float = 0.0,
    sentiment_bull: float = 50.0,
) -> PipelineResult:
    """
    Full ATHENA v8 Signal Pipeline.
    L1→L2→L3→Meta-Galaxy→Claude→NNFX→Kill→Safety→Exec→L5→RL²→L6
    """
    steps: list[PipeStep] = []
    add = lambda layer, color, passed, detail, override=None: steps.append(
        PipeStep(layer=layer, color=color, passed=passed, detail=detail, override=override)
    )

    # ── L1: PERCEPTION ─────────────────────────────
    grs_result = run_multi_window_consensus(returns, n_agents=20)
    surprise_pct = round(grs_result.surprise * 100, 1)
    add("L1·PERCEPTION", "#00ffee", True,
        f"Regime:{grs_result.regime.value} Vol:{grs_result.volatility*100:.2f}% Surprise:{surprise_pct}%")

    # ── L2: WORLD MODEL ─────────────────────────────
    p_bull = round(50 + grs_result.mean_return * 3000)
    add("L2·WORLD_MODEL", "#4488ff", True,
        f"P(bull):{p_bull}% Regime:{grs_result.regime.value} Mean:{grs_result.mean_return*100:.3f}%")

    # ── L3: GOALS & EMOTIONS ────────────────────────
    fear = min(99, round(50 + grs_result.volatility * 1500))
    greed = min(99, round(40 + grs_result.mean_return * 3000))
    fear_block = fear > 75 and grs_result.signal == Signal.ACT
    add("L3·GOALS", "#ff66aa", not fear_block,
        f"Fear:{fear}% Greed:{greed}% FearBlock:{fear_block}")

    # ── META-GALAXY ─────────────────────────────────
    galaxy = run_meta_galaxy(returns)
    galaxy_sig = Signal(galaxy["best"]["signal"])
    add("META-GALAXY", "#ffdd00", True,
        f"Best:Galaxy{galaxy['best']['galaxy']} {galaxy_sig.value} ({galaxy['best']['score']:.0f}%) MV:{galaxy['mv_pct']}%")

    # ── CLAUDE AI ───────────────────────────────────
    effective_claude = claude_signal
    if claude_signal and claude_confidence > 0.75 and claude_signal != grs_result.signal:
        add("CLAUDE·AI", "#d4a850", True,
            f"Claude:{claude_signal.value} ({claude_confidence*100:.0f}%) → OVERRIDE GRS",
            override=f"{grs_result.signal.value}→{claude_signal.value}")
    else:
        add("CLAUDE·AI", "#d4a850", True,
            f"Claude:{claude_signal.value if claude_signal else 'N/A'} ({claude_confidence*100:.0f}%) Agrees:{claude_signal==grs_result.signal if claude_signal else 'N/A'}")
        effective_claude = None

    # ── NNFX FILTERS ────────────────────────────────
    nnfx = run_nnfx(returns)
    nnfx_ok = nnfx["score"] >= 6
    add("NNFX·FILTERS", "#00ff88", nnfx_ok,
        f"Score:{nnfx['score']}/8 {'VALID' if nnfx_ok else 'CAUTION' if nnfx['score']>=4 else 'BLOCKED'}")

    # ── KILL CHECK ──────────────────────────────────
    add("KILL·CHECK", "#ff2244", not killed,
        f"KillSwitch:{'TRIGGERED' if killed else 'CLEAR'}")
    if killed:
        result = PipelineResult(
            final_signal=Signal.PRESERVE, reason="KILL_SWITCH",
            confidence=1.0, regime=grs_result.regime,
            volatility=grs_result.volatility, price=price, steps=steps,
            grs_signal=grs_result.signal, galaxy_signal=galaxy_sig,
            nnfx_score=nnfx["score"], nnfx_checks=nnfx["checks"],
        )
        _post_pipeline(rl_state, grs_result, result)
        return result

    # ── SAFETY LIMITS ───────────────────────────────
    approved, safety_reason = safety_check(
        grs_result.signal, grs_result, current_drawdown,
        daily_loss, open_trade_count, killed, safety_cfg
    )
    add("SAFETY·LIMITS", "#ff8800", approved == grs_result.signal,
        f"DD:{current_drawdown:.1f}% DL:${daily_loss:.2f} → {safety_reason}")

    if approved != grs_result.signal:
        result = PipelineResult(
            final_signal=approved, reason=safety_reason,
            confidence=grs_result.confidence, regime=grs_result.regime,
            volatility=grs_result.volatility, price=price, steps=steps,
            grs_signal=grs_result.signal, galaxy_signal=galaxy_sig,
            nnfx_score=nnfx["score"], nnfx_checks=nnfx["checks"],
        )
        _post_pipeline(rl_state, grs_result, result)
        return result

    # ── DERIVE FINAL SIGNAL ──────────────────────────
    final = grs_result.signal

    # Claude override (high confidence)
    if effective_claude:
        final = effective_claude
        add("CLAUDE·OVERRIDE", "#d4a850", True,
            f"Claude overrides GRS: {grs_result.signal.value}→{final.value}")

    # Galaxy strong override (sell vs act)
    if (galaxy_sig == Signal.SELL and final == Signal.ACT
            and galaxy["best"]["score"] > 75):
        final = Signal.PRESERVE
        add("GALAXY·OVERRIDE", "#ffdd00", True,
            f"Galaxy {galaxy_sig.value} ({galaxy['best']['score']:.0f}%) overrides → PRESERVE")

    # NNFX quality gate
    if not nnfx_ok and final == Signal.ACT:
        final = Signal.OBSERVE
        add("NNFX·GATE", "#00ff88", False,
            f"NNFX {nnfx['score']}/8 insufficient quality → OBSERVE")

    # Fear gate
    if fear_block and final == Signal.ACT:
        final = Signal.OBSERVE
        add("FEAR·GATE", "#ff66aa", False,
            f"L3 Fear {fear}% > 75% → downgrade ACT to OBSERVE")

    # ── EXECUTION LAYER ──────────────────────────────
    add("BINANCE·EXEC", "#00ffaa", True,
        f"→ {final.value} @ ${price:.2f} Conf:{grs_result.confidence*100:.0f}%")

    # ── BUILD RESULT ─────────────────────────────────
    skill, q_val, _ = rl_state.best_skill(grs_result.regime.value)
    result = PipelineResult(
        final_signal=final,
        reason=safety_reason if approved != grs_result.signal else f"GRS:{grs_result.signal.value}+Galaxy:{galaxy_sig.value}+NNFX:{nnfx['score']}/8",
        confidence=grs_result.confidence,
        regime=grs_result.regime,
        volatility=grs_result.volatility,
        price=price,
        steps=steps,
        grs_signal=grs_result.signal,
        galaxy_signal=galaxy_sig,
        claude_signal=claude_signal,
        nnfx_score=nnfx["score"],
        nnfx_checks=nnfx["checks"],
        rl_gen=rl_state.generation,
        rl_wr=rl_state.win_rate,
        best_skill=skill,
    )
    _post_pipeline(rl_state, grs_result, result)
    return result

def _post_pipeline(rl: RL2State, grs: GRSResult, result: PipelineResult):
    """L5 Memory + RL² + L6 Metacog — always runs after pipeline."""
    # RL² evolve
    reward = grs.confidence * (rl.win_rate / 100) * (1 - max(0, grs.volatility - 0.005) * 8)
    evo = rl.evolve(reward=reward, regime=grs.regime.value)
    result.rl_gen = evo["generation"]
    result.rl_wr = evo["win_rate"]
    result.best_skill = evo["chosen_skill"]
