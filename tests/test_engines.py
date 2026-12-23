from app.engines import Series, Signal, scan
from app.engines import momentum, vwap_pullback
from tests.helpers import history, momentum_day, pullback_day, vwap_reclaim_day


def last(bars):
    return Series(bars), len(bars) - 1


def test_momentum_long_breakout():
    (s,) = momentum.evaluate(*last(history() + momentum_day()), "T")
    assert s.direction == "LONG" and s.stop < s.entry < s.target1 <= s.target2 <= s.target3
    assert s.event_key.startswith("MOM:2026-12-21:LONG:")


def test_momentum_requires_volume_and_entry_window():
    assert momentum.evaluate(*last(history() + momentum_day(volume=1100)), "T") == []
    early = momentum.MomentumParams(cutoff=__import__("datetime").time(9, 30))
    assert momentum.evaluate(*last(history() + momentum_day()), "T", early) == []


def test_vwap_reclaim_and_first_retest():
    bars = history() + vwap_reclaim_day()
    series, i = last(bars)
    signals = vwap_pullback.evaluate(series, i, "T")
    r, t = i - 2, i - 1
    sign = 1
    atr = series.atr[i - 1]
    diagnostics = {
        "prev_side": bars[r - 1].close - series.vwap[r - 1],
        "reclaim_side": bars[r].close - series.vwap[r],
        "retest_low": bars[t].low, "retest_vwap": series.vwap[t],
        "retest_close": bars[t].close, "retest_high": bars[t].high,
        "confirm_close": bars[i].close, "tol": 0.30 * atr, "atr": atr,
        "vwap_slope": (series.vwap[i] - series.vwap[max(series.day_start[i], i - 6)]) / atr,
        "chop": series.chop[i], "rvol": series.rvol[i],
        "di": series.pdi[i] - series.mdi[i], "rsi": series.rsi[i],
        "prior_rsi": series.rsi[i - 1], "ema9": series.ema9[i],
        "ema21": series.ema21[i], "ema9_prev": series.ema9[i - 1],
        "close_vwap": bars[i].close - series.vwap[i],
    }
    assert signals, repr(diagnostics)
    (s,) = signals
    assert s.direction == "LONG" and s.stop < s.entry < s.target1
    assert s.event_key.startswith("VWAP:2026-12-21:LONG:")


def test_vwap_rejects_old_impulse_pullback_without_reclaim():
    assert vwap_pullback.evaluate(*last(history() + pullback_day()), "T") == []


def test_vwap_reclaim_waits_for_continuation():
    bars = history() + vwap_reclaim_day()[:-1]
    assert vwap_pullback.evaluate(*last(bars), "T") == []


def test_no_lookahead():
    """Backtest (full series) and live (truncated series) must agree."""
    bars = history() + momentum_day()
    i = len(bars) - 1
    live = scan(Series(bars), i, "T")
    replay = scan(Series(bars + [bars[-1].__class__(
        bars[-1].instrument_key, bars[-1].start.replace(minute=(bars[-1].start.minute + 5) % 60),
        1, 2, 1, 2, 1)]), i, "T")
    assert live is not None and replay is not None
    assert (live.event_key, live.score, live.stop) == (replay.event_key, replay.score, replay.stop)


def test_quiet_market_is_silent():
    bars = history(14)
    series = Series(bars)
    assert all(scan(series, i, "T") is None for i in range(500, len(bars)))


def test_payload_round_trip_ignores_legacy_fields():
    s = scan(*last(history() + momentum_day()), "T")
    assert Signal.from_payload({**s.payload(), "major": True}) == s


def test_backtest_replays_engines():
    from app.backtest import report, run
    from tests.helpers import TODAY, bar
    bars = history() + momentum_day() + [bar(TODAY, i, 102.7, 108.0, 102.6, 107.8) for i in range(10, 14)]
    trades = run({"T": bars})
    assert [t["reason"] for t in trades] == ["TARGET2"]
    assert report(trades)["all"]["trades"] == 1
