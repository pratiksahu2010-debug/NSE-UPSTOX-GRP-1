"""Parse Upstox V3 full-feed candles and build closed 5-minute bars."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


@dataclass(frozen=True, slots=True)
class Candle:
    instrument_key: str
    start: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int


MinuteCandle = Candle


def _timestamp(raw) -> datetime:
    try:
        stamp = float(raw)
        seconds = stamp / 1000 if abs(stamp) >= 1e11 else stamp
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    except (TypeError, ValueError):
        value = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if value.tzinfo is None:
            raise ValueError("naive timestamp")
        return value.astimezone(timezone.utc)


def make_candle(key: str, start: datetime, o, h, low, close, volume) -> Candle | None:
    """Validate raw values; return None for anything malformed."""
    try:
        o, h, low, close, volume = float(o), float(h), float(low), float(close), float(volume)
    except (TypeError, ValueError, OverflowError):
        return None
    if not all(math.isfinite(v) for v in (o, h, low, close, volume)):
        return None
    if (min(o, h, low, close) <= 0 or volume < 0 or not volume.is_integer()
            or h < max(o, close, low) or low > min(o, close, h)):
        return None
    return Candle(key, start, o, h, low, close, int(volume))


def extract_minute_candles(instrument_key: str, feed) -> list[Candle]:
    """Every I1 row of one protobuf `Feed`, oldest first.

    Reads the decoded message directly: converting whole full-mode packets
    (depth, greeks, ...) to dicts costs far more CPU than the few fields used.
    Unset sub-messages read as empty, so equities (marketFF) and indices
    (indexFF) need no branching. Unset numbers read as zero.
    """
    full = feed.fullFeed
    rows = full.marketFF.marketOHLC.ohlc or full.indexFF.marketOHLC.ohlc
    out: dict[datetime, Candle] = {}
    for row in rows:
        if row.interval != "I1" or not row.ts:
            continue
        try:
            start = _timestamp(row.ts)
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        if start.second or start.microsecond:
            continue
        candle = make_candle(instrument_key, start, row.open, row.high, row.low, row.close, row.vol)
        if candle:
            out[start] = candle
    return [out[k] for k in sorted(out)]


def segment_statuses(response) -> dict[str, str]:
    """Segment -> status name from the `market_info` message."""
    statuses = response.marketInfo.segmentStatus
    if not statuses:
        return {}
    entry = response.marketInfo.DESCRIPTOR.fields_by_name["segmentStatus"].message_type
    names = entry.fields_by_name["value"].enum_type.values_by_number
    return {key: names[value].name if value in names else str(value)
            for key, value in statuses.items()}


class ClosedFiveMinuteBuilder:
    """Emit a 5m bar only when all five of its I1 minutes were observed.

    Anything incomplete is dropped here and repaired from the intraday REST API.
    """

    def __init__(self):
        self._bucket: dict[str, datetime] = {}
        self._minutes: dict[str, dict[datetime, Candle]] = {}
        self._done: dict[str, datetime] = {}

    def reset(self, key: str | None = None) -> None:
        for store in (self._bucket, self._minutes):
            store.clear() if key is None else store.pop(key, None)

    def on_minute(self, minute: Candle) -> list[Candle]:
        key = minute.instrument_key
        bucket = minute.start.replace(minute=minute.start.minute // 5 * 5, second=0, microsecond=0)
        if key in self._done and bucket <= self._done[key]:
            return []
        out: list[Candle] = []
        active = self._bucket.get(key)
        if active is not None and bucket < active:
            return []
        if active != bucket:
            bar = self._close(key)
            if bar:
                out.append(bar)
            self._bucket[key], self._minutes[key] = bucket, {}
        old = self._minutes[key].get(minute.start)
        if old:  # cumulative snapshots of the same minute
            minute = Candle(key, minute.start, old.open, max(old.high, minute.high),
                            min(old.low, minute.low), minute.close, max(old.volume, minute.volume))
        self._minutes[key][minute.start] = minute
        return out

    def flush(self, now: datetime, grace_seconds: float = 8.0) -> list[Candle]:
        """Close complete bars on the clock instead of waiting for the next tick."""
        out = []
        for key, bucket in list(self._bucket.items()):
            if (len(self._minutes[key]) == 5
                    and now >= bucket + timedelta(minutes=5, seconds=grace_seconds)):
                out.append(self._close(key))
                self.reset(key)
        return out

    def _close(self, key: str) -> Candle | None:
        bucket = self._bucket.get(key)
        minutes = self._minutes.get(key, {})
        if bucket is None or len(minutes) != 5:
            return None
        bars = [minutes[k] for k in sorted(minutes)]
        self._done[key] = bucket
        return Candle(key, bucket, bars[0].open, max(b.high for b in bars),
                      min(b.low for b in bars), bars[-1].close, sum(b.volume for b in bars))
