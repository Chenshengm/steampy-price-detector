import tempfile
import unittest
import time
from pathlib import Path
from unittest.mock import Mock
from app import Monitor
from settings import load_watchlist, parse_game


class WatchlistTests(unittest.TestCase):
    def test_urls(self):
        url = "https://steampy.com/cdkDetail?gameId=123456789012345678&name=cn"
        self.assertEqual(parse_game(url), "123456789012345678")
        for bad in [
            url.replace("cn", "us"),
            url + "&gameId=5",
            "../abc",
            url.replace("steampy", "example"),
        ]:
            with self.assertRaises(ValueError):
                parse_game(bad)

    def test_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "watchlist.json"
            path.write_text('{"games":[{"game":"111","alerts":[12.50,12.5,13]}]}')
            self.assertEqual(load_watchlist(path), (20, {"111": ("111", [1300, 1250])}))
            path.write_text('{"games":[{"game":"111"},{"game":"111"}]}')
            with self.assertRaises(ValueError):
                load_watchlist(path)

    def test_separate_histories_and_alerts(self):
        with tempfile.TemporaryDirectory() as directory:
            a, b = [
                Monitor(Path(directory) / key, key, "Title " + key, [1999])
                for key in ("11", "22")
            ]
            with a.db() as db:
                db.execute(
                    "insert into samples(ts,cents,status) values(?,?,?)",
                    (time.time(), 1999, "ok"),
                )
            self.assertEqual(b.snapshot()["samples"], [])
            for m in (a, b):
                m.mail.load_config = Mock(return_value={"enabled": True})
                m.mail.sender = Mock()
                m.mail.process(1999)
                m.mail.process(1999)
                m.mail.sender.assert_called_once()
                _, subject, body = m.mail.sender.call_args.args
                self.assertIn(m.title, subject)
                self.assertIn("gameId=" + m.game, body)
                self.assertIn("¥19.99", body)
