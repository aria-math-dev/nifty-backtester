# Paper trading, data to 2026-12-30

Predictor: xgboost. The momentum account is a separate baseline.

Virtual money only. No broker is connected and no order is sent anywhere.

Each account started with Rs 1,000,000 on 2026-12-28. The NIFTY 50 price index (no dividends) has no matching start and end observations yet.

NIFTY 50 total return over the same period is awaiting matching dates.

Share prices to 2026-12-30. NIFTY 50 price index to 2026-12-29. Total-return index to 2026-12-14.

| Account | Value | Last day | Since start | Worst fall |
|---|---|---|---|---|
| primary | 987,186 | -1.28% | -1.28% | 1.3% |
| turnover_limit_30 | 992,447 | -0.76% | -0.76% | 0.8% |
| rule_momentum | 990,952 | -0.90% | -0.90% | 0.9% |

## Held by turnover_limit_30

- ADANIENT: 26 shares, Rs 58,669
- BAJAJFINSV: 39 shares, Rs 70,968
- INDIGO: 12 shares, Rs 64,356
- JIOFIN: 326 shares, Rs 64,339
- MARUTI: 4 shares, Rs 51,208
- RELIANCE: 48 shares, Rs 58,594
- SHRIRAMFIN: 51 shares, Rs 41,718
- TATASTEEL: 394 shares, Rs 61,098
- TCS: 23 shares, Rs 55,945
- TMPV: 218 shares, Rs 54,380

## Is anything drifting?

- Market readings outside what the models learned from (last 60 days): mkt_ret_21 (24% of days)
- Largest rise in missing inputs: 1.7% (rel_21)
- Rank correlation of logged scores with what followed: not yet known (0 signals old enough)

## The record

Signals logged: 3. Written after the next open: 1 (excluded from fills and scoring, including signals exactly at the open). Waiting for the next trading day to check: 1.
