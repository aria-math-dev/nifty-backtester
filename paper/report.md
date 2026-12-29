# Paper trading, data to 2026-12-28

Predictor: ensemble. The momentum account is a separate baseline.

Virtual money only. No broker is connected and no order is sent anywhere.

Each account started with Rs 1,000,000 on 2026-12-24. The NIFTY 50 price index (no dividends) has no matching start and end observations yet.

NIFTY 50 total return over the same period is awaiting matching dates.

Share prices to 2026-12-28. NIFTY 50 price index to 2026-12-24. Total-return index to 2026-12-14.

| Account | Value | Last day | Since start | Worst fall |
|---|---|---|---|---|
| primary | 999,880 | -0.01% | -0.01% | 0.0% |
| turnover_limit_30 | 1,000,013 | +0.00% | +0.00% | 0.0% |
| rule_momentum | 1,003,271 | +0.33% | +0.33% | 0.0% |

## Held by turnover_limit_30

- ASIANPAINT: 26 shares, Rs 64,425
- BAJAJ-AUTO: 4 shares, Rs 41,360
- COALINDIA: 211 shares, Rs 81,182
- INDIGO: 9 shares, Rs 47,637
- NESTLEIND: 40 shares, Rs 51,736
- NTPC: 219 shares, Rs 69,861
- ONGC: 405 shares, Rs 87,885
- SHRIRAMFIN: 49 shares, Rs 42,238
- TATASTEEL: 333 shares, Rs 52,800
- TMPV: 182 shares, Rs 45,427

## Is anything drifting?

- Market readings outside what the models learned from (last 60 days): mkt_ret_21 (24% of days)
- Largest rise in missing inputs: 1.7% (rel_21)
- Rank correlation of logged scores with what followed: not yet known (0 signals old enough)

## The record

Signals logged: 2. Written after the next open: 0 (excluded from fills and scoring, including signals exactly at the open). Waiting for the next trading day to check: 1.
