"""Double-click Windows launcher for the local SteamPY dashboard."""

import argparse
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from app import Handler, Monitor, ROOT
from settings import parse_watchlist


def open_dashboard(port):
    url = f"http://127.0.0.1:{port}/"
    if sys.platform == "win32":
        os.startfile(url)
    else:
        import webbrowser

        if not webbrowser.open(url):
            print(f"请打开 {url}")


def email_settings(data, previous):
    if not data.get("enabled"):
        return {}
    address = data.get("address", "").strip()
    recipient = data.get("to", "").strip() or address
    password = data.get("password", "").strip()
    if address == previous.get("username") and not password:
        password = previous["password"]
    if not re.fullmatch(r"[\w.+-]+@qq\.com", address, re.I | re.ASCII):
        raise ValueError("请填写完整的 QQ 发件邮箱地址")
    if (
        not re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+", recipient, re.ASCII)
        or not recipient.isascii()
    ):
        raise ValueError("请检查收件邮箱地址")
    if not password or not password.isascii():
        raise ValueError("请填写 QQ 邮箱 SMTP 授权码")
    return dict(
        enabled=True,
        host="smtp.qq.com",
        port=465,
        security="ssl",
        username=address,
        to_address=recipient,
        password=password,
    )


class DesktopServer(ThreadingHTTPServer):
    desktop = True
    allow_reuse_address = False

    def __init__(self, folder, port):
        self.folder = folder
        self.path = folder / "watchlist.json"
        self.csrf = secrets.token_urlsafe(32)
        self.guard = threading.Lock()
        self.monitors = {}
        self.email = {}
        self.watchlist = {"interval": 20, "games": []}
        self.workers = []
        super().__init__(("127.0.0.1", port), DesktopHandler)
        try:
            (folder / "data").mkdir(parents=True, exist_ok=True)
            if self.path.exists():
                self.apply(
                    json.loads(self.path.read_text(encoding="utf-8-sig")),
                    {},
                    "",
                    False,
                    save=False,
                )
        except Exception:
            self.server_close()
            raise

    def apply(self, raw, mail, token, start, save=True):
        interval, games = parse_watchlist(raw)
        token = token.strip()
        if start and not token:
            token = next((m.token for m in self.monitors.values() if m.token), "")
            if not token:
                raise ValueError("请先填写 SteamPY 登录令牌，或选择仅保存")
        if len(token) > 8192 or any(not 33 <= ord(c) <= 126 for c in token):
            raise ValueError("请检查登录令牌中是否有空格或多余字符")
        normalized = {
            "interval": interval,
            "games": [
                {
                    "game": key,
                    "title": title,
                    "alerts": [f"{c/100:.2f}" for c in levels],
                }
                for key, (title, levels) in games.items()
            ],
        }
        if save:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            tmp.replace(self.path)
        self.stop_all()
        self.watchlist, self.email = normalized, mail
        monitors = {}
        for key, (title, levels) in games.items():
            m = Monitor(
                self.folder / "data" / (key + ".sqlite3"), key, title, levels, interval
            )
            m.mail.runtime_config = mail
            if start:
                m.configure("start", token)
            monitors[key] = m
        self.monitors = monitors
        for m in self.monitors.values():
            worker = threading.Thread(target=m.run, daemon=True)
            self.workers.append(worker)
            worker.start()

    def stop_all(self):
        for m in self.monitors.values():
            m.stop()
        for worker in self.workers:
            worker.join()
        self.workers.clear()

    def public_settings(self):
        return dict(
            watchlist=self.watchlist,
            csrf=self.csrf,
            configured=any(m.token for m in self.monitors.values()),
            email=dict(
                enabled=bool(self.email),
                address=self.email.get("username", ""),
                to=self.email.get("to_address", ""),
            ),
        )


class DesktopHandler(Handler):
    def do_GET(self):
        if not self.host_ok():
            return self.respond({}, status=403)
        if self.path == "/api/settings":
            with self.server.guard:
                return self.respond(self.server.public_settings())
        if self.path in ("/setup", "/setup.js"):
            name, mime = (
                ("setup.html", "text/html")
                if self.path == "/setup"
                else ("setup.js", "text/javascript")
            )
            return self.respond(
                (ROOT / "static" / name).read_bytes(), mime + "; charset=utf-8"
            )
        if self.path == "/" and not self.server.monitors:
            self.send_response(302)
            self.send_header("Location", "/setup")
            self.end_headers()
            return
        super().do_GET()

    def do_POST(self):
        if not self.check_origin():
            return self.respond({}, status=403)
        with self.server.guard:
            if self.path == "/api/quit":
                self.respond({"ok": True})
                self.server.shutdown()
                return
            if self.path != "/api/settings":
                return super().do_POST()
            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 < n <= 65536:
                    raise ValueError("请检查清单大小")
                data = json.loads(self.rfile.read(n))
                mail = email_settings(data["email"], self.server.email)
                self.server.apply(
                    data["watchlist"],
                    mail,
                    data.get("token", ""),
                    data.get("start") is True,
                )
            except ValueError as exc:
                return self.respond({"error": str(exc)}, status=400)
            except (KeyError, TypeError, AttributeError):
                return self.respond({"error": "请检查商品和邮箱设置"}, status=400)
            except (OSError, sqlite3.Error):
                return self.respond(
                    {"error": "保存失败，请检查用户目录是否可写"}, status=500
                )
            self.respond({"ok": True})


def launch():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    folder = (
        Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
        / "SteamPYPriceDetector"
    )
    folder.mkdir(parents=True, exist_ok=True)
    # A per-user file lock survives stale port files but is released on process exit.
    with (folder / "instance.lock").open("a+b") as lock:
        port_file = folder / "port.txt"
        if sys.platform == "win32":
            import msvcrt

            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                if not args.no_browser and port_file.exists():
                    open_dashboard(int(port_file.read_text()))
                return
        try:
            server = DesktopServer(folder, args.port)
        except OSError as exc:
            if exc.errno not in (98, 10048, 10013):
                raise
            server = DesktopServer(folder, 0)
        with server:
            port_file.write_text(str(server.server_port))
            if not args.no_browser:
                open_dashboard(server.server_port)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                server.stop_all()
                port_file.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        launch()
    except Exception as exc:
        if sys.platform != "win32" or "--no-browser" in sys.argv:
            raise
        import ctypes

        ctypes.windll.user32.MessageBoxW(
            None, f"启动失败\n{exc}", "SteamPY 价格监测", 16
        )
        sys.exit(1)
