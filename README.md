# NSE Group 1 Hunter (signal only)

Momentum Explosion and VWAP Reclaim on completed 5-minute candles. No order placement.

## Engines

**Momentum Explosion** - primary setup is tight consolidation -> range expansion -> confirmed breakout. If the breakout candle is extended, the engine waits for the first controlled retest: the old boundary must hold, retest volume must contract, and a completed continuation candle must close through the retest swing. Direct breakout entries remain available when the breakout candle itself is strong and not overextended.

Core checks: confirmed swing/consolidation boundary, breakout candle quality and range expansion, same-time-slot RVOL, EMA9/21 alignment and EMA9 slope, price on the correct side of VWAP with a non-negative VWAP slope, directional DI and RSI above 50 (mirrored for shorts), ATR-based extension and stop, and at least 1.5R structural room. ADX and MACD histogram support scoring but do not block an early expansion solely because ADX has not yet risen above 20.

**VWAP Reclaim** - the old impulse-pullback setup is replaced by a reclaim-and-hold sequence. A completed candle must cross and close through VWAP; the next candle must retest the VWAP zone on lower volume and hold the reclaimed side; the following completed candle must break the retest swing in the reclaim direction.

Core checks: flat-to-rising VWAP slope for longs (mirrored for shorts), no excessive recent VWAP whipsaws, EMA9 slope and price relative to EMA21, DI direction, RSI above 50 and rising (mirrored for shorts), continuation volume, ATR-based structural stop, and at least 1.5R room. ADX is supportive rather than a rigid high-threshold gate. A VWAP touch or one-candle cross alone never triggers a signal.

## Common rules

- 5-minute completed candles only; no lookahead.
- CALL/PUT direction is represented internally as LONG/SHORT on the underlying.
- Score 0-100: B 65-79, A 80-89, A+ 90+.
- Opposite engine directions on the same candle produce no primary signal.
- Signal-only: no order execution.
- Existing feed, database, Telegram, cooldown, and runtime architecture are unchanged.

Thresholds are starting values, not validated profitability claims. Backtest and paper trade before relying on them. The current replay uses underlying candles, not actual option contract premiums; CE/PE spread, liquidity, slippage, and round-trip costs still require separate validation.

## Dynamic Momentum Universe

The original core watchlist remains active. At startup/daily refresh, the app warms a broader curated F&O candidate pool using completed 5-minute history, ranks candidates by recent traded-value liquidity and candle-range activity, and selects up to 30 additional symbols. These additions run **Momentum Explosion only**; VWAP Reclaim remains on the core watchlist. The selection is stable for the session and recalculated at the next daily refresh. Candidates without a current instrument or sufficient history are skipped. Check `/health` for `dynamic_momentum_symbols`, `dynamic_momentum_count`, and `dynamic_candidates_skipped`.

This ranking is a screening heuristic, not a profitability claim. It uses underlying cash-market candles; option-contract liquidity/spread still needs separate checks.

## Data path

Upstox Market Data Feed V3 (protobuf) -> I1 minutes -> closed 5m bars -> engines -> Postgres outbox -> Telegram. Missed candles are refetched from the intraday REST API.

Upstox allows **2 feed connections per user** (standard plan) and, in full mode alone, 2000 instruments. Other bots on the same Upstox account count towards the 2.

## Deploy

1. Generate an Upstox **Analytics Token**.
2. Set the variables in `.env.example` in Render. `DATABASE_URL` needs `sslmode=require`.
3. Deploy, then check `/health`: `service` = `ready`, `warmed_instruments` = `resolved_instruments`, `upstox.decode_errors` = 0.

Optional GitHub variable `SERVICE_URL` sets the keep-alive target. Render's free plan can sleep or restart; an always-on instance is recommended.

## Test

```bash
pip install -r requirements-dev.txt
pytest -q
```

## Backtest

```sql
\\copy (SELECT instrument_key AS symbol, candle_start AS start, open,high,low,close,volume FROM nse_trend_continuation_hunter.candles ORDER BY 1,2) TO 'candles.csv' CSV HEADER
```
```bash
python -m app.backtest candles.csv --cost-bps 10
```

Underlying only; cooldown and daily limits are not modelled.
