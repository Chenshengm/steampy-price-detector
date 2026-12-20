import json
import re
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit, parse_qs


def parse_game(value):
    value = str(value).strip()
    if "://" in value:
        url = urlsplit(value)
        params = parse_qs(url.query, keep_blank_values=True)
        if (
            url.scheme != "https"
            or url.hostname not in ("steampy.com", "www.steampy.com")
            or not url.path.rstrip("/").endswith("/cdkDetail")
            or params.get("name") != ["cn"]
            or len(params.get("gameId", [])) != 1
        ):
            raise ValueError("请提供 SteamPY 国区 CDK 详情链接")
        value = params["gameId"][0]
    if not re.fullmatch("[1-9][0-9]{0,23}", value):
        raise ValueError("gameId 必须为正整数字符串")
    return value


def load_watchlist(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"), parse_float=Decimal)
    return parse_watchlist(data)


def parse_watchlist(data):
    interval = data.get("interval", 20)
    if type(interval) is not int or not 20 <= interval <= 86400:
        raise ValueError("interval 应为 20 至 86400 之间的整数秒")
    games = {}
    if not isinstance(data.get("games"), list) or not data["games"]:
        raise ValueError("请至少配置一个商品")
    for item in data["games"]:
        game = parse_game(item["game"])
        if game in games:
            raise ValueError("存在重复的 gameId")
        title = item.get("title") or game
        if not isinstance(title, str) or not title.isprintable():
            raise ValueError("商品名不可包含控制字符")
        thresholds = set()
        if not isinstance(item.get("alerts", []), list):
            raise ValueError("alerts 应为数组")
        for amount in item.get("alerts", []):
            try:
                value = Decimal(str(amount))
                if (
                    not value.is_finite()
                    or not 0 < value <= 100000000
                    or value.as_tuple().exponent < -2
                ):
                    raise ValueError()
                thresholds.add(int(value * 100))
            except (InvalidOperation, ValueError):
                raise ValueError("提醒价格必须为正数，最多两位小数")
        games[game] = (title, sorted(thresholds, reverse=True))
    return interval, games
