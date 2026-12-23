"""Engine 2 - VWAP Reclaim: reclaim -> successful retest -> continuation.

Signals are evaluated only on completed 5-minute candles. A VWAP touch or
single cross is not enough: the reclaimed side must hold on a quieter retest.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import time

from app.engines.common import (Signal, regime, resistance, room_and_targets, scale, tradable)
from app.engines.series import Series

NAME = "VWAP_TREND_PULLBACK"


@dataclass(frozen=True)
class PullbackParams:
    cutoff: time = time(15, 0)
    retest_tolerance_atr: float = 0.30
    stop_buffer_atr: float = 0.20
    max_risk_atr: float = 2.5
    min_room_r: float = 1.5
    min_close_location: float = 0.60
    min_rvol: float = 1.0
    max_chop: float = 65.0
    slope_lookback: int = 6
    max_prior_vwap_crosses: int = 2


def _cross_count(s: Series, end: int, sign: int, lookback: int) -> int:
    """Count VWAP side changes before the reclaim candle."""
    start = max(s.day_start[end], end - lookback)
    count = 0
    for k in range(start + 1, end + 1):
        before = sign * (s.bars[k - 1].close - s.vwap[k - 1])
        after = sign * (s.bars[k].close - s.vwap[k])
        if before <= 0 < after:
            count += 1
    return count


def evaluate(s: Series, i: int, symbol: str, p: PullbackParams = PullbackParams(),
             relative: float | None = None) -> list[Signal]:
    if i < 30 or not tradable(s, i, p.cutoff):
        return []
    start = s.day_start[i]
    if i - start < p.slope_lookback + 2:
        return []
    bars, bar, atr, chop = s.bars, s.bars[i], s.atr[i - 1], s.chop[i]
    if chop is None or chop >= p.max_chop or not any(b.volume for b in bars[start:i + 1]):
        return []

    reclaim_i, retest_i = i - 2, i - 1
    reclaim, retest = bars[reclaim_i], bars[retest_i]
    if reclaim_i <= start:
        return []
    out = []
    for direction, sign in (("LONG", 1), ("SHORT", -1)):
        previous_side = sign * (bars[reclaim_i - 1].close - s.vwap[reclaim_i - 1])
        reclaim_side = sign * (reclaim.close - s.vwap[reclaim_i])
        retest_side = sign * (retest.close - s.vwap[retest_i])
        slope = sign * (s.vwap[i] - s.vwap[max(start, i - p.slope_lookback)]) / atr
        tolerance = p.retest_tolerance_atr * atr

        # 1. A genuine close through VWAP, not just an intrabar touch.
        if not (previous_side <= 0 and reclaim_side > 0):
            continue
        # Avoid choppy repeated crosses before the actual reclaim.
        if _cross_count(s, reclaim_i - 1, sign, 8) > p.max_prior_vwap_crosses:
            continue
        reclaim_location = s.close_location(reclaim_i)
        if sign == -1:
            reclaim_location = 1 - reclaim_location
        if reclaim_location < p.min_close_location:
            continue

        # 2. Retest holds the VWAP zone from the new side on lower volume.
        if sign == 1:
            touched = retest.low <= s.vwap[retest_i] + tolerance
            held = retest.low >= s.vwap[retest_i] - tolerance and retest.close >= s.vwap[retest_i]
            retest_extreme = retest.low
            continuation = bar.close > retest.high
        else:
            touched = retest.high >= s.vwap[retest_i] - tolerance
            held = retest.high <= s.vwap[retest_i] + tolerance and retest.close <= s.vwap[retest_i]
            retest_extreme = retest.high
            continuation = bar.close < retest.low
        if not (touched and held and continuation):
            continue
        if reclaim.volume <= 0 or retest.volume >= reclaim.volume:
            continue

        # 3. Trend and participation confirm, without waiting for a high ADX.
        di = sign * (s.pdi[i] - s.mdi[i])
        rsi = s.rsi[i] if sign == 1 else 100 - s.rsi[i]
        prior_rsi = s.rsi[i - 1] if sign == 1 else 100 - s.rsi[i - 1]
        ema_aligned = sign * (s.ema9[i] - s.ema21[i]) > 0
        ema_slope = sign * (s.ema9[i] - s.ema9[i - 1]) > 0
        if (sign * (bar.close - s.vwap[i]) <= 0 or slope < -0.05
                or sign * (bar.close - s.ema21[i]) <= 0
                or not ema_slope or di <= 0 or rsi <= 50 or rsi <= prior_rsi):
            continue
        rvol = s.rvol[i]
        if rvol is None or rvol < p.min_rvol:
            continue

        stop = retest_extreme - sign * p.stop_buffer_atr * atr
        risk = sign * (bar.close - stop)
        if not 0 < risk <= p.max_risk_atr * atr:
            continue
        room, (t1, t2, t3) = room_and_targets(
            bar.close, risk, sign, resistance(s, i, bar.close, sign))
        if room < p.min_room_r:
            continue

        adx_rising = s.adx[i] >= s.adx[i - 1]
        renewed = bar.volume / retest.volume if retest.volume > 0 else 0.0
        strength = sign * relative if relative is not None else None
        location = s.close_location(i) if sign == 1 else 1 - s.close_location(i)
        score = (
            15 + scale(reclaim_location, p.min_close_location, 0.95, 7)
            + scale(location, 0.5, 0.9, 6)
            + (8 if retest.volume < 0.7 * reclaim.volume else 5)
            + scale(renewed, 1.0, 2.0, 7)
            + (7 if ema_aligned else 4) + (4 if ema_slope else 0)
            + scale(rsi, 50, 65, 7)
            + scale(s.adx[i], 10, 25, 4) + (3 if adx_rising else 0)
            + scale(rvol, p.min_rvol, 2.0, 7)
            + (3 if slope > 0 else 1)
            + (3 if strength is not None and strength > 0 else 0)
            + scale(min(room, 3), 1, 3, 9)
        )
        out.append(Signal(
            symbol, NAME, direction, min(score, 100), bar.start, bar.close, stop, t1, t2, t3,
            event=f"VWAP reclaim held on first retest ({s.vwap[reclaim_i]:.2f})",
            event_key=f"VWAP:{s.day[i]}:{direction}:{reclaim.start.isoformat()}",
            event_time=reclaim.start,
            invalidation=f"5m close back {'below' if sign == 1 else 'above'} VWAP/retest low {retest_extreme:.2f}",
            adx=s.adx[i], rvol=rvol, vwap=s.vwap[i], regime=regime(chop),
            reasons=[
                f"Completed VWAP reclaim at {s.vwap[reclaim_i]:.2f}; first retest held",
                f"Retest volume contracted; continuation volume {renewed:.2f}x retest",
                f"EMA9/21 {'aligned' if ema_aligned else 'recovering'}, DI confirmed",
                f"RSI {s.rsi[i]:.0f} rising | ADX {s.adx[i]:.0f} | RVOL {rvol:.2f}",
            ],
        ))
    return out
