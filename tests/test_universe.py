from datetime import datetime, timedelta, timezone

from app.config import DEFAULT_WATCHLIST_SYMBOLS, DYNAMIC_MOMENTUM_CANDIDATES, Settings
from app.universe import rank_dynamic_symbols
from app.upstox_feed import Candle


def test_default_universe_has_exactly_70_unique_symbols():
    assert len(DEFAULT_WATCHLIST_SYMBOLS) == 70
    assert len(set(DEFAULT_WATCHLIST_SYMBOLS)) == 70
    assert "LTM" in DEFAULT_WATCHLIST_SYMBOLS
    assert "LTIM" not in DEFAULT_WATCHLIST_SYMBOLS
    assert "COCHINSHIP" in DEFAULT_WATCHLIST_SYMBOLS
    assert "ACC" not in DEFAULT_WATCHLIST_SYMBOLS
    assert set(("RELIANCE", "HDFCBANK", "ICICIBANK", "SBIN", "INFY", "TCS")) <= set(
        DEFAULT_WATCHLIST_SYMBOLS
    )


def test_settings_default_to_70_symbols():
    cfg = Settings(_env_file=None)
    assert cfg.max_symbols == 100
    assert len(cfg.symbols) == 70


def test_max_symbols_can_deliberately_reduce_universe():
    cfg = Settings(_env_file=None, max_symbols=16)
    assert len(cfg.symbols) == 16


def test_custom_watchlist_is_deduplicated_and_normalized():
    cfg = Settings(
        _env_file=None,
        watchlist_symbols="reliance, HDFCBANK,RELIANCE, infy ",
    )
    assert cfg.symbols == ["HDFCBANK", "INFY", "RELIANCE"]


def test_dynamic_candidate_pool_is_unique_and_outside_core():
    cfg = Settings(_env_file=None)
    assert len(DYNAMIC_MOMENTUM_CANDIDATES) == 60
    assert len(set(DYNAMIC_MOMENTUM_CANDIDATES)) == 60
    assert not (set(cfg.symbols) & set(cfg.dynamic_candidate_symbols))
    assert cfg.dynamic_symbol_count == 30


def test_dynamic_rank_prefers_liquid_candidates_and_skips_thin_history():
    start = datetime(2026, 12, 1, 3, 45, tzinfo=timezone.utc)
    history = {"LOW": [], "HIGH": [], "THIN": []}
    for day in range(5):
        for slot in range(5):
            stamp = start + timedelta(days=day, minutes=5 * slot)
            history["LOW"].append(Candle("LOW", stamp, 100, 100.5, 99.5, 100, 200000))
            history["HIGH"].append(Candle("HIGH", stamp, 100, 102, 99, 101, 2000000))
            if day == 4 and slot == 0:
                history["THIN"].append(Candle("THIN", stamp, 100, 101, 99, 100, 10))
    selected = rank_dynamic_symbols(history, {"LOW": "LOW", "HIGH": "HIGH", "THIN": "THIN"},
                                    ["LOW", "HIGH", "THIN"], limit=2, min_history_bars=20)
    assert selected == ["HIGH", "LOW"]
    assert "THIN" not in selected
