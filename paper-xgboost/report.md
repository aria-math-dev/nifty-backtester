# Paper trading, data to 2026-12-28

Predictor: xgboost. The momentum account is a separate baseline.

Virtual money only. No broker is connected and no order is sent anywhere.

Each account started with Rs 1,000,000 on 2026-12-28. The NIFTY 50 price index (no dividends) has no matching start and end observations yet.

NIFTY 50 total return over the same period is awaiting matching dates.

Share prices to 2026-12-28. NIFTY 50 price index to 2026-12-24. Total-return index to 2026-12-14.

| Account | Value | Last day | Since start | Worst fall |
|---|---|---|---|---|
| primary | 1,000,000 | +0.00% | +0.00% | 0.0% |
| turnover_limit_30 | 1,000,000 | +0.00% | +0.00% | 0.0% |
| rule_momentum | 1,000,000 | +0.00% | +0.00% | 0.0% |

## Held by turnover_limit_30

- nothing yet

## Orders for the next open: primary

Target weights: ULTRACEMCO 12.1%, BAJAJFINSV 11.8%, JIOFIN 10.9%, INDIGO 10.6%, TATASTEEL 10.0%, RELIANCE 9.7%, ADANIENT 9.6%, TCS 9.2%, TMPV 8.7%, SHRIRAMFIN 7.3%

## Orders for the next open: turnover_limit_30

Target weights: ULTRACEMCO 12.1%, BAJAJFINSV 11.8%, JIOFIN 10.9%, INDIGO 10.6%, TATASTEEL 10.0%, RELIANCE 9.7%, ADANIENT 9.6%, TCS 9.2%, TMPV 8.7%, SHRIRAMFIN 7.3%

One rebalance trades at most 60% of the account (30% one-way), so a larger gap closes over several.

## Orders for the next open: rule_momentum

Target weights: ADANIPORTS 11.5%, JSWSTEEL 11.4%, ICICIBANK 11.1%, BAJAJ-AUTO 11.0%, APOLLOHOSP 10.5%, ADANIENT 9.8%, ETERNAL 9.8%, TECHM 8.6%, TRENT 8.4%, BSE 8.1%

## Is anything drifting?

- Market readings outside what the models learned from (last 60 days): mkt_ret_21 (24% of days)
- Largest rise in missing inputs: 1.7% (rel_21)
- Rank correlation of logged scores with what followed: not yet known (0 signals old enough)

## The record

Signals logged: 1. Written after the next open: 0 (excluded from fills and scoring, including signals exactly at the open). Waiting for the next trading day to check: 1.
