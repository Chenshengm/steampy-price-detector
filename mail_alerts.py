"""Price threshold notifications; SMTP credentials never enter dashboard responses."""

import json
import smtplib
import ssl
import time
from datetime import datetime, timezone, timedelta
from email.message import EmailMessage
from pathlib import Path
from storage import transaction


def send_message(config, subject, body):
    message = EmailMessage()
    message["From"] = config.get("from_address") or config["username"]
    message["To"] = config["to_address"]
    message["Subject"] = subject
    message.set_content(body)
    context = ssl.create_default_context()
    mode = config.get("security", "ssl")
    if mode not in ("ssl", "starttls"):
        raise ValueError("SMTP 必须使用 ssl 或 starttls")
    factory = smtplib.SMTP_SSL if mode == "ssl" else smtplib.SMTP
    kwargs = {"timeout": 10}
    if mode == "ssl":
        kwargs["context"] = context
    with factory(config["host"], int(config["port"]), **kwargs) as smtp:
        if mode == "starttls":
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
        smtp.login(config["username"], config["password"])
        refused = smtp.send_message(message)
        if refused:
            raise ValueError("收件地址被拒绝")


class MailAlerts:
    def __init__(
        self, db_path, config_path, sender=send_message, *, game, title, thresholds
    ):
        self.game, self.title, self.thresholds = game, title, thresholds
        self.runtime_config = None
        self.db_path, self.config_path, self.sender = db_path, Path(config_path), sender
        self.status = "等待首次采样"
        with self.db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS mail_alerts (threshold INTEGER PRIMARY KEY, armed INTEGER NOT NULL DEFAULT 1, retry_at REAL NOT NULL DEFAULT 0, sent_at REAL)"
            )
            for (old,) in db.execute("SELECT threshold FROM mail_alerts").fetchall():
                if old not in thresholds:
                    db.execute("DELETE FROM mail_alerts WHERE threshold=?", (old,))
            for threshold in thresholds:
                db.execute(
                    "INSERT OR IGNORE INTO mail_alerts(threshold) VALUES(?)",
                    (threshold,),
                )

    def db(self):
        return transaction(self.db_path)

    def load_config(self):
        if self.runtime_config is not None:
            if not self.runtime_config:
                self.status = "邮件提醒未开启 · 可在监测设置中配置"
                return None
            return self.runtime_config
        if not self.config_path.exists():
            self.status = "邮件未配置 · 请填写 mail.json"
            return None
        try:
            config = json.loads(self.config_path.read_text(encoding="utf-8-sig"))
            if not config.get("enabled", False):
                self.status = "邮件提醒已关闭"
                return None
            for key in ("host", "port", "username", "password", "to_address"):
                if not config.get(key):
                    raise ValueError()
            if config.get("security", "ssl") not in ("ssl", "starttls"):
                raise ValueError()
            return config
        except (OSError, ValueError, TypeError, AttributeError):
            self.status = "邮件配置无效，请检查 mail.json（SMTP 地址、端口、账号、授权码和收件人）"
            return None

    def process(self, cents, sampled_at=None):
        # Missing or failed price samples neither trigger nor re-arm alerts.
        if not self.thresholds:
            self.status = "该商品未设置提醒价格"
            return
        if cents is None:
            return
        now = time.time()
        with self.db() as db:
            db.execute(
                "UPDATE mail_alerts SET armed=1,retry_at=0 WHERE threshold < ?",
                (cents,),
            )
            due = [
                row[0]
                for row in db.execute(
                    "SELECT threshold FROM mail_alerts WHERE armed=1 AND threshold>=? AND retry_at<=? ORDER BY threshold DESC",
                    (cents, now),
                )
            ]
        config = self.load_config()
        if not config:
            return
        if not due:
            self.status = "邮件提醒已启用 · 等待新的达标价格（失败重试至少间隔 5 分钟）"
            return
        thresholds = "、".join(f"¥{t / 100:.2f}".rstrip("0").rstrip(".") for t in due)
        stamp = datetime.fromtimestamp(
            sampled_at or now, timezone(timedelta(hours=8))
        ).strftime("%Y-%m-%d %H:%M:%S UTC+8")
        subject = f"【SteamPY 到价提醒】{self.title} ¥{cents / 100:.2f}"
        body = (
            f"{self.title}\n\n当前有库存挂单最低单价：¥{cents / 100:.2f}\n"
            f"达到提醒门槛：≤ {thresholds}\n采样时间：{stamp}\n\n"
            f"商品：https://steampy.com/cdkDetail?name=cn&gameId={self.game}\n\n"
            "此邮件仅提醒价格，没有创建订单。库存和价格可能变化，结算总价以平台为准。"
        )
        try:
            self.sender(config, subject, body)
        except Exception:
            with self.db() as db:
                db.executemany(
                    "UPDATE mail_alerts SET retry_at=? WHERE threshold=?",
                    [(now + 300, t) for t in due],
                )
            self.status = (
                "邮件发送失败；5 分钟后若价格仍达标，再尝试发送。请检查 SMTP 配置。"
            )
            return
        with self.db() as db:
            db.executemany(
                "UPDATE mail_alerts SET armed=0,retry_at=0,sent_at=? WHERE threshold=?",
                [(now, t) for t in due],
            )
        self.status = f"邮件已提交发送 · {thresholds} · {stamp}"


def main():
    import argparse

    parser = argparse.ArgumentParser(description="向 mail.json 中的收件人发送测试邮件")
    parser.add_argument("--test", action="store_true", required=True)
    parser.parse_args()
    root = Path(__file__).resolve().parent
    notifier = MailAlerts(
        ":memory:", root / "mail.json", game="", title="", thresholds=[]
    )
    config = notifier.load_config()
    if not config:
        raise SystemExit(notifier.status)
    try:
        send_message(config, "SteamPY 价格提醒测试", "邮件设置正常。此邮件为配置测试。")
    except Exception:
        raise SystemExit("测试发送失败，请检查 SMTP 配置和网络。")
    print("测试邮件已提交发送，请检查收件箱。")


if __name__ == "__main__":
    main()
