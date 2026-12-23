"""Engine 1 - Momentum Explosion: consolidation -> expansion -> breakout/retest."""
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
    min_range_ratio: float = 1.15
    min_rvol: float = 1.5
    retest_min_rvol: float = 1.15
    preferred_adx: float = 20.0
    max_chop: float = 61.8
    max_extension_atr: float = 1.0
    max_impulse_atr: float = 4.0
    max_rsi: float = 85.0
    box_bars: int = 10
    box_min_bars: int = 6
    box_max_atr: float = 3.5
    retest_bars: int = 4
    retest_tolerance_atr: float = 0.30
    stop_buffer_atr: float = 0.20
    max_risk_atr: float = 2.5
    min_room_r: float = 1.5


def _boundary(s: Series, i: int, sign: int, p: MomentumParams):
    """Return a boundary freshly broken by completed bar i, if any."""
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


def _retest(s: Series, i: int, sign: int, p: MomentumParams):
    """Find the first successful retest of a recently broken level.

    A breakout is recognized on an earlier closed candle. The intervening
    candle(s) must hold the level on reduced volume; bar i must then close
    through the retest swing in the breakout direction.
    """
    start = max(s.day_start[i] + 2, i - p.retest_bars)
    for breakout_i in range(i - 2, start - 1, -1):
        found = _boundary(s, breakout_i, sign, p)
        if not found:
            continue
        level, kind = found
        retest_bars = s.bars[breakout_i + 1:i]
        if not retest_bars or len(retest_bars) > p.retest_bars - 1:
            continue
        atr = s.atr[breakout_i - 1]
        tol = p.retest_tolerance_atr * atr
        if sign == 1:
            touched = min(b.low for b in retest_bars) <= level + tol
            held = min(b.close for b in retest_bars) >= level - 0.10 * atr
            swing = max(b.high for b in retest_bars)
            retest_extreme = min(b.low for b in retest_bars)
        else:
            touched = max(b.high for b in retest_bars) >= level - tol
            held = max(b.close for b in retest_bars) <= level + 0.10 * atr
            swing = min(b.low for b in retest_bars)
            retest_extreme = max(b.high for b in retest_bars)
        if not (touched and held and sign * (s.bars[i].close - swing) > 0):
            continue
        breakout_volume = s.bars[breakout_i].volume
        retest_volume = sum(b.volume for b in retest_bars) / len(retest_bars)
        if breakout_volume <= 0 or retest_volume >= breakout_volume:
            continue
        return level, kind, breakout_i, retest_extreme
    return None


