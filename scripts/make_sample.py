#!/usr/bin/env python3
"""Write data/sample.csv: a SYNTHETIC random walk for trying the program. Not market data."""
import datetime
import pathlib
import random

rng = random.Random(42)
out = pathlib.Path(__file__).resolve().parent.parent / "data" / "sample.csv"
day, price, rows = datetime.date(2000, 1, 3), 1000.0, ["Date,Open,High,Low,Close"]
while len(rows) <= 1500:
    if day.weekday() < 5:
        opening = price * (1 + rng.gauss(0, 0.004))
        price = opening * (1 + rng.gauss(0.0003, 0.011))
        high = max(opening, price) * (1 + abs(rng.gauss(0, 0.003)))
        low = min(opening, price) * (1 - abs(rng.gauss(0, 0.003)))
        rows.append(f"{day},{opening:.2f},{high:.2f},{low:.2f},{price:.2f}")
    day += datetime.timedelta(days=1)
out.write_text("\n".join(rows) + "\n")
