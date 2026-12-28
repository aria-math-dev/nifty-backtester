"""Exercise the offline monitor on a copy of the repository's paper snapshot."""
import datetime as dt
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import threading
import http.client
import unittest

from research import monitor


class Monitor(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        for name in ("log.jsonl", "status.json", "history.csv"):
            shutil.copyfile(monitor.ROOT / "paper" / name, self.folder / name)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        monitor.refresh(self.folder, self.db)
        self.snapshot = monitor.response(self.db, "/v1/status")[1]
        self.day = dt.date.fromisoformat(self.snapshot["data_to"])

    def test_cli_outputs_snapshot_health_and_handles_stale_prices(self):
        import io
        from unittest.mock import patch

        args = ["monitor", "--folder", str(self.folder), "--db", str(self.folder / "db.sqlite")]
        with patch("sys.argv", args), patch("sys.stdout", new_callable=io.StringIO) as output:
            try:
                monitor.main()
            except SystemExit as stop:
                self.assertEqual(stop.code, 1)
            record = json.loads(output.getvalue())
            self.assertEqual(record["data_to"], str(self.day))
            self.assertEqual(record["signals"], self.snapshot["record"]["signals"])

    def test_get_over_loopback(self):
        # Keep SQLite on the server's thread. The client is the only worker.
        with monitor.HTTPServer(("127.0.0.1", 0), monitor.Handler) as httpd:
            httpd.db = self.db
            httpd.timeout = 5
            replies = []

            def fetch():
                client = http.client.HTTPConnection(*httpd.server_address, timeout=5)
                try:
                    client.request("GET", "/v1/status")
                    reply = client.getresponse()
                    replies.append((reply.status, json.loads(reply.read())))
                finally:
                    client.close()

            worker = threading.Thread(target=fetch)
            worker.start()
            httpd.handle_request()
            worker.join(timeout=6)
            self.assertEqual(replies, [(200, self.snapshot)])

    def test_idempotent_and_local_routes(self):
        history = monitor.response(self.db, "/v1/history")
        monitor.refresh(self.folder, self.db)
        self.assertEqual(history, monitor.response(self.db, "/v1/history"))
        self.assertEqual(monitor.response(self.db, "/health", self.day)[0], 200)
        for age in (-1, 8):
            self.assertEqual(monitor.response(self.db, "/health", self.day + dt.timedelta(days=age))[0], 503)
        self.assertEqual(monitor.response(self.db, "/../README.md")[0], 404)

    def test_failed_refresh_keeps_old_snapshot(self):
        path = self.folder / "history.csv"
        path.write_text(path.read_text().replace("1000000", "999999", 1))
        with self.assertRaisesRegex(ValueError, "history"):
            monitor.refresh(self.folder, self.db)
        self.assertEqual(self.snapshot, monitor.response(self.db, "/v1/status")[1])

    def test_rejects_inconsistent_snapshot_metadata(self):
        path = self.folder / "status.json"
        for update, reason in [
            ({"predictor": "other"}, "predictor"),
            ({"record": {**self.snapshot["record"], "late": -1}}, "counts"),
            ({"record": {**self.snapshot["record"], "waiting": self.snapshot["record"]["signals"] + 1}}, "counts"),
            ({"selected": "missing"}, "account list"),
            ({"freshness": {**self.snapshot["freshness"], "share_prices_to": "1900-01-01"}}, "freshness"),
        ]:
            with self.subTest(reason=reason):
                path.write_text(json.dumps({**self.snapshot, **update}))
                with self.assertRaisesRegex(ValueError, reason):
                    monitor.refresh(self.folder, self.db)
                self.assertEqual(monitor.response(self.db, "/v1/status")[1], self.snapshot)

    def test_rejects_a_log_timestamp_before_the_close(self):
        path = self.folder / "log.jsonl"
        lines = path.read_text().splitlines()
        entry = json.loads(lines[0])
        entry["made_at"] = entry["signal_date"] + "T09:00:00+05:30"
        lines[0] = json.dumps(entry)
        path.write_text("\n".join(lines) + "\n")
        with self.assertRaisesRegex(ValueError, "precedes market close"):
            monitor.refresh(self.folder, self.db)

    def test_rejects_inconsistent_log_and_history(self):
        log = self.folder / "log.jsonl"
        original = log.read_text()
        log.write_text("")
        with self.assertRaisesRegex(ValueError, "log length"):
            monitor.refresh(self.folder, self.db)
        entry = json.loads(original.splitlines()[0])
        entry["seq"] = 999
        log.write_text(json.dumps(entry) + "\n" + "\n".join(original.splitlines()[1:]) + "\n")
        with self.assertRaisesRegex(ValueError, "broken paper log"):
            monitor.refresh(self.folder, self.db)
        log.write_text(original)
        history = self.folder / "history.csv"
        original_history = history.read_text()
        history.write_text(original_history + original_history.splitlines()[1] + "\n")
        with self.assertRaisesRegex(ValueError, "duplicate account"):
            monitor.refresh(self.folder, self.db)
        history.write_text(original_history.replace("1000000", "-1", 1))
        with self.assertRaisesRegex(ValueError, "invalid account history"):
            monitor.refresh(self.folder, self.db)

    def test_growth_then_rewrite_of_last_signal(self):
        log = self.folder / "log.jsonl"
        lines = log.read_text().splitlines()
        new = json.loads(lines[-1])
        tomorrow = str(self.day + dt.timedelta(days=1))
        new.update(seq=len(lines), prev=hashlib.sha256(lines[-1].encode()).hexdigest(),
                   made_at=tomorrow + "T12:00:00Z", signal_date=tomorrow)
        lines.append(json.dumps(new))
        log.write_text("\n".join(lines) + "\n")
        self.snapshot.update(data_to=tomorrow)
        self.snapshot["freshness"]["share_prices_to"] = tomorrow
        self.snapshot["record"].update(signals=len(lines), made_at=new["made_at"], signal_date=tomorrow)
        (self.folder / "status.json").write_text(json.dumps(self.snapshot))
        with (self.folder / "history.csv").open("a") as stream:
            for account in self.snapshot["accounts"]:
                stream.write(f"{tomorrow},{account['book']},1000001\n")
        monitor.refresh(self.folder, self.db)
        lines[-1] = json.dumps({**new, "scores": {}})
        log.write_text("\n".join(lines) + "\n")
        with self.assertRaisesRegex(ValueError, "rewritten"):
            monitor.refresh(self.folder, self.db)