def evaluate(s: Series, i: int, symbol: str, p: MomentumParams = MomentumParams(),
             relative: float | None = None) -> list[Signal]:
    if i < 30 or not tradable(s, i, p.cutoff):
        return []
    bar, atr, rvol, chop = s.bars[i], s.atr[i - 1], s.rvol[i], s.chop[i]
    if rvol is None or chop is None or chop >= p.max_chop:
        return []
    typical = median(b.high - b.low for b in s.bars[i - 10:i])
    expansion = (bar.high - bar.low) / typical if typical > 0 else 0.0
    if expansion < p.min_range_ratio:
        return []

    out = []
    for direction, sign in (("LONG", 1), ("SHORT", -1)):
        direct = _boundary(s, i, sign, p)
        retest = None if direct else _retest(s, i, sign, p)
        if not direct and not retest:
            continue
        if direct:
            level, kind = direct
            mode, anchor_extreme = "breakout", (bar.low if sign == 1 else bar.high)
            breakout_i = i
            required_rvol = p.min_rvol
        else:
            level, kind, breakout_i, anchor_extreme = retest
            mode = "first retest"
            required_rvol = p.retest_min_rvol
        if rvol < required_rvol:
            continue

        location = s.close_location(i) if sign == 1 else 1 - s.close_location(i)
        extension = sign * (bar.close - level) / atr
        recent = s.bars[max(s.day_start[i], i - 5):i + 1]
        origin = min(b.low for b in recent) if sign == 1 else max(b.high for b in recent)
        impulse = sign * (bar.close - origin) / atr
        di = sign * (s.pdi[i] - s.mdi[i])
        rsi = s.rsi[i] if sign == 1 else 100 - s.rsi[i]
        previous_rsi = s.rsi[i - 1] if sign == 1 else 100 - s.rsi[i - 1]
        vwap_slope = sign * (s.vwap[i] - s.vwap[max(s.day_start[i], i - 6)]) / atr
        ema_aligned = sign * (s.ema9[i] - s.ema21[i]) > 0
        ema_rising = sign * (s.ema9[i] - s.ema9[i - 1]) > 0
        if (location < p.min_close_location or extension > p.max_extension_atr
                or impulse > p.max_impulse_atr or not ema_aligned or not ema_rising
                or di <= 0 or sign * (bar.close - s.vwap[i]) <= 0
                or vwap_slope < -0.05 or not 50 < rsi <= p.max_rsi):
            continue

        far = anchor_extreme
        anchor = min(far, level) if sign == 1 else max(far, level)
        stop = anchor - sign * p.stop_buffer_atr * atr
        risk = sign * (bar.close - stop)
        if not 0 < risk <= p.max_risk_atr * atr:
            continue
        room, (t1, t2, t3) = room_and_targets(
            bar.close, risk, sign, resistance(s, i, bar.close, sign))
        if room < p.min_room_r:
            continue

        adx_rising = s.adx[i] >= s.adx[i - 1]
        hist = sign * s.macd_hist[i]
        hist_rising = hist > sign * s.macd_hist[i - 1]
        strength = sign * relative if relative is not None else None
        score = (
            12 + scale(location, p.min_close_location, 0.95, 8)
            + scale(expansion, 1.15, 2.5, 5)
            + (5 if mode == "first retest" else 3)
            + scale(rvol, required_rvol, 2.5, 12)
            + scale(s.adx[i], 12, 28, 5) + (3 if adx_rising else 0)
            + (6 if ema_aligned and ema_rising else 3)
            + scale(rsi, 50, 65, 6) + (3 if rsi > previous_rsi else 0)
            + (3 if hist > 0 and hist_rising else 0)
            + (3 if vwap_slope > 0 else 1)
            + (3 if strength is not None and strength > 0 else 0)
            + scale(min(room, 3), 1, 3, 8)
            + scale(1 - max(0.0, extension), 0, 0.7, 5)
        )
        if s.adx[i] < p.preferred_adx:
            score = min(score, 79)  # ADX supports the grade; it never blocks early expansion.
        side = "above" if sign == 1 else "below"
        event = (f"First retest held {kind} {level:.2f}" if mode == "first retest"
                 else f"Breakout {side} {kind} {level:.2f}")
        out.append(Signal(
            symbol, NAME, direction, min(score, 100), bar.start, bar.close, stop, t1, t2, t3,
            event=event,
            event_key=f"MOM:{s.day[i]}:{direction}:{level:.2f}:{mode.replace(' ', '_')}",
            event_time=s.bars[breakout_i].start,
            invalidation=f"5m close back {'below' if sign == 1 else 'above'} {level:.2f}",
            adx=s.adx[i], rvol=rvol, vwap=s.vwap[i], regime=regime(chop),
            reasons=[
                f"{mode.title()} of {kind}; confirmation range {expansion:.1f}x recent",
                f"Price {extension:.2f} ATR beyond level; VWAP slope {vwap_slope:.2f} ATR",
                f"EMA9/21 and DI aligned | RSI {s.rsi[i]:.0f}",
                f"RVOL {rvol:.2f} | ADX {s.adx[i]:.0f}{' rising' if adx_rising else ''}",
            ],
        ))
    return out
