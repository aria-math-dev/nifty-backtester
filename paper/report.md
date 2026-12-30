# Paper trading, data to 2026-12-29

Predictor: ensemble. The momentum account is a separate baseline.

Virtual money only. No broker is connected and no order is sent anywhere.

Each account started with Rs 1,000,000 on 2026-12-24. The NIFTY 50 price index (no dividends) has no matching start and end observations yet.

NIFTY 50 total return over the same period is awaiting matching dates.

Share prices to 2026-12-29. NIFTY 50 price index to 2026-12-28. Total-return index to 2026-12-14.

| Account | Value | Last day | Since start | Worst fall |
|---|---|---|---|---|
| primary | 995,191 | -0.47% | -0.48% | 0.5% |
| turnover_limit_30 | 997,095 | -0.29% | -0.29% | 0.3% |
| rule_momentum | 1,002,671 | -0.06% | +0.27% | 0.1% |

## Held by turnover_limit_30

- ASIANPAINT: 26 shares, Rs 63,700
- BAJAJ-AUTO: 4 shares, Rs 41,748
- COALINDIA: 211 shares, Rs 80,644
- INDIGO: 9 shares, Rs 47,700
- NESTLEIND: 40 shares, Rs 51,556
- NTPC: 219 shares, Rs 69,423
- ONGC: 405 shares, Rs 87,480
- SHRIRAMFIN: 49 shares, Rs 41,777
- TATASTEEL: 333 shares, Rs 52,597
- TMPV: 182 shares, Rs 45,009

## Is anything drifting?

- Market readings outside what the models learned from (last 60 days): mkt_ret_21 (24% of days)
- Largest rise in missing inputs: 1.7% (rel_21)
- Rank correlation of logged scores with what followed: not yet known (0 signals old enough)

## The record

Signals logged: 3. Written after the next open: 1 (excluded from fills and scoring, including signals exactly at the open). Waiting for the next trading day to check: 1.
