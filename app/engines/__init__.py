"""Group 1 engine registry and event ownership."""
from __future__ import annotations

from datetime import datetime

from app.engines import momentum, vwap_pullback
from app.engines.common import Signal
from app.engines.series import Series
from app.upstox_feed import Candle

__all__ = ["Series", "Signal", "scan", "relative_strength"]


def relative_strength(s: Series, i: int, benchmark: dict[datetime, Candle] | None) -> float | None:
    """Stock minus benchmark change since the previous close, or None if unknown."""
    start = s.day_start[i]
    if not benchmark or not start:
        return None
    now = benchmark.get(s.bars[i].start)
    before = benchmark.get(s.bars[start - 1].start)
    if now is None or before is None:
        return None
    return s.bars[i].close / s.bars[start - 1].close - now.close / before.close


def scan(series: Series, i: int, symbol: str, *, enable_momentum: bool = True,
         enable_pullback: bool = True, min_score: int = 65,
         momentum_params: momentum.MomentumParams = momentum.MomentumParams(),
         pullback_params: vwap_pullback.PullbackParams = vwap_pullback.PullbackParams(),
         benchmark: dict[datetime, Candle] | None = None) -> Signal | None:
    """At most one primary signal per symbol per closed candle."""
    relative = relative_strength(series, i, benchmark)
    found: list[Signal] = []
    if enable_momentum:
        found += momentum.evaluate(series, i, symbol, momentum_params, relative)
    if enable_pullback:
        found += vwap_pullback.evaluate(series, i, symbol, pullback_params, relative)
    found = [s for s in found if s.score >= min_score]
    if not found or len({s.direction for s in found}) > 1:
        return None  # nothing, or the engines disagree
    # Momentum owns the fresh impulse; a same-candle pullback is only recorded.
    found.sort(key=lambda s: s.engine != momentum.NAME)
    primary = found[0]
    if len(found) > 1:
        primary.secondary = found[1].engine
    return primary
