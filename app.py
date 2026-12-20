"""Local, read-only SteamPY price monitor. Python 3.9+, no dependencies."""

import csv
import io
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from mail_alerts import MailAlerts
from storage import transaction

ROOT = Path(__file__).resolve().parent
from settings import load_watchlist

INTERVAL = 20


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class FetchError(Exception):
    def __init__(self, message, auth=False, limited=False):
        super().__init__(message)
        self.auth, self.limited = auth, limited


def parse_page(payload):
    if payload.get("code") in (401, 403):
        raise FetchError(
            "登录已过期或无权限，请重新输入 SteamPY AccessToken。", auth=True
        )
    if payload.get("code") == 429:
        raise FetchError("平台限流，已延长查询间隔。", limited=True)
    if payload.get("success") is not True:
        raise FetchError("平台未返回成功结果，请检查登录状态或接口是否变更。")
    result = payload.get("result")
    if not isinstance(result, dict) or not isinstance(result.get("content"), list):
        raise FetchError("价格接口结构已变化：缺少挂单列表。")
    total = result.get("totalPages")
    if isinstance(total, bool) or not isinstance(total, int) or total < 0:
        raise FetchError("缺少有效分页信息，不能确认最低价。")
    return result["content"], total


def lowest_price(rows):
    prices = []
    for row in rows:
        try:
            stock = Decimal(str(row["stock"]))
            price = Decimal(str(row["keyPrice"]))
            if not stock.is_finite() or not price.is_finite() or stock < 0 or price < 0:
                raise ValueError()
            if stock == 0:
                continue
            if price == 0 or price * 100 != (price * 100).to_integral_value():
                raise ValueError()
            prices.append(int(price * 100))
        except (KeyError, TypeError, ValueError, InvalidOperation):
            raise FetchError("挂单价格或库存格式异常，本次不绘制价格。")
    return min(prices) if prices else None


