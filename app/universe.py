"""Daily ranking for the additional Momentum Explosion universe."""
from __future__ import annotations

from statistics import median
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def _percentile_ranks(values: dict[str, float]) -> dict[str, float]:
    ordered = sorted(values.items(), key=lambda item: item[1])
    if len(ordered) <= 1:
        return {symbol: 1.0 for symbol in values}
    return {symbol: index / (len(ordered) - 1)
            for index, (symbol, _) in enumerate(ordered)}


def rank_dynamic_symbols(history: dict, symbol_by_key: dict[str, str],
                         candidates: list[str], limit: int = 30,
                         min_history_bars: int = 500) -> list[str]:
    """Rank by recent completed 5m traded value and candle range.

    Uses up to five recent trading dates. Candidates need 500 valid bars overall,
    at least 20 recent bars, and ₹5 crore median daily traded value.
    """
    if limit <= 0 or not candidates:
        return []
    turnover: dict[str, float] = {}
    movement: dict[str, float] = {}
    for key, symbol in symbol_by_key.items():
        if symbol not in candidates:
            continue
        valid = [bar for bar in history.get(key, []) if bar.volume > 0 and bar.close > 0]
        if len(valid) < min_history_bars:
            continue
        dates = sorted({bar.start.astimezone(IST).date() for bar in valid})[-5:]
        recent = [bar for bar in valid if bar.start.astimezone(IST).date() in dates]
        if len(recent) < 20:
            continue
        daily_value: dict[object, float] = {}
        for bar in recent:
            day = bar.start.astimezone(IST).date()
            daily_value[day] = daily_value.get(day, 0.0) + bar.close * bar.volume
        median_daily_value = median(daily_value.values())
        if median_daily_value < 50_000_000:  # ₹5 crore median cash turnover/day
            continue
        turnover[symbol] = median_daily_value
        movement[symbol] = median((bar.high - bar.low) / bar.close for bar in recent)
    if not turnover:
        return []
    liquidity_rank = _percentile_ranks(turnover)
    movement_rank = _percentile_ranks({s: movement[s] for s in turnover})
    score = {s: 0.65 * liquidity_rank[s] + 0.35 * movement_rank[s] for s in turnover}
    return sorted(score, key=lambda s: (score[s], turnover[s]), reverse=True)[:limit]
