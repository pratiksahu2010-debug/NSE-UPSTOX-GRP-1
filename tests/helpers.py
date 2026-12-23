from datetime import date, datetime, timedelta

from app.session import IST
from app.upstox_feed import Candle

KEY = "NSE_EQ|TEST"


def sessions(n: int, end: date = date(2026, 12, 21)) -> list[date]:
    days, d = [], end
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    return days[::-1]


def bar(day: date, index: int, o, h, low, c, v=1000, key=KEY) -> Candle:
    start = datetime(day.year, day.month, day.day, 9, 15, tzinfo=IST) + timedelta(minutes=5 * index)
    return Candle(key, start, o, h, low, c, v)


def quiet_day(day: date, key=KEY) -> list[Candle]:
    """A flat 100-102 range day of 75 bars."""
    out = []
    for i in range(75):
        base = 101 + (0.6 if i % 4 < 2 else -0.6)
        out.append(bar(day, i, base, base + 0.4, base - 0.4, base, key=key))
    return out


def history(n=12, key=KEY) -> list[Candle]:
    return [b for d in sessions(n, date(2026, 12, 18)) for b in quiet_day(d, key)]


TODAY = date(2026, 12, 21)


def momentum_day(volume=4000) -> list[Candle]:
    """A steady climb inside the range, then a wide close through resistance."""
    closes = [100.5, 100.7, 100.9, 100.8, 101.1, 101.3, 101.2, 101.5, 101.7]
    out, prev = [], 100.4
    for i, c in enumerate(closes):
        out.append(bar(TODAY, i, prev, max(prev, c) + 0.1, min(prev, c) - 0.1, c))
        prev = c
    out.append(bar(TODAY, len(closes), prev, 102.65, prev - 0.05, 102.6, volume))
    return out


def pullback_day(resume_volume=2500) -> list[Candle]:
    """Legacy impulse-pullback fixture; no longer a valid VWAP-engine setup."""
    out, prev = [], 101.0
    rows = [(101.3, 2000), (101.6, 2000), (101.9, 2000), (102.3, 2500), (102.7, 2500),
            (103.1, 3000), (103.5, 3000), (103.9, 3000), (104.3, 3000),
            (104.7, 3000), (105.1, 3000), (105.5, 3000), (105.9, 3000),
            (105.6, 900), (105.3, 900), (105.0, 900), (105.85, resume_volume)]
    for i, (c, v) in enumerate(rows):
        out.append(bar(TODAY, i, prev, max(prev, c) + 0.1, min(prev, c) - 0.1, c, v))
        prev = c
    return out


def vwap_reclaim_day() -> list[Candle]:
    """Below VWAP -> strong reclaim -> quieter VWAP retest -> continuation."""
    rows = [
        (99.8, 1000), (99.7, 1000), (99.8, 1000), (99.7, 1000),
        (99.8, 1000), (99.7, 1000), (101.2, 5000),
        (100.7, 1300), (101.5, 3200),
    ]
    out, previous = [], 99.9
    for i, (close, volume) in enumerate(rows):
        high = max(previous, close) + (0.15 if i != 6 else 0.25)
        low = (min(previous, close) - 0.15) if i != 7 else 100.20
        out.append(bar(TODAY, i, previous, high, low, close, volume))
        previous = close
    return out
