import tempfile
import unittest
from pathlib import Path
from app import FetchError, Monitor, lowest_price, parse_page


class PriceTests(unittest.TestCase):
    def test_excludes_sold_out_and_preserves_equal_target(self):
        self.assertEqual(
            lowest_price(
                [
                    {"keyPrice": "12", "stock": 0},
                    {"keyPrice": "32.00", "stock": 1},
                    {"keyPrice": "33", "stock": 5},
                ]
            ),
            3200,
        )

    def test_empty_is_gap(self):
        self.assertIsNone(lowest_price([]))

    def test_bad_prices_fail_closed(self):
        for price in ["NaN", "-1", "0", "12.345", "abc"]:
            with self.subTest(price=price), self.assertRaises(FetchError):
                lowest_price([{"keyPrice": price, "stock": 1}])

    def test_auth_and_incomplete_schema(self):
        with self.assertRaises(FetchError) as error:
            parse_page({"success": False, "code": 401})
        self.assertTrue(error.exception.auth)
        with self.assertRaises(FetchError):
            parse_page({"success": True, "result": {"content": []}})

    def test_token_never_in_snapshot_and_pause(self):
        with tempfile.TemporaryDirectory() as directory:
            monitor = Monitor(Path(directory) / "test.sqlite3", "123", "游戏", [])
            monitor.configure("start", "example-secret")
            self.assertNotIn("example-secret", str(monitor.snapshot()))
            monitor.configure("pause")
            self.assertFalse(monitor.snapshot()["enabled"])
            self.assertIsNone(monitor.snapshot()["next_at"])


if __name__ == "__main__":
    unittest.main()
