# 2.0.0

## Websocket
- Protobuf is read directly; the full-packet dict conversion is gone.
- HTTP 429 on authorize waits at least 60 s; decode errors are counted in /health.

## Engines
- Removed ORB and Liquidity Sweep; added Momentum Explosion and VWAP Trend Pullback.

## Fixes
- A symbol whose warm-up failed stayed dead all day; history is now retried.
- Saving warm-up candles blocked the live feed from starting; now in the background.
- A crashed worker task left the service not ready; the runtime is now rebuilt.
- A database error while publishing lost the signal; now retried 3 times.
- Concurrent feed/repair evaluation of one candle is prevented.
- Custom watchlists above 70 symbols were silently cut (limit now 100).
- Holidays no longer trigger repeated repair requests.
- Unsent old alerts are marked EXPIRED instead of staying PENDING.
- Keep-alive covered only to 15:30 IST and could exceed its own timeout.
