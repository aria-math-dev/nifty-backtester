# Paper trading, data to 2026-12-31

Predictor: xgboost. The momentum account is a separate baseline.

Virtual money only. No broker is connected and no order is sent anywhere.

Each account started with Rs 1,000,000 on 2026-12-28. The NIFTY 50 price index (no dividends) has no matching start and end observations yet.

NIFTY 50 total return over the same period is awaiting matching dates.

Share prices to 2026-12-31. NIFTY 50 price index to 2026-12-30. Total-return index to 2026-12-14.

| Account | Value | Last day | Since start | Worst fall |
|---|---|---|---|---|
| primary | 995,611 | +0.85% | -0.44% | 1.3% |
| turnover_limit_30 | 997,464 | +0.51% | -0.25% | 0.8% |
| rule_momentum | 1,005,282 | +1.45% | +0.53% | 0.9% |

## Held by turnover_limit_30

- ADANIENT: 26 shares, Rs 58,461
- BAJAJFINSV: 39 shares, Rs 71,085
- INDIGO: 12 shares, Rs 64,620
- JIOFIN: 326 shares, Rs 65,164
- MARUTI: 4 shares, Rs 51,512
- RELIANCE: 48 shares, Rs 59,088
- SHRIRAMFIN: 51 shares, Rs 42,932
- TATASTEEL: 394 shares, Rs 61,779
- TCS: 23 shares, Rs 57,935
- TMPV: 218 shares, Rs 53,715

## Is anything drifting?

- Market readings outside what the models learned from (last 60 days): mkt_ret_21 (24% of days)
- Largest rise in missing inputs: 1.7% (rel_21)
- Rank correlation of logged scores with what followed: not yet known (0 signals old enough)

## The record

Signals logged: 4. Written after the next open: 1 (excluded from fills and scoring, including signals exactly at the open). Waiting for the next trading day to check: 1.
