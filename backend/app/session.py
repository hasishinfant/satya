"""What one analysis carries from step to step, so each step takes a few arguments instead of ten."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from . import llm


@dataclass
class Run:
    """One analysis: its stock, whether the models are on, its time and token budget, and its guardrail log."""

    ticker: str
    online: bool
    meter: llm.CostMeter = field(default_factory=llm.CostMeter)
    guard_log: list[str] = field(default_factory=list)
    started: float = field(default_factory=time.time)


@dataclass
class Case:
    """What the agents reason about: one stock's screened evidence and statistical prior, and what is new
    since its previous run (`prev` is that run's signed memo, already checked)."""

    meta: dict
    accepted: list[dict]
    rejected: list[dict]
    prior: float
    comps: list[dict]
    prev: dict | None = None
    new_accepted: list[dict] = field(default_factory=list)
    new_rejected: list[dict] = field(default_factory=list)

    @property
    def by_id(self) -> dict[str, dict]:
        return {e["id"]: e for e in self.accepted}
