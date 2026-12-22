# NSE Group 1 Hunter (signal only)

Momentum Explosion and VWAP Trend Pullback on closed 5-minute candles. No order placement.

## Engines
**Momentum Explosion** - fresh close through a confirmed swing or consolidation boundary.
Hard rules: ATR buffer, close near the extreme, range >= 1.2x recent, EMA9/21 and DI aligned,
MACD histogram expanding, RSI beyond 50 and not above 85/below 15, same-slot RVOL >= 1.5,
CHOP < 61.8, extension <= 1 ATR, room >= 1.5R. ADX below 20 caps the grade at B.

**VWAP Trend Pullback** - impulse (>= 2 ATR), pullback of at least 2 candles to EMA/VWAP
(<= 70% of the impulse), then the first close through the pullback's local swing.
Hard rules: VWAP side and slope, no recent EMA cross, DI aligned, ADX >= 18, RSI turning,
CHOP < 61.8, room >= 1.5R. Relative strength vs NIFTY 50 adds score, never vetoes.

Score 0-100: B 65-79, A 80-89, A+ 90+. Momentum owns a candle both engines qualify on;
opposite directions send nothing. Cooldown 30 min, at most 3 signals per symbol per day,
no entries after 15:00.

All thresholds are **unvalidated starting values** (`app/engines/*.py`). Backtest and paper
trade before relying on them.

## Data path
Upstox Market Data Feed V3 (protobuf) -> I1 minutes -> closed 5m bars -> engines ->
Postgres outbox -> Telegram. Missed candles are refetched from the intraday REST API.

Upstox allows **2 feed connections per user** (standard plan) and, in full mode alone,
2000 instruments. Other bots on the same Upstox account count towards the 2.

## Deploy
1. Generate an Upstox **Analytics Token**.
2. Set the variables in `.env.example` in Render. `DATABASE_URL` needs `sslmode=require`.
3. Replace the whole repository with these files (old engine files must be deleted).
4. Deploy, then check `/health`: `service` = `ready`, `warmed_instruments` = `resolved_instruments`,
   `upstox.decode_errors` = 0.

Optional GitHub variable `SERVICE_URL` sets the keep-alive target. Render's free plan can
sleep or restart; an always-on instance is recommended.

## Test
```bash
pip install -r requirements-dev.txt
pytest -q
```

## Backtest
```sql
\copy (SELECT instrument_key AS symbol, candle_start AS start, open,high,low,close,volume FROM nse_trend_continuation_hunter.candles ORDER BY 1,2) TO 'candles.csv' CSV HEADER
```
```bash
python -m app.backtest candles.csv --cost-bps 10
```
Underlying only; cooldown and daily limits are not modelled.

## Not covered from the specification
Option contract selection and liquidity/spread checks, sector-index relative strength,
exchange holiday/special-session calendar (holidays come from feed status; special sessions
such as Muhurat are not evaluated), and trailing-stop or invalidation follow-up alerts.
