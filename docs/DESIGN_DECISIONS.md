# Design decisions

## Time and execution

A signal has two dates. The signal date identifies the market close used for its inputs.
The recorded timestamp identifies when the decision was ready. The following observed session
sets the cutoff at 09:15 in Asia/Kolkata. A decision at the cutoff is already too late.
Unknown next sessions stay pending. After a missed rebalance the next eligible close can set
a fresh target. A missing recorded session stops the replay.

This convention handles ordinary weekends and holidays. Special trading hours or a missing
intervening session would require a verified exchange calendar. The existing daily simulator
also approximates locked markets from a full day's price range. This is a retrospective fill
assumption, so an order-book replay could differ.

## Portfolio construction

A zero sample deviation would give inverse-volatility weighting an infinite allocation.
Filter unmeasurable risks before selection. A negative marginal contribution makes a square
root update invalid in risk parity. Use a positive quadratic root for each coordinate
and check convergence. Fail visibly if the alternative solver cannot converge.

## Storage and provenance

Parquet remains the research matrix format. The append-only signal log and original
account history remain the source for local inspection. SQLite stores an indexed copy
and rejects changes to previously imported lines, including the last one. A brand-new
database depends on the provenance of its first snapshot. Keep the old database when investigating a mismatch.

## Scope of optimisation

Parsing typed quotes reduces allocation without introducing threads or changing execution order.
Dense quote storage still grows with both symbols and sessions. The synthetic benchmark
measures one year. Profile a longer universe before adopting a sparse or parallel engine.
