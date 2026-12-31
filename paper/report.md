# Paper trading, data to 2026-12-30

Predictor: ensemble. The momentum account is a separate baseline.

Virtual money only. No broker is connected and no order is sent anywhere.

Each account started with Rs 1,000,000 on 2026-12-24. The NIFTY 50 price index (no dividends) has no matching start and end observations yet.

NIFTY 50 total return over the same period is awaiting matching dates.

Share prices to 2026-12-30. NIFTY 50 price index to 2026-12-29. Total-return index to 2026-12-14.

| Account | Value | Last day | Since start | Worst fall |
|---|---|---|---|---|
| primary | 992,566 | -0.26% | -0.74% | 0.7% |
| turnover_limit_30 | 995,516 | -0.16% | -0.45% | 0.4% |
| rule_momentum | 993,840 | -0.88% | -0.62% | 0.9% |

## Held by turnover_limit_30

- ASIANPAINT: 26 shares, Rs 62,917
- BAJAJ-AUTO: 4 shares, Rs 41,600
- COALINDIA: 211 shares, Rs 81,235
- INDIGO: 9 shares, Rs 48,267
- NESTLEIND: 40 shares, Rs 51,604
- NTPC: 219 shares, Rs 68,394
- ONGC: 405 shares, Rs 88,918
- SHRIRAMFIN: 49 shares, Rs 40,082
- TATASTEEL: 333 shares, Rs 51,638
- TMPV: 182 shares, Rs 45,400

## Is anything drifting?

- Market readings outside what the models learned from (last 60 days): mkt_ret_21 (24% of days)
- Largest rise in missing inputs: 1.7% (rel_21)
- Rank correlation of logged scores with what followed: not yet known (0 signals old enough)

## The record

Signals logged: 4. Written after the next open: 1 (excluded from fills and scoring, including signals exactly at the open). Waiting for the next trading day to check: 1.
