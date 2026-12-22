from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, time

from app.engines.series import Series
from app.session import FIVE

MAJOR_LEVELS = ("PDH", "PDL", "PWH", "PWL")


@dataclass
class Signal:
    symbol: str
    engine: str             # MOMENTUM_EXPLOSION | VWAP_TREND_PULLBACK
    direction: str          # LONG | SHORT
    score: int
    candle_time: datetime   # start of the confirmation candle
    entry: float            # reference only: the confirmation close
    stop: float
    target1: float
    target2: float
    target3: float
    event: str
    event_key: str
    event_time: datetime
    invalidation: str
    adx: float
    rvol: float
    vwap: float
    reasons: list[str] = field(default_factory=list)
    secondary: str = ""
    regime: str = ""

    @property
    def grade(self) -> str:
        return "A+" if self.score >= 90 else "A" if self.score >= 80 else "B"

    def payload(self) -> dict:
        data = asdict(self)
        for name in ("candle_time", "event_time"):
            data[name] = data[name].isoformat()
        return data

    @classmethod
    def from_payload(cls, data: dict) -> "Signal":
        known = {f.name for f in fields(cls)}  # tolerate rows written by older releases
        data = {k: v for k, v in data.items() if k in known}
        for name in ("candle_time", "event_time"):
            data[name] = datetime.fromisoformat(data[name])
        return cls(**data)


def scale(value: float, low: float, high: float, points: int) -> int:
    if high == low:
        return points
    return round(points * max(0.0, min(1.0, (value - low) / (high - low))))


def tradable(s: Series, i: int, cutoff: time) -> bool:
    """Inside the entry window, not the day's first candle, inputs available."""
    return (i > s.day_start[i] and (s.local[i] + FIVE).time() <= cutoff
            and s.atr[i - 1] > 0 and s.chop[i] is not None)


def regime(chop: float) -> str:
    return "TRENDING" if chop < 38.2 else "DIRECTIONAL" if chop < 50 else "MIXED"


def resistance(s: Series, i: int, entry: float, sign: int) -> float | None:
    """Nearest known major level or recent swing ahead of the trade."""
    ahead = [v for k, v in s.levels(i).items() if k in MAJOR_LEVELS]
    ahead += [price for _, price in s.pivots(i, sign)]
    ahead = [v for v in ahead if sign * (v - entry) > 0]
    return min(ahead, key=lambda v: sign * (v - entry)) if ahead else None


def room_and_targets(entry: float, risk: float, sign: int, level: float | None):
    """Room in R, and 1R/2R/3R with T2/T3 pulled in to nearer structure."""
    room = sign * (level - entry) / risk if level is not None else float("inf")
    return room, tuple(entry + sign * risk * min(m, room) for m in (1, 2, 3))
