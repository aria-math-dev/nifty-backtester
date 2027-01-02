# Paper trading, data to 2027-01-01

Predictor: ensemble. The momentum account is a separate baseline.

Virtual money only. No broker is connected and no order is sent anywhere.

Each account started with Rs 1,000,000 on 2026-12-24. The NIFTY 50 price index (no dividends) has no matching start and end observations yet.

NIFTY 50 total return over the same period is awaiting matching dates.

Share prices to 2027-01-01. NIFTY 50 price index to 2026-12-30. Total-return index to 2026-12-14.

| Account | Value | Last day | Since start | Worst fall |
|---|---|---|---|---|
| primary | 1,000,652 | +0.07% | +0.07% | 0.7% |
| turnover_limit_30 | 1,000,059 | +0.05% | +0.01% | 0.4% |
| rule_momentum | 1,007,055 | -0.20% | +0.71% | 0.9% |

## Held by turnover_limit_30

- ASIANPAINT: 26 shares, Rs 63,726
- BAJAJ-AUTO: 4 shares, Rs 43,380
- COALINDIA: 211 shares, Rs 82,290
- INDIGO: 9 shares, Rs 47,700
- NESTLEIND: 40 shares, Rs 52,400
- NTPC: 219 shares, Rs 69,182
- ONGC: 405 shares, Rs 87,743
- SHRIRAMFIN: 49 shares, Rs 41,405
- TATASTEEL: 333 shares, Rs 51,682
- TMPV: 182 shares, Rs 45,090

## Is anything drifting?

- Market readings outside what the models learned from (last 60 days): none
- Largest rise in missing inputs: 3.3% (rel_21)
- Rank correlation of logged scores with what followed: not yet known (0 signals old enough)

## The record

Signals logged: 6. Written after the next open: 1 (excluded from fills and scoring, including signals exactly at the open). Waiting for the next trading day to check: 1.
