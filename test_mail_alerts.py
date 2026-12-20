import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from mail_alerts import MailAlerts


class MailTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / "mail.json"
        self.config.write_text(
            json.dumps(
                dict(
                    enabled=True,
                    host="example.invalid",
                    port=465,
                    username="sender",
                    password="secret",
                    to_address="recipient",
                )
            )
        )
        self.sender = Mock()
        self.alert = MailAlerts(
            self.root / "prices.db",
            self.config,
            self.sender,
            game="123",
            title="游戏",
            thresholds=[3300, 3200],
        )

    def test_inclusive_tiers_dedupe_and_rearm(self):
        for cents in (3400, 3300, 3300, 3250, 3200, 3100):
            self.alert.process(cents)
        self.assertEqual(self.sender.call_count, 2)
        self.alert.process(3250)
        self.alert.process(3200)
        self.assertEqual(self.sender.call_count, 3)

    def test_two_thresholds_one_message_and_persistent_state(self):
        self.alert.process(3200)
        self.assertEqual(self.sender.call_count, 1)
        self.assertIn("¥33、¥32", self.sender.call_args.args[2])
        again = MailAlerts(
            self.root / "prices.db",
            self.config,
            self.sender,
            game="123",
            title="游戏",
            thresholds=[3300, 3200],
        )
        again.process(3100)
        self.assertEqual(self.sender.call_count, 1)

    def test_failure_retry_only_with_fresh_eligible_price(self):
        self.sender.side_effect = OSError("smtp failed")
        with patch("mail_alerts.time.time", return_value=1000):
            self.alert.process(3300)
        with patch("mail_alerts.time.time", return_value=1020):
            self.alert.process(3300)
        self.assertEqual(self.sender.call_count, 1)
        self.sender.side_effect = None
        with patch("mail_alerts.time.time", return_value=1301):
            self.alert.process(3400)
        self.assertEqual(self.sender.call_count, 1)
        self.alert.process(3300)
        self.assertEqual(self.sender.call_count, 2)

    def test_gaps_do_not_rearm(self):
        self.alert.process(3200)
        self.alert.process(None)
        self.alert.process(3200)
        self.assertEqual(self.sender.call_count, 1)

    def test_disabled_then_enabled(self):
        config = json.loads(self.config.read_text())
        config["enabled"] = False
        self.config.write_text(json.dumps(config))
        self.alert.process(3200)
        self.sender.assert_not_called()
        config["enabled"] = True
        self.config.write_text(json.dumps(config))
        self.alert.process(3200)
        self.sender.assert_called_once()


if __name__ == "__main__":
    unittest.main()
