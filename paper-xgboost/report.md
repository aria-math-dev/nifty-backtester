# Paper trading, data to 2027-01-01

Predictor: xgboost. The momentum account is a separate baseline.

Virtual money only. No broker is connected and no order is sent anywhere.

Each account started with Rs 1,000,000 on 2026-12-28. The NIFTY 50 price index (no dividends) has no matching start and end observations yet.

NIFTY 50 total return over the same period is awaiting matching dates.

Share prices to 2027-01-01. NIFTY 50 price index to 2026-12-30. Total-return index to 2026-12-14.

| Account | Value | Last day | Since start | Worst fall |
|---|---|---|---|---|
| primary | 993,219 | -0.24% | -0.68% | 1.3% |
| turnover_limit_30 | 995,927 | -0.15% | -0.41% | 0.8% |
| rule_momentum | 1,004,245 | -0.10% | +0.42% | 0.9% |

## Held by turnover_limit_30

- ADANIENT: 26 shares, Rs 58,162
- BAJAJFINSV: 39 shares, Rs 70,391
- INDIGO: 12 shares, Rs 63,600
- JIOFIN: 326 shares, Rs 65,637
- MARUTI: 4 shares, Rs 52,000
- RELIANCE: 48 shares, Rs 59,074
- SHRIRAMFIN: 51 shares, Rs 43,095
- TATASTEEL: 394 shares, Rs 61,149
- TCS: 23 shares, Rs 57,638
- TMPV: 218 shares, Rs 54,010

## Is anything drifting?

- Market readings outside what the models learned from (last 60 days): none
- Largest rise in missing inputs: 3.3% (rel_21)
- Rank correlation of logged scores with what followed: not yet known (0 signals old enough)

## The record

Signals logged: 5. Written after the next open: 1 (excluded from fills and scoring, including signals exactly at the open). Waiting for the next trading day to check: 1.
