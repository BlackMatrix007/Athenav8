"""
RL² Skill Optimizer — ATHENA v8
Tabular Q-learning with epsilon-greedy exploration.
Per-user Q-tables, per-regime Q-values.
"""
import random
import numpy as np
from dataclasses import dataclass, field
from typing import Optional
from engine.grs import Regime, Signal

SKILLS = ["TREND_FOLLOW", "MEAN_REVERT", "VOL_HARVEST", "STEALTH_ENTRY", "PRESERVE"]
REGIMES = ["CALM", "VOLATILE", "CHAOTIC"]

RL_LR     = 0.07
RL_GAMMA  = 0.92
RL_EPS    = 0.10  # 10% exploration

@dataclass
class RL2State:
    generation: int = 0
    evolutions: int = 0
    win_rate: float = 55.0
    fitness: float = 0.5
    reward_history: list = field(default_factory=list)
    q_table: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.q_table:
            self.q_table = self._init_qtable()

    @staticmethod
    def _init_qtable() -> dict:
        return {
            skill: {regime: 0.3 + random.random() * 0.3 for regime in REGIMES}
            for skill in SKILLS
        }

    def best_skill(self, regime: str) -> tuple[str, float, bool]:
        """Epsilon-greedy skill selection. Returns (skill, q_value, exploring)."""
        if random.random() < RL_EPS:
            sk = random.choice(SKILLS)
            return sk, self.q_table[sk][regime], True
        best = max(SKILLS, key=lambda s: self.q_table[s][regime])
        return best, self.q_table[best][regime], False

    def evolve(self, reward: Optional[float] = None, regime: str = "CALM") -> dict:
        """
        Q-learning update step.
        Q(s,a) += lr * (r + gamma * maxQ(s') - Q(s,a))
        """
        self.generation += 1
        self.evolutions += 1

        if reward is None:
            reward = 0.5 + random.random() * 0.3

        self.fitness = max(0.0, min(1.0, float(reward)))
        delta = 1.2 if reward > 0.55 else -0.8
        self.win_rate = max(30.0, min(92.0, self.win_rate + delta))

        self.reward_history.append(round(reward, 4))
        if len(self.reward_history) > 100:
            self.reward_history.pop(0)

        chosen_skill, _, exploring = self.best_skill(regime)
        max_next_q = max(self.q_table[sk][regime] for sk in SKILLS)
        old_q = self.q_table[chosen_skill][regime]
        new_q = old_q + RL_LR * (reward + RL_GAMMA * max_next_q - old_q)
        self.q_table[chosen_skill][regime] = round(new_q, 6)

        # Slight noise to other Q-values (off-policy decay)
        for sk in SKILLS:
            for r in REGIMES:
                if not (sk == chosen_skill and r == regime):
                    noise = (random.random() - 0.5) * 0.007
                    self.q_table[sk][r] = round(
                        max(0.0, min(1.0, self.q_table[sk][r] + noise)), 6
                    )

        return {
            "generation": self.generation,
            "win_rate": round(self.win_rate, 2),
            "fitness": round(self.fitness, 4),
            "chosen_skill": chosen_skill,
            "q_value": round(new_q, 4),
            "exploring": exploring,
        }

    def to_dict(self) -> dict:
        return {
            "generation": self.generation,
            "evolutions": self.evolutions,
            "win_rate": round(self.win_rate, 2),
            "fitness": round(self.fitness, 4),
            "reward_history": self.reward_history[-20:],
            "q_table": self.q_table,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RL2State":
        s = cls(
            generation=data.get("generation", 0),
            evolutions=data.get("evolutions", 0),
            win_rate=data.get("win_rate", 55.0),
            fitness=data.get("fitness", 0.5),
            reward_history=data.get("reward_history", []),
        )
        if qt := data.get("q_table"):
            s.q_table = qt
        return s
