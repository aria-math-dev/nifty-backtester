# Paper trading, data to 2026-12-29

Predictor: xgboost. The momentum account is a separate baseline.

Virtual money only. No broker is connected and no order is sent anywhere.

Each account started with Rs 1,000,000 on 2026-12-28. The NIFTY 50 price index (no dividends) has no matching start and end observations yet.

NIFTY 50 total return over the same period is awaiting matching dates.

Share prices to 2026-12-29. NIFTY 50 price index to 2026-12-28. Total-return index to 2026-12-14.

| Account | Value | Last day | Since start | Worst fall |
|---|---|---|---|---|
| primary | 1,000,000 | +0.00% | +0.00% | 0.0% |
| turnover_limit_30 | 1,000,000 | +0.00% | +0.00% | 0.0% |
| rule_momentum | 1,000,000 | +0.00% | +0.00% | 0.0% |

## Held by turnover_limit_30

- nothing yet

## Orders for the next open: primary

Target weights: BAJAJFINSV 11.8%, JIOFIN 10.9%, INDIGO 10.9%, MARUTI 10.7%, TATASTEEL 10.3%, ADANIENT 9.9%, RELIANCE 9.9%, TCS 9.4%, TMPV 8.9%, SHRIRAMFIN 7.3%

## Orders for the next open: turnover_limit_30

Target weights: BAJAJFINSV 11.8%, JIOFIN 10.9%, INDIGO 10.9%, MARUTI 10.7%, TATASTEEL 10.3%, ADANIENT 9.9%, RELIANCE 9.9%, TCS 9.4%, TMPV 8.9%, SHRIRAMFIN 7.3%

One rebalance trades at most 60% of the account (30% one-way), so a larger gap closes over several.

## Orders for the next open: rule_momentum

Target weights: TITAN 11.3%, ADANIPORTS 11.1%, JSWSTEEL 11.0%, ICICIBANK 10.7%, BAJAJ-AUTO 10.6%, APOLLOHOSP 10.2%, ADANIENT 9.5%, ETERNAL 9.5%, TRENT 8.1%, BSE 7.9%

## Is anything drifting?

- Market readings outside what the models learned from (last 60 days): mkt_ret_21 (24% of days)
- Largest rise in missing inputs: 1.7% (rel_21)
- Rank correlation of logged scores with what followed: not yet known (0 signals old enough)

## The record

Signals logged: 2. Written after the next open: 1 (excluded from fills and scoring, including signals exactly at the open). Waiting for the next trading day to check: 1.
