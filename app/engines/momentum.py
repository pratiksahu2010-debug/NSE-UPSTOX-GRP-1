"""Engine 1 - Momentum Explosion: a fresh, strong expansion through a known level."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import time
from statistics import median

from app.engines.common import (Signal, regime, resistance, room_and_targets, scale, tradable)
from app.engines.series import Series

NAME = "MOMENTUM_EXPLOSION"


@dataclass(frozen=True)
class MomentumParams:
    cutoff: time = time(15, 0)
    buffer_atr: float = 0.10
    min_close_location: float = 0.65
    min_range_ratio: float = 1.2      # vs median of the prior 10 candles
    min_rvol: float = 1.5
    preferred_adx: float = 20.0
    max_chop: float = 61.8
    max_extension_atr: float = 1.0    # close beyond the broken level
    max_impulse_atr: float = 4.0      # move over the last 6 candles
    max_rsi: float = 85.0             # LONG; mirrored for SHORT
    box_bars: int = 12
    box_min_bars: int = 6
    box_max_atr: float = 4.0
    stop_buffer_atr: float = 0.20
    max_risk_atr: float = 2.5
    min_room_r: float = 1.5


def _boundary(s: Series, i: int, sign: int, p: MomentumParams):
    """(level, description) of the outermost boundary freshly broken by bar i."""
    atr = s.atr[i - 1]
    buffer = p.buffer_atr * atr
    levels = [(price, "swing high" if sign == 1 else "swing low")
              for _, price in s.pivots(i, sign)]
    box = s.bars[max(s.day_start[i], i - p.box_bars):i]
    if len(box) >= p.box_min_bars:
        top, bottom = max(b.high for b in box), min(b.low for b in box)
        if top - bottom <= p.box_max_atr * atr:
            levels.append((top if sign == 1 else bottom,
                           "consolidation high" if sign == 1 else "consolidation low"))
    close, previous = s.bars[i].close, s.bars[i - 1].close
    broken = [(v, name) for v, name in levels
              if sign * (close - v) > buffer and sign * (previous - v) <= buffer]
    return max(broken, key=lambda item: sign * item[0]) if broken else None


def evaluate(s: Series, i: int, symbol: str, p: MomentumParams = MomentumParams(),
             relative: float | None = None) -> list[Signal]:
    if i < 30 or not tradable(s, i, p.cutoff):
        return []
    bar, atr, rvol, chop = s.bars[i], s.atr[i - 1], s.rvol[i], s.chop[i]
    if rvol is None or rvol < p.min_rvol or chop >= p.max_chop:
        return []
    typical = median(b.high - b.low for b in s.bars[i - 10:i])
    expansion = (bar.high - bar.low) / typical if typical > 0 else 0.0
    if expansion < p.min_range_ratio:
        return []

    out = []
    for direction, sign in (("LONG", 1), ("SHORT", -1)):
        found = _boundary(s, i, sign, p)
        if not found:
            continue
        level, kind = found
        location = s.close_location(i) if sign == 1 else 1 - s.close_location(i)
        extension = sign * (bar.close - level) / atr
        recent = s.bars[max(s.day_start[i], i - 5):i + 1]
        origin = min(b.low for b in recent) if sign == 1 else max(b.high for b in recent)
        impulse = sign * (bar.close - origin) / atr
        di = sign * (s.pdi[i] - s.mdi[i])
        hist, prior_hist = sign * s.macd_hist[i], sign * s.macd_hist[i - 1]
        rsi = s.rsi[i] if sign == 1 else 100 - s.rsi[i]
        previous_rsi = s.rsi[i - 1] if sign == 1 else 100 - s.rsi[i - 1]
        if (location < p.min_close_location
                or extension > p.max_extension_atr or impulse > p.max_impulse_atr
                or sign * (s.ema9[i] - s.ema21[i]) <= 0 or di <= 0
                or hist <= 0 or hist <= prior_hist
                or not 50 < rsi <= p.max_rsi):
            continue
        # Stop behind the broken level / breakout candle, with an ATR buffer.
        far = bar.low if sign == 1 else bar.high
        anchor = min(far, level) if sign == 1 else max(far, level)
        stop = anchor - sign * p.stop_buffer_atr * atr
        risk = sign * (bar.close - stop)
        if not 0 < risk <= p.max_risk_atr * atr:
            continue
        room, (t1, t2, t3) = room_and_targets(bar.close, risk, sign, resistance(s, i, bar.close, sign))
        if room < p.min_room_r:
            continue

        rising = s.adx[i] > s.adx[i - 1]
        emas_rising = sign * (s.ema9[i] - s.ema9[i - 1]) > 0 and sign * (s.ema21[i] - s.ema21[i - 1]) >= 0
        score = (
            10 + scale(location, p.min_close_location, 0.95, 8) + scale(expansion, 1.2, 2.5, 7)  # A 25
            + scale(s.adx[i], 15, 30, 9) + (6 if rising else 0) + (5 if emas_rising else 2)       # B 20
            + scale(rsi, 50, 65, 8) + (4 if rsi > previous_rsi else 0) + 3                        # C 15
            + scale(rvol, 1.2, 2.5, 15)                                                           # D 15
            + (10 if chop < 38.2 else 8 if chop < 50 else 5)                                      # E 10
            + scale(min(room, 3), 1, 3, 10) + scale(1 - extension, 0, 0.7, 5)                     # F 15
        )
        if s.adx[i] < p.preferred_adx:
            score = min(score, 79)  # trend strength not yet shown: never above grade B
        side = "above" if sign == 1 else "below"
        out.append(Signal(
            symbol, NAME, direction, min(score, 100), bar.start, bar.close, stop, t1, t2, t3,
            event=f"Breakout {side} {kind} {level:.2f}",
            event_key=f"MOM:{s.day[i]}:{direction}:{level:.2f}", event_time=bar.start,
            invalidation=f"5m close back {'below' if sign == 1 else 'above'} {level:.2f}",
            adx=s.adx[i], rvol=rvol, vwap=s.vwap[i], regime=regime(chop),
            reasons=[
                f"Range {expansion:.1f}x recent, close {extension:.2f} ATR {side} level",
                f"ADX {s.adx[i]:.0f}{' rising' if rising else ''}, DI aligned",
                "MACD histogram expanding, EMA9/21 aligned",
                f"RSI {s.rsi[i]:.0f} | RVOL {rvol:.2f} (same time of day) | CHOP {chop:.0f}",
            ],
        ))
    return out
