# SteamPY Price Detector

同时追踪多个 [SteamPY](https://steampy.com/) 国区 CDK 商品的**最低在售挂单价**。在本机浏览器查看实时曲线，为每款游戏设置多档目标价，达到目标后通过邮件接收商品链接。

**Python 3.9+** · 仅使用标准库 · 默认每 20 秒采样 · SQLite 本地存储 · CSV 导出

[快速开始](#快速开始) · [监测多款游戏](#监测多款游戏) · [邮件提醒](#邮件提醒) · [后台运行](#后台运行) · [常见问题](#常见问题)

## 实测曲线

![《人中之龙８外传 Pirates in Hawaii》最低挂单价曲线，10 月 11 日下午从约 34 元降至 33 元附近，最低 32.88 元](docs/images/price-history.png)

[查看原图](docs/images/price-history.png) · 由 2026 年 10 月 10 日 10:38 至 12 日 00:09 的 **6,460 次有效采样**绘制，时间均为北京时间。

以《人中之龙８外传 Pirates in Hawaii》为例，假设将提醒价设为 `[33, 32]`，这段行情会怎样触发邮件？

| 10 月 11 日 | 最低挂单价 | 提醒结果 |
| --- | ---: | --- |
| 15:14 | ¥33.00 | 首次达到 ¥33，发送一封邮件 |
| 15:23 | ¥32.88 | 降到全程最低价，仍高于 ¥32，继续等待下一档 |

## 快速开始

准备好 Python 3.9 或更高版本和一个已登录的 SteamPY 账号。只查看价格曲线时，完成以下三步即可。

### 1. 下载项目

```bash
git clone https://github.com/Chenshengm/steampy-price-detector.git
cd steampy-price-detector
```

也可以[下载 ZIP](https://github.com/Chenshengm/steampy-price-detector/archive/refs/heads/main.zip)，解压后在包含 `app.py` 的目录打开终端。

### 2. 选择商品

在项目根目录新建 `watchlist.json`。以下配置可以直接用于监测图中的[示例商品](https://steampy.com/cdkDetail?name=cn&gameId=849764536545185792)。

```json
{
  "interval": 20,
  "games": [
    {
      "game": "https://steampy.com/cdkDetail?name=cn&gameId=849764536545185792",
      "title": "人中之龙８外传 Pirates in Hawaii",
      "alerts": [33, 32]
    }
  ]
}
```

换游戏时，在 SteamPY 打开目标游戏的**国区 CDK 详情页**，将地址栏中的完整链接粘贴到 `game`，再修改 `title` 和 `alerts`。

### 3. 启动采集

```bash
python3 app.py
```

Windows 可使用 `py app.py`。打开 [本机仪表盘](http://127.0.0.1:8765)，然后执行以下操作。

1. 在已登录的 SteamPY 标签页按 **F12**，进入 **应用（Application）→ 本地存储（Local Storage）→ https://steampy.com**。
2. 复制 `accessToken` 的值，粘贴到仪表盘的 **SteamPY AccessToken** 输入框。
3. 点击 **全部开始**。出现“有库存 · 查询成功”后，图表会显示第一个采样点，后续采样会逐步连成曲线。

关闭浏览器标签页后，Python 进程仍会继续采集。按 **Ctrl+C** 退出程序。重启后历史记录会保留，登录令牌需要重新填写。

## 监测多款游戏

复制 [watchlist.example.json](watchlist.example.json) 为 `watchlist.json`，将模板中的示例 ID 换成实际商品 ID。每款游戏在 `games` 数组中占一条记录。

| 字段 | 填写方式 |
| --- | --- |
| `interval` | 所有商品共用的目标采样间隔，单位为秒。默认 `20`，取值为 `20` 到 `86400` 的整数 |
| `games[].game` | 国区 CDK 详情链接，或链接中 `gameId=` 后的数字字符串，例如 `"849764536545185792"`。每个 SteamPY 商品 ID 只填一次 |
| `games[].title` | 仪表盘和邮件中的显示名称。省略时显示商品 ID |
| `games[].alerts` | 人民币目标价数组，支持两位小数，例如 `[49.90, 45]`。填 `[]` 或省略时只记录价格 |

修改 `watchlist.json` 后重启程序。仪表盘顶部的下拉框只切换当前查看的商品，**全部开始**和**全部暂停**对清单中的所有商品生效。

### 查看曲线与导出数据

- 选择 **1 小时、6 小时、24 小时或 7 天**，查看该时段的最高价、最低价和有效采样数。将鼠标移到曲线上可查看具体时间和价格，虚线表示各档目标价。
- 点击 **导出该商品 CSV**，下载该商品的全部历史记录。文件包含 UTC 时间 `timestamp_utc`、人民币挂单单价 `price_cny` 和采样状态 `status`。仪表盘按北京时间显示。
- 每款商品的历史记录和提醒状态保存在 `data/<gameId>.sqlite3`。迁移到另一台机器时，停止服务后复制 `watchlist.json` 和 `data/` 即可接续历史。

## 邮件提醒

所有商品共用一份邮箱配置，每款商品按自己的 `alerts` 判断是否发信。邮件包含商品名称、当前最低挂单价、达到的目标价、采样时间和 SteamPY 详情链接。

### 以 QQ 邮箱为例

1. 登录 [QQ 邮箱](https://mail.qq.com/)，按[官方说明](https://help.mail.qq.com/detail/106/985)开启 SMTP 服务并生成授权码。
2. 将 [mail.example.json](mail.example.json) 复制为 `mail.json`，按下例填入邮箱地址和授权码。发件人和收件人可以使用同一个邮箱。

```json
{
  "enabled": true,
  "host": "smtp.qq.com",
  "port": 465,
  "security": "ssl",
  "username": "你的QQ号@qq.com",
  "password": "QQ邮箱生成的SMTP授权码",
  "from_address": "",
  "to_address": "收件人邮箱"
}
```

3. 在项目目录运行以下命令，检查收件箱中是否收到“SteamPY 价格提醒测试”。

```bash
python3 mail_alerts.py --test
```

`from_address` 留空时使用 `username` 发信。其他邮箱可按服务商提供的参数选择 `ssl` 或 `starttls`。修改 `mail.json` 后，配置会在下一次有提醒目标的商品取得有效价格时生效。

### 什么时候会再次发信？

以 `[33, 32]` 为例，价格从 ¥34 直接降至 ¥31.90 时，两档提醒合并为一封。随后如果回升至 ¥32.50，再跌到 ¥32，只有 ¥32 这一档会重新触发。每一档都要等价格**涨到该档以上**才会重新启用。

无库存和查询失败会保留原有提醒状态。发信失败后，程序会等 5 分钟，再根据新的有效价格决定是否重试。

## 后台运行

在安装了 tmux 的服务器上，进入项目目录并启动独立会话。

```bash
tmux new-session -d -s steampy-watch 'python3 app.py'
```

在自己电脑的终端执行端口转发命令，将 `user@server` 换成服务器的 SSH 登录地址。

```bash
ssh -N -L 8765:127.0.0.1:8765 user@server
```

打开 [本机仪表盘](http://127.0.0.1:8765)，填写令牌并点击 **全部开始**。断开 SSH 后，tmux 中的采集程序会继续运行。再次查看仪表盘时，重新建立端口转发即可。

| 操作 | 命令或按键 |
| --- | --- |
| 回到服务器上的采集终端 | `tmux attach-session -t steampy-watch` |
| 离开会话并继续运行 | 按 **Ctrl+B**，松开后按 **D** |
| 停止服务 | 回到采集终端后按 **Ctrl+C** |

## 常见问题

**怎么判断当前显示的价格有多新？**

“最近有效最低价”下方会显示采样时间。每次采样从有库存的挂单中取最低单价，右侧“下次查询”显示最新查询状态和倒计时。

**为什么曲线上有缺口？**

查询超时、无库存或挂单超过 5 页时，该次价格留空。相邻采样间隔超过设定值的 2.25 倍时，图表也会断开连线。导出 CSV 后查看 `status` 列即可定位对应记录。

**显示登录过期怎么办？**

重新登录 SteamPY，复制最新的 `accessToken`，在仪表盘填写后点击 **全部开始** 或 **更新全部登录状态**。如果在本地存储中找不到令牌，可在开发者工具的“网络”面板查看 `listSale` 请求头中的 `accesstoken`。

**端口 8765 已被占用怎么办？**

运行 `python3 app.py --port 9000`，然后打开 [http://127.0.0.1:9000](http://127.0.0.1:9000)。

## 运行测试

```bash
python3 -m unittest -v
```

测试覆盖商品链接解析、价格和库存筛选、不同商品的历史记录隔离，以及邮件合并、去重和重试。
