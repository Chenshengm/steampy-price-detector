# SteamPY Price Detector

用浏览器查看多个 SteamPY 国区 CDK 商品的最低在售挂单价。每个商品独立记录价格历史、绘制曲线、导出 CSV，并可按不同目标价发送邮件。程序只读价格，不下单。

## 快速开始

安装 Python 3.9 或更高版本。运行只需要 Python 标准库。

```bash
git clone https://github.com/Chenshengm/steampy-price-detector.git
cd steampy-price-detector
cp watchlist.example.json watchlist.json
```

用编辑器打开 watchlist.json，把示例商品替换为实际商品，删除不需要的条目。在 Windows 上也可以直接复制模板后重命名。

```json
{
  "interval": 20,
  "games": [
    {"game": "https://steampy.com/cdkDetail?name=cn&gameId=123456789012345678", "title": "示例游戏 A", "alerts": [33, 32]},
    {"game": "234567890123456789", "title": "示例游戏 B", "alerts": [49.90]}
  ]
}
```

- game 填 SteamPY 国区 CDK 链接或引号包裹的 gameId。不要填 Steam AppID。每个 ID 只出现一次。
- title 是显示名，留空时显示 gameId。
- alerts 是人民币单价列表，支持两位小数。空数组表示仅记录价格。
- interval 是每款商品的目标采样间隔，默认 20 秒，可设 20 到 86400 秒。修改清单后重启程序。

运行 `python3 app.py`，打开 http://127.0.0.1:8765 。可用 `--port 9000` 更改端口。

在浏览器登录 steampy.com，打开开发者工具，在应用 → 本地存储 → steampy.com 找到 accessToken。将值粘贴到本机仪表盘，点击“全部开始”。顶部下拉框切换商品，开始和暂停对全部商品生效。关闭页面后 Python 继续采集，Ctrl+C 退出。

## 数据与提醒

每个商品的记录和提醒状态保存在 data/目录下以 gameId 命名的 SQLite 文件中。曲线支持最近 1 小时、6 小时、24 小时和 7 天。CSV 包含所选商品全部记录，时间为 UTC，仪表盘显示北京时间。

如需邮件，复制 mail.example.json 为 mail.json，按邮箱服务商要求填写主机、端口、用户名、SMTP 授权码、收件地址和加密方式（ssl 或 starttls），将 enabled 改为 true。发件地址留空时使用用户名。运行 `python3 mail_alerts.py --test` 会发送一封测试邮件。修改邮箱配置后，下次有效采样会重新读取。

首次有货且单价低于或等于门槛时发送提醒。同时达到多档时合并发信。价格涨回对应门槛以上后重新启用该档。无库存和查询失败不会重置提醒。发信失败后等待 5 分钟，届时仍达标才重试。

## 测试

`python3 -m unittest -v` 在本地验证价格解析、商品隔离、配置和邮件去重。测试不需要账号，不发送真实邮件。

## 使用边界

仅监听本机地址，远程使用时通过 SSH 转发同一端口。令牌只保存在进程内存中，重启后需重新输入。请勿公开令牌、mail.json 或数据库。Linux 可执行 `chmod 600 mail.json`。

本项目使用 SteamPY 的非官方挂单接口，按商品读取最多 5 页并取库存大于零的最低单价。价格不含可能的附加费用，分页期间挂单可能改变。遇到缺失数据或超出页数限制时留空，遇到限流或网络异常时延长间隔，登录过期后需重新输入令牌。请遵守平台使用规则并根据商品数量调整查询频率。
