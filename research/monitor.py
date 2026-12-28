"""Index a paper record in SQLite and optionally serve its read-only snapshot on localhost."""
import argparse
import csv
import datetime as dt
import hashlib
import json
import math
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
IST = ZoneInfo("Asia/Kolkata")


def refresh(folder, db):
    """Accept a full snapshot only when its history and signal log extend the stored record."""
    state = json.loads((folder / "status.json").read_text())
    payload = json.dumps(state, allow_nan=False)
    lines = (folder / "log.jsonl").read_text().splitlines()
    record = state["record"]
    if not lines or len(lines) != record["signals"]:
        raise ValueError("inconsistent snapshot and log length")
    previous = ""
    signal_dates = []
    predictor = state.get("predictor", "ensemble")
    if any(type(record.get(key)) is not int or record[key] < 0 for key in ("signals", "late", "waiting")):
        raise ValueError("invalid signal counts")
    if record["late"] + record["waiting"] > record["signals"]:
        raise ValueError("invalid signal counts")
    for seq, line in enumerate(lines):
        entry = json.loads(line)
        if (entry["seq"], entry["prev"]) != (seq, previous):
            raise ValueError(f"broken paper log at line {seq + 1}")
        if entry.get("predictor", "ensemble") != predictor:
            raise ValueError("predictor differs between snapshot and log")
        day = dt.date.fromisoformat(entry["signal_date"])
        made = dt.datetime.fromisoformat(entry["made_at"])
        if made.tzinfo is None or made < dt.datetime.combine(day, dt.time(15, 30), tzinfo=IST):
            raise ValueError("signal timestamp is missing a zone or precedes market close")
        previous = hashlib.sha256(line.encode()).hexdigest()
        signal_dates.append(entry["signal_date"])
    if (signal_dates != sorted(set(signal_dates)) or signal_dates[0] != state["started"]
            or signal_dates[-1] != record["signal_date"] or entry["made_at"] != record["made_at"]):
        raise ValueError("inconsistent signal dates")
    books = {a["book"] for a in state["accounts"]}
    if state["selected"] not in books or len(books) != len(state["accounts"]):
        raise ValueError("invalid account list")
    start, end = dt.date.fromisoformat(state["started"]), dt.date.fromisoformat(state["data_to"])
    if end < dt.date.fromisoformat(record["signal_date"]):
        raise ValueError("signal exceeds snapshot")
    if state["freshness"]["share_prices_to"] != state["data_to"]:
        raise ValueError("share price freshness differs from snapshot date")
    with (folder / "history.csv").open(newline="") as stream:
        history = [(r["date"], r["book"], float(r["equity"])) for r in csv.DictReader(stream)]
    sessions = {}
    for day, book, value in history:
        if not start <= dt.date.fromisoformat(day) <= end or not math.isfinite(value) or value < 0:
            raise ValueError("invalid account history")
        sessions.setdefault(day, set()).add(book)
    if (not set(signal_dates).issubset(sessions) or state["data_to"] not in sessions
            or any(group != books for group in sessions.values()) or len(history) != len(books) * len(sessions)):
        raise ValueError("missing or duplicate account observation")

    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version not in (0, 1):
        raise ValueError(f"unsupported monitor schema {version}")
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS signal(seq INTEGER PRIMARY KEY, line TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS history(day TEXT, book TEXT, equity REAL, PRIMARY KEY(day,book))")
        db.execute("CREATE TABLE IF NOT EXISTS snapshot(id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
        db.execute("PRAGMA user_version = 1")
        kept = [r[0] for r in db.execute("SELECT line FROM signal ORDER BY seq")]
        if lines[:len(kept)] != kept:
            raise ValueError("signal log was truncated or rewritten")
        db.executemany("INSERT INTO signal VALUES (?,?)", enumerate(lines[len(kept):], start=len(kept)))
        old = set(db.execute("SELECT day, book, equity FROM history"))
        if not old.issubset(history):
            raise ValueError("original history was truncated or rewritten")
        db.executemany("INSERT INTO history VALUES (?,?,?)", (r for r in history if r not in old))
        db.execute("INSERT OR REPLACE INTO snapshot VALUES (1,?)", (payload,))


def response(db, path, today=None):
    """Return only fixed report routes. No arbitrary files, SQL or trading actions."""
    if path == "/v1/history":
        rows = db.execute("SELECT day, book, equity FROM history ORDER BY day, book")
        return 200, [dict(date=d, book=b, equity=v) for d, b, v in rows]
    if path not in ("/health", "/v1/status"):
        return 404, {"error": "unknown route"}
    state = json.loads(db.execute("SELECT payload FROM snapshot WHERE id=1").fetchone()[0])
    if path == "/v1/status":
        return 200, state
    today = today or dt.datetime.now(IST).date()
    age = (today - dt.date.fromisoformat(state["data_to"])).days
    issues = []
    if age < 0 or age > 7:
        issues.append("future or stale prices")
    if state["record"]["late"]:
        issues.append("late signal(s) recorded")
    if state["restated"]:
        issues.append("replay differs from recorded history")
    return (503 if age < 0 or age > 7 else 200), {
        "predictor": state.get("predictor", "ensemble"),
        "data_to": state["data_to"], "age_days": age, "signals": state["record"]["signals"],
        "issues": issues, "sources": state["freshness"]}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        code, data = response(self.server.db, self.path)
        body = json.dumps(data, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=ROOT / "paper")
    parser.add_argument("--db", type=Path)
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.db is None:
        args.db = ROOT.parent / "out" / f"{args.folder.name}.sqlite"
    args.db.parent.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(args.db)
    try:
        refresh(args.folder, db)
        code, health = response(db, "/health")
        print(json.dumps(health), flush=True)
        if args.serve:
            with HTTPServer(("127.0.0.1", args.port), Handler) as server:
                server.db = db
                server.serve_forever()
        elif code != 200:
            raise SystemExit(1)
    finally:
        db.close()


if __name__ == "__main__":
    main()
