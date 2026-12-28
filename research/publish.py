"""Export what the dashboard draws: derived series only, from the saved runs.

    python -m research.publish      # research/reports/page.json

It reads what `research.evaluate` saved, so nothing is re-run or re-chosen. No index series but the
NIFTY 50 price index leaves this machine: the total-return index may not be redistributed, and a
curve that holds it would give it away.
"""
import json

import numpy as np
import pandas as pd

from research import evaluate, regimes, stats, train

COMPARED = ["primary", "rule_momentum", "equal_weight_members", "nifty50_price", "cash_repo"]
EVERY = 5  # days between points on the rolling charts


def drawn(curves, selected):
    """The series the charts may show, the chosen one first."""
    return [name for name in dict.fromkeys([selected, *COMPARED]) if name in curves]


def rolling_year(equity, rate):
    """Return and Sharpe ratio over the year up to each day."""
    excess = equity.pct_change() - rate.reindex(equity.index).fillna(0) / stats.YEAR
    out = pd.DataFrame({"return": equity / equity.shift(stats.YEAR) - 1,
                        "sharpe": excess.rolling(stats.YEAR).apply(stats.sharpe, raw=True)})
    return out.iloc[stats.YEAR:]


def monthly(equity):
    """{year: the return of each of its twelve months, or None}."""
    ends = equity.resample("ME").last()
    table = {}
    for date, value in (ends / ends.shift(1).fillna(equity.iloc[0]) - 1).items():
        table.setdefault(date.year, [None] * 12)[date.month - 1] = float(value)
    return table


def regime_spans(close, start, end):
    """[first day, last day, trend] for each unbroken run of one market regime."""
    trend = regimes.rules(close)["trend"][start:end]
    runs = trend.ne(trend.shift()).cumsum()
    return [[str(run.index[0].date()), str(run.index[-1].date()), run.iloc[0]] for _, run in trend.groupby(runs)]


def sector_weights(targets, sectors):
    """Target weight by sector at each rebalance; what is not in shares is cash."""
    held = targets[targets["symbol"] != "CASH"]
    held = held.assign(sector=held["symbol"].map(sectors).fillna("unknown"))
    wide = held.pivot_table(index="date", columns="sector", values="weight", aggfunc="sum")
    wide = wide.reindex(targets["date"].unique()).fillna(0)
    wide["Cash"] = (1 - wide.sum(axis=1)).clip(lower=0)
    return {"sectors": list(wide.columns),
            "rows": [[str(date)[:10], *(round(float(v), 4) for v in row)] for date, row in zip(wide.index, wide.to_numpy())]}


def export(period, data):
    report = json.loads((train.REPORTS / f"{period}.json").read_text())
    if report["version"] != data.version:
        raise SystemExit(f"{period}.json was made from other data ({report['version']}); "
                         "run python -m research.get_data first")
    selected = report["selected"]
    curves = pd.read_csv(evaluate.SIM / f"{period}_curves.csv", index_col=0, parse_dates=True)
    names = drawn(curves, selected)
    rolled = {name: rolling_year(curves[name], data.rate).iloc[::EVERY]
              for name in (selected, "equal_weight_members", "nifty50_price")}
    trades = pd.read_csv(evaluate.SIM / f"{period}_{selected}_trades.csv")

    design = json.loads(evaluate.DESIGN.read_text())
    config = evaluate.period_configs(period, design)[selected]
    first, last = evaluate.PERIODS[period]
    years = list(range(first, (last or curves.index[-1].year) + 1))
    targets = evaluate.config_targets(data, config, years, {})
    targets = targets[targets["date"] <= curves.index[-1]]

    together = curves[[n for n in names if n != "cash_repo"]].resample("ME").last().pct_change().dropna().corr()
    return {
        "from": str(curves.index[0].date()), "to": str(curves.index[-1].date()), "selected": selected,
        "dates": [str(d.date()) for d in curves.index],
        "equity": {name: [int(round(v)) for v in curves[name]] for name in names},
        "rolling": {"dates": [str(d.date()) for d in rolled[selected].index],
                    **{kind: {name: [round(float(v), 4) for v in table[kind]] for name, table in rolled.items()}
                       for kind in ("return", "sharpe")}},
        "monthly": monthly(curves[selected]),
        "correlation": {"names": list(together.columns), "matrix": together.round(3).to_numpy().tolist()},
        "regimes": regime_spans(data.index["index_close"], curves.index[0], curves.index[-1]),
        "allocation": sector_weights(targets, data.sectors),
        "trades": [[str(row.date)[:10], row.symbol, row.side, int(round(row.value)), int(round(row.charges))]
                   for row in trades.itertuples()],
    }


def main():
    data = evaluate.Data(evaluate.CACHE)
    page = {period: export(period, data) for period in evaluate.PERIODS}
    target = train.REPORTS / "page.json"
    target.write_text(json.dumps(page, separators=(",", ":"), allow_nan=False) + "\n")
    print(f"wrote {target} ({target.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
