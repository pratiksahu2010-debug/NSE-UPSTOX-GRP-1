"""Engine 2 - VWAP Trend Pullback: impulse -> controlled pullback -> resumption.

Rebuilt from closed candles on every call, so it survives restarts.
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
    slope_bars: int = 6
    min_slope_atr: float = 0.15
    min_adx: float = 18.0             # 20-25 preferred, scored above this floor
    cross_free_bars: int = 8          # no EMA9/21 cross: averages not tangled
    impulse_window: int = 24
    impulse_bars: int = 12
    min_impulse_atr: float = 2.0
    min_pullback_bars: int = 2
    min_depth_atr: float = 0.5
    max_retrace: float = 0.70         # of the impulse leg
    touch_atr: float = 0.25           # how close to EMA9/21/VWAP counts
    max_volume_ratio: float = 1.5     # pullback vs impulse average volume
    max_chop: float = 61.8
    max_breakout_atr: float = 0.25    # beyond the impulse extreme = momentum's event
    stop_buffer_atr: float = 0.20
    max_risk_atr: float = 2.5
    min_room_r: float = 1.5


def evaluate(s: Series, i: int, symbol: str, p: PullbackParams = PullbackParams(),
             relative: float | None = None) -> list[Signal]:
    start = s.day_start[i]
    if i < 30 or i - start < p.slope_bars + p.min_pullback_bars or not tradable(s, i, p.cutoff):
        return []
    bars, bar, atr, chop = s.bars, s.bars[i], s.atr[i - 1], s.chop[i]
    if chop >= p.max_chop or not any(b.volume for b in bars[start:i + 1]):
        return []  # no volume means no usable VWAP

    out = []
    for direction, sign in (("LONG", 1), ("SHORT", -1)):
        near = (lambda k: bars[k].high) if sign == 1 else (lambda k: bars[k].low)
        far = (lambda k: bars[k].low) if sign == 1 else (lambda k: bars[k].high)
        slope = sign * (s.vwap[i] - s.vwap[i - p.slope_bars]) / atr
        di = sign * (s.pdi[i] - s.mdi[i])
        if (sign * (bar.close - s.vwap[i]) <= 0 or slope < p.min_slope_atr
                or any(sign * (s.ema9[k] - s.ema21[k]) <= 0 for k in range(i - p.cross_free_bars, i + 1))
                or di <= 0 or s.adx[i] < p.min_adx
                or sign * (s.rsi[i] - s.rsi[i - 1]) <= 0):
            continue

        # 1. The impulse extreme, then its origin.
        peak = max(range(max(start, i - p.impulse_window), i), key=lambda k: sign * near(k))
        if i - peak - 1 < p.min_pullback_bars:
            continue
        origin = min(range(max(start, peak - p.impulse_bars), peak + 1), key=lambda k: sign * far(k))
        impulse = sign * (near(peak) - far(origin))
        if origin >= peak or impulse < p.min_impulse_atr * atr:
            continue
        # 2. A controlled pullback that reaches the trend's dynamic zone.
        low = min(range(peak + 1, i + 1), key=lambda k: sign * far(k))
        depth = sign * (near(peak) - far(low))
        if depth < p.min_depth_atr * atr or depth > p.max_retrace * impulse or low == i:
            continue
        zone = (s.ema9[low], s.ema21[low], s.vwap[low])
        if not any(sign * (far(low) - z) <= p.touch_atr * atr for z in zone):
            continue
        if sign * (far(low) - s.vwap[low]) < -0.5 * atr:
            continue  # lost VWAP: trend context gone
        # 3. Resumption: first close through the pullback's local swing.
        first = max(peak + 1, low - 1)
        trigger = sign * max(sign * near(k) for k in range(first, i))
        prior_trigger = sign * max((sign * near(k) for k in range(first, i - 1)), default=sign * trigger)
        if not sign * (bar.close - trigger) > 0 or sign * (bars[i - 1].close - prior_trigger) > 0:
            continue
        if sign * (bar.close - near(peak)) > p.max_breakout_atr * atr:
            continue

        leg = [b.volume for b in bars[origin + 1:peak + 1]]
        retrace = [b.volume for b in bars[peak + 1:low + 1]]
        leg_volume, retrace_volume = sum(leg) / len(leg), sum(retrace) / len(retrace)
        if leg_volume <= 0:
            continue
        volume_ratio = retrace_volume / leg_volume
        if volume_ratio > p.max_volume_ratio:
            continue
        renewed = bar.volume / retrace_volume if retrace_volume > 0 else 0.0

        stop = far(low) - sign * p.stop_buffer_atr * atr
        risk = sign * (bar.close - stop)
        if not 0 < risk <= p.max_risk_atr * atr:
            continue
        room, (t1, t2, t3) = room_and_targets(bar.close, risk, sign, resistance(s, i, bar.close, sign))
        if room < p.min_room_r:
            continue

        rsi = s.rsi[i] if sign == 1 else 100 - s.rsi[i]
        adx_rising = s.adx[i] >= s.adx[i - 1]
        strength = sign * relative if relative is not None else None
        location = s.close_location(i) if sign == 1 else 1 - s.close_location(i)
        score = (
            12 + (7 if depth <= 0.5 * impulse else 4) + scale(location, 0.5, 0.9, 6)              # A 25
            + scale(s.adx[i], p.min_adx, 28, 8) + (4 if adx_rising else 1)
            + scale(slope, p.min_slope_atr, 0.6, 4) + (4 if strength is not None and strength > 0 else 0)  # B 20
            + (10 if rsi >= 50 else 4) + 5                                                        # C 15
            + (8 if volume_ratio < 0.8 else 5 if volume_ratio <= 1 else 2)
            + scale(renewed, 0.8, 1.5, 7)                                                         # D 15
            + (10 if chop < 38.2 else 8 if chop < 50 else 5)                                      # E 10
            + scale(min(room, 3), 1, 3, 15)                                                       # F 15
        )
        rs_text = (f"vs benchmark {100 * relative:+.2f}% (day)" if relative is not None
                   else "Benchmark strength unavailable")
        out.append(Signal(
            symbol, NAME, direction, min(score, 100), bar.start, bar.close, stop, t1, t2, t3,
            event=f"Resumption after {depth / atr:.1f} ATR pullback",
            event_key=f"VWAP:{s.day[i]}:{direction}:{bars[peak].start.isoformat()}",
            event_time=bars[peak].start,
            invalidation=f"Price trades {'below' if sign == 1 else 'above'} the pullback swing {far(low):.2f}",
            adx=s.adx[i], rvol=s.rvol[i] or 0.0, vwap=s.vwap[i], regime=regime(chop),
            reasons=[
                f"VWAP {s.vwap[i]:.2f} sloping {slope:.2f} ATR, EMA9/21 aligned",
                f"Impulse {impulse / atr:.1f} ATR, retraced {100 * depth / impulse:.0f}%",
                f"Pullback volume {volume_ratio:.2f}x impulse, resumption {renewed:.2f}x pullback",
                f"RSI {s.rsi[i]:.0f} turning | ADX {s.adx[i]:.0f} | CHOP {chop:.0f}",
                rs_text,
            ],
        ))
    return out
