# How the numbers are worked out

Each line here is what the code does. Where they disagree, the code is right and this file has a bug.

## A day

A rule sees the day's close and asks for a share of the money to hold, from 0 to 1. The order fills at
the next day's open. Nothing is borrowed or sold short.

1. Cash grows by `(1 + rf)^(d / 365.25)` and units by `(1 + dividend)^(d / 365.25)`, where `d` is the
   number of calendar days since the last bar.
2. If the share held differs from the share asked for by more than 5 points, or the rule is going all
   the way in from nothing or all the way out, trade. A buy pays `open × (1 + slippage)` plus the buy
   charge. A sale gets `open × (1 − slippage)` less the sell charge.
3. Value is `cash + units × close`.

The money starts at 1. Scoring starts after 504 bars, so every rule is compared on the same days.

By default each buy and sale costs 0.10% with 0.05% slippage. These are placeholders, not a broker's
schedule. The page and the daily report use a 6.5% risk-free rate and assume a 1.3% dividend yield;
the program uses zero for both unless told (`--rf`, `--div-yield`).

## Rules

| Rule | Share asked for |
| --- | --- |
| Buy and hold | 1 |
| SMA 50/200 | 1 while the 50-day average of closes is above the 200-day average, else 0 |
| Momentum 126 | 1 while today's close is above the close 126 bars ago, else 0 |
| Walk-forward SMA | Every 126 bars, the pair with the best Sharpe on the last 504 bars |
| Fixed mix | A constant share equal to Walk-forward's average share in the market |

Walk-forward tries 15 pairs: fast 5, 10, 20 or 50 against slow 50, 100, 150 or 200, fast below slow.
The first 200 of the 504 bars warm the averages up, so each choice rests on 304 days.

**Fixed mix is a yardstick, not a rule anyone could have followed.** Its share is only known at the end.
It answers one question: did the timing add anything beyond being in the market that much?

## Figures

`V` is the value, `n` the number of daily returns, `years` the calendar days divided by 365.25, and
`m = n / years`. The excess return is the day's return less what cash earned over the same days.

| Figure | Formula |
| --- | --- |
| Return | `V_end / V_start − 1` |
| CAGR | `(V_end / V_start)^(1 / years) − 1` |
| Volatility | sample deviation of daily returns `× √m` |
| Sharpe | mean excess / sample deviation of excess `× √m` |
| Sharpe "+/-" | `√((1 + Sharpe² / 2) / years)`, an approximation |
| Sortino | mean excess / `√(mean of min(excess, 0)²)` `× √m` |
| Max fall | largest `1 − V / highest V so far` |
| Calmar | CAGR / max fall |
| VaR95, CVaR95 | the worst 5% of days: the mildest of them, and their average |
| Worst day | the largest one-day loss |
| Skew, kurtosis | `m3 / m2^1.5` and `m4 / m2² − 3` of daily returns, `mk` being the k-th central moment |
| Turnover | value traded as a share of the portfolio, per year |
| Beta, alpha | slope of excess returns on buy and hold's; mean left over `× m` |
| Tracking error | sample deviation of (daily return − buy and hold's) `× √m` |
| Info ratio | mean of that difference / its sample deviation `× √m` |

The dashboard leaves CAGR, Sharpe, Sortino and Calmar blank for ranges under a year.

## Is it luck?

**Interval against buy and hold.** A block bootstrap: 2,000 rebuilt histories made of 20-day blocks,
wrapping round at the end, taking the same days for both series. The range printed is the middle 95% of
the Sharpe differences. If it includes zero, the difference could be chance. The dashboard shows the
same range for whatever dates and costs are picked, worked out by the same code.

**Best of many pairs (`--grid`).** Trying 15 pairs and keeping the best flatters it. The expected best
of `N` tries with no skill is `sd × ((1 − γ) Φ⁻¹(1 − 1/N) + γ Φ⁻¹(1 − 1/(N e)))`, with `sd` the spread
of the Sharpe ratios tried and `γ` Euler's constant. The chance the winner truly beats that allows for
skew and fat tails (deflated Sharpe, Bailey and López de Prado, 2014). It is approximate, because the
15 pairs are far from independent.

## Tax (`--tax` only, the dashboard leaves it out)

Oldest units are sold first. Held over 365 days is long term, taxed at 13% above ₹1.25 lakh a year;
shorter is taxed at 20.8%. Both include cess. The year runs April to March. Short-term losses can offset
long-term gains, not the reverse, and are carried forward without limit (the real limit is 8 years).
The bill is paid from cash, then by selling. Whatever is still held at the end is taxed as if sold.
The allowance assumes ₹1,00,000 to start (`--capital`). Cash interest and dividends are not taxed as
income; reinvested dividends are taxed only as part of the gain when sold.

## Volatility sizing (`--sizing`)

The rule's share is multiplied by `min(1, 10% / yearly volatility of the last 20 days)`.
