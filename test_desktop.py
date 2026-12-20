import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen

from desktop import DesktopServer
from storage import transaction


class DesktopTests(unittest.TestCase):
    def test_history_is_closed_after_commit_and_rollback(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.sqlite3"
            with transaction(path) as first:
                first.execute("CREATE TABLE prices(cents INTEGER)")
                first.execute("INSERT INTO prices VALUES (3300)")
            with self.assertRaises(sqlite3.ProgrammingError):
                first.execute("SELECT 1")
            with self.assertRaises(ValueError):
                with transaction(path) as failed:
                    failed.execute("INSERT INTO prices VALUES (3200)")
                    raise ValueError("cancel sample")
            with self.assertRaises(sqlite3.ProgrammingError):
                failed.execute("SELECT 1")
            with transaction(path) as check:
                self.assertEqual(check.execute("SELECT * FROM prices").fetchall(), [(3300,)])
            path.unlink()

    def test_first_run_sampling_alert_and_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            with DesktopServer(folder, 0) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                base = f"http://127.0.0.1:{server.server_port}"

                def get(path):
                    with urlopen(base + path, timeout=4) as reply:
                        return json.load(reply)

                def post(path, data):
                    headers = {
                        "Origin": base,
                        "X-CSRF": server.csrf,
                        "Content-Type": "application/json",
                    }
                    req = Request(
                        base + path, data=json.dumps(data).encode(), headers=headers
                    )
                    with urlopen(req, timeout=4) as reply:
                        return json.load(reply)

                try:
                    with urlopen(base, timeout=4) as response:
                        self.assertEqual(response.url, base + "/setup")
                    item = {"game": "123", "title": "游戏", "alerts": [33, 32]}
                    settings = {
                        "start": True,
                        "token": "test-login-secret",
                        "watchlist": {"games": [item]},
                        "email": {
                            "enabled": True,
                            "address": "example@qq.com",
                            "password": "test-smtp-secret",
                        },
                    }
                    listings = {
                        "success": True,
                        "result": {
                            "totalPages": 1,
                            "content": [
                                {"keyPrice": 1, "stock": 0},
                                {"keyPrice": "32.00", "stock": 4},
                                {"keyPrice": 34, "stock": 1},
                            ],
                        },
                    }
                    sent = threading.Event()
                    with patch("app.urllib.request.build_opener") as opener, patch(
                        "mail_alerts.smtplib.SMTP_SSL"
                    ) as smtp:
                        opener.return_value.open.return_value.__enter__.return_value.read.return_value = json.dumps(
                            listings
                        ).encode()
                        client = smtp.return_value.__enter__.return_value
                        client.send_message.side_effect = lambda message: sent.set()
                        post("/api/settings", settings)
                        self.assertTrue(sent.wait(4))
                        post("/api/control", {"action": "pause"})
                        snapshot = get("/api/state")
                        self.assertFalse(snapshot["enabled"])
                        self.assertEqual(snapshot["samples"][-1]["cents"], 3200)
                        client.send_message.assert_called_once()
                        self.assertIn(
                            "¥33、¥32",
                            client.send_message.call_args.args[0].get_content(),
                        )
                        public = json.dumps(get("/api/settings")) + json.dumps(snapshot)
                        saved = (folder / "watchlist.json").read_text(encoding="utf-8")
                        for secret in ("test-login-secret", "test-smtp-secret"):
                            self.assertNotIn(secret, public + saved)
                finally:
                    server.shutdown()
                    server.stop_all()
                    thread.join()
            with DesktopServer(folder, 0) as restarted:
                try:
                    self.assertFalse(restarted.public_settings()["configured"])
                    self.assertFalse(restarted.email)
                    self.assertEqual(
                        restarted.monitors["123"].snapshot()["samples"][-1]["cents"],
                        3200,
                    )
                finally:
                    restarted.stop_all()