def fetch_price(token, game):
    rows = []
    for page in range(1, 6):
        params = urllib.parse.urlencode(
            dict(
                pageNumber=page, pageSize=100, sort="keyPrice", order="asc", gameId=game
            )
        )
        req = urllib.request.Request(
            "https://steampy.com/xboot/steamKeySale/listSale?" + params,
            headers={
                "Accept": "application/json",
                "Accesstoken": token,
                "Referer": "https://steampy.com/cdkDetail?name=cn&gameId=" + game,
                "User-Agent": "SteamPY-Local-Price-Monitor/1.0",
            },
        )
        try:
            with urllib.request.build_opener(NoRedirect).open(
                req, timeout=12
            ) as response:
                data = response.read(2_000_001)
                if len(data) > 2_000_000:
                    raise FetchError("接口响应过大。")
                payload = json.loads(data)
        except urllib.error.HTTPError as exc:
            raise FetchError(
                "平台返回 HTTP " + str(exc.code),
                auth=exc.code in (401, 403),
                limited=exc.code == 429,
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            raise FetchError("请求失败或超时，本次价格留空。")
        if not isinstance(payload, dict):
            raise FetchError("接口响应格式异常。")
        batch, total = parse_page(payload)
        if total > 5:
            raise FetchError(
                "挂单超过 5 页，暂停本次取价，避免以不完整列表计算最低价。"
            )
        rows.extend(batch)
        if page >= total:
            return lowest_price(rows)
    raise FetchError("分页读取不完整。")


class Monitor:
    def __init__(self, db_path, game, title, thresholds, interval=INTERVAL):
        self.game, self.title, self.thresholds, self.interval = (
            game,
            title,
            thresholds,
            interval,
        )
        self.db_path = db_path
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.token = ""
        self.enabled = False
        self.generation = 0
        self.next_at = None
        self.status = "请配置登录令牌以开始查询"
        self.failures = 0
        self.busy = False
        self.closed = False
        with self.db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS samples (id INTEGER PRIMARY KEY, ts REAL NOT NULL, cents INTEGER, status TEXT NOT NULL)"
            )
        os.chmod(db_path, 0o600)
        self.mail = MailAlerts(
            db_path, ROOT / "mail.json", game=game, title=title, thresholds=thresholds
        )

    def db(self):
        return transaction(self.db_path)

    def configure(self, action, token=""):
        with self.lock:
            if action == "start":
                if token:
                    if len(token) > 8192 or any(
                        ord(c) < 33 or ord(c) > 126 for c in token
                    ):
                        raise ValueError("令牌格式不正确。")
                    self.token = token
                if not self.token:
                    raise ValueError("请先填写 AccessToken。")
                self.enabled = True
                self.next_at = time.time()
                self.failures = 0
                self.status = "准备查询"
            elif action == "pause":
                self.enabled = False
                self.next_at = None
                self.status = "已暂停"
            else:
                raise ValueError("未知操作")
            self.generation += 1
            self.wake.set()

    def stop(self):
        with self.lock:
            self.closed = True
            self.configure("pause")
            self.token = ""

    def run(self):
        while True:
            with self.lock:
                if self.closed:
                    return
                ready = self.enabled and time.time() >= (self.next_at or 0)
                token, generation = self.token, self.generation
                if ready:
                    self.busy = True
                    self.status = "正在查询"
                    started = time.time()
            if not ready:
                self.wake.wait(1)
                self.wake.clear()
                continue
            price, error = None, None
            try:
                price = fetch_price(token, self.game)
            except FetchError as exc:
                error = exc
            except Exception:
                error = FetchError("查询出现异常，本次未记录价格。")
            with self.lock:
                self.busy = False
                if generation != self.generation:
                    continue
                self.failures = self.failures + 1 if error else 0
                self.status = (
                    str(error)
                    if error
                    else (
                        "有库存 · 查询成功" if price is not None else "当前无可售库存"
                    )
                )
                if error and error.auth:
                    self.enabled, self.token = False, ""
                delay = (
                    min(
                        max(300, self.interval),
                        self.interval * 2 ** min(self.failures, 4),
                    )
                    if error
                    else self.interval
                )
                if error and error.limited:
                    delay = max(60, delay)
                self.next_at = (
                    max(started + delay, time.time() + 1) if self.enabled else None
                )
                with self.db() as db:
                    db.execute(
                        "INSERT INTO samples(ts,cents,status) VALUES(?,?,?)",
                        (time.time(), price, self.status),
                    )
            # No monitor lock is held during SMTP; dashboard stays responsive.
            try:
                self.mail.process(price)
            except Exception:
                self.mail.status = "邮件通知出现异常；价格采集继续运行。"

    def snapshot(self, hours=24):
        with self.lock:
            info = dict(
                enabled=self.enabled,
                configured=bool(self.token),
                busy=self.busy,
                status=self.status,
                next_at=self.next_at,
                game_id=self.game,
                title=self.title,
                thresholds=self.thresholds,
                interval=self.interval,
            )
            info["mail_status"] = self.mail.status
        with self.db() as db:
            rows = db.execute(
                "SELECT ts,cents,status FROM samples WHERE ts>=? ORDER BY id",
                (time.time() - hours * 3600,),
            ).fetchall()
        info["samples"] = [dict(ts=r[0], cents=r[1], status=r[2]) for r in rows]
        return info


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def respond(self, body, content_type="application/json; charset=utf-8", status=200):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def host_ok(self):
        return self.headers.get("Host") in (
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}",
        )

    def do_GET(self):
        if not self.host_ok():
            return self.respond({"error": "Invalid host"}, status=403)
        url = urllib.parse.urlparse(self.path)
        monitors = self.server.monitors
        game = urllib.parse.parse_qs(url.query).get("game", [next(iter(monitors), "")])[
            0
        ]
        if url.path.startswith("/api/") and game not in monitors:
            return self.respond({"error": "未知商品"}, status=404)
        monitor = monitors.get(game)
        if url.path == "/api/state":
            try:
                hours = int(urllib.parse.parse_qs(url.query).get("hours", ["24"])[0])
                if hours not in (1, 6, 24, 168):
                    raise ValueError()
            except ValueError:
                return self.respond({"error": "Invalid range"}, status=400)
            data = monitor.snapshot(hours)
            data["games"] = {key: m.title for key, m in monitors.items()}
            data["csrf"] = self.server.csrf
            data["desktop"] = getattr(self.server, "desktop", False)
            return self.respond(data)
        if url.path == "/api/export":
            out = io.StringIO()
            writer = csv.writer(out)
            writer.writerow(["timestamp_utc", "price_cny", "status"])
            with monitor.db() as db:
                for ts, cents, status in db.execute(
                    "SELECT ts,cents,status FROM samples ORDER BY id"
                ):
                    writer.writerow(
                        [
                            time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts)),
                            "" if cents is None else f"{cents/100:.2f}",
                            status,
                        ]
                    )
            return self.respond(
                out.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8"
            )
        files = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css"}
        if url.path not in files:
            return self.respond({"error": "Not found"}, status=404)
        name = files[url.path]
        mime = {"html": "text/html", "js": "text/javascript", "css": "text/css"}[
            name.split(".")[-1]
        ]
        return self.respond(
            (ROOT / "static" / name).read_bytes(), mime + "; charset=utf-8"
        )

    def check_origin(self):
        origin = self.headers.get("Origin")
        allowed_origins = (
            f"http://127.0.0.1:{self.server.server_port}",
            f"http://localhost:{self.server.server_port}",
        )
        return (
            self.host_ok()
            and origin in allowed_origins
            and secrets.compare_digest(self.headers.get("X-CSRF", ""), self.server.csrf)
        )

    def do_POST(self):
        if not self.check_origin():
            return self.respond({"error": "请求校验失败，请刷新本机页面。"}, status=403)
        if self.path != "/api/control":
            return self.respond({"error": "Not found"}, status=404)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 10000:
                raise ValueError("请求过大")
            data = json.loads(self.rfile.read(length))
            token = data.get("token", "")
            if not isinstance(token, str):
                raise ValueError()
            for monitor in self.server.monitors.values():
                monitor.configure(data["action"], token)
        except (ValueError, KeyError, TypeError, AttributeError):
            return self.respond(
                {"error": "请输入有效的登录令牌并选择开始。"}, status=400
            )
        self.respond({"ok": True})


def main():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        interval, games = load_watchlist(ROOT / "watchlist.json")
    except FileNotFoundError:
        parser.error("请复制 watchlist.example.json 为 watchlist.json 并配置商品")
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(f"请检查 watchlist.json — {exc}")
    folder = ROOT / "data"
    folder.mkdir(exist_ok=True)
    monitors = {
        key: Monitor(folder / (key + ".sqlite3"), key, title, alerts, interval)
        for key, (title, alerts) in games.items()
    }
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    server.monitors, server.csrf = monitors, secrets.token_urlsafe(32)
    for monitor in monitors.values():
        threading.Thread(target=monitor.run, daemon=True).start()
    print(f"仪表盘：http://127.0.0.1:{args.port}  （Ctrl+C 退出）", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
