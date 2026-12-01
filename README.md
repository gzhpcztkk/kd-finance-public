# KD 实时选股软件


公开版收录源码、模型、复盘和可分享的研究输出。真实账户记录、需要授权的数据源原始批量响应和本机接入配置另行保管。公开版的自选股初始清单为空，可自行填写。

## 从哪里开始

| 想了解什么 | 资料入口 |
| --- | --- |
| 看项目如何取数和运行 | [选股台源码](stock_selector/)和[数据客户端](data_sources/) |
| 核对交易规则 | [18 维模型](docs/trading-models/openclaw-18d-stock-analysis-model.md)和[研究方法目录](docs/trading-models/) |
| 阅读市场判断和当时的依据 | [按日期的复盘](docs/daily-reviews/)和[历史交易计划](docs/trading-plans/) |
| 查研究成果和回测 | [研究资料目录](data/research/) |
| 查看驾驶舱与移动提醒 | [应用源码](apps/) |

这些报告保留写作日期。阅读某一天的市场结论时，应以该报告标注的数据时间为准。

本项目把 OpenClaw 记忆里的 A 股选股纪律固化为一个本地 Web 选股台。

## 启动

推荐使用本地私密文件 `.env.local`：

```text
TUSHARE_TOKEN="你的token"
```

`.env.local` 已被 `.gitignore` 忽略，不会进入仓库。

```bash
python3 -m stock_selector.server --host 0.0.0.0 --port 8765
```

打开：

```text
http://127.0.0.1:8765
```

如果没有设置 `TUSHARE_TOKEN`，软件会进入明确标注的样例模式，不会伪装成实时行情。

## 当前能力

单股研究优先使用带超时和来源标注的入口：

```bash
python3 -m data_sources.stock_research_client 002580.SZ --timeout 18
```

Tushare报价、腾讯前复权历史日线、东财个股资金、同花顺行业四项并行，各项默认18秒期限。`ok`不等于实时：必须同时看`data_mode`、`as_of`、`stale`。源端无行情时戳时明确标记未验证，跨日资金不冒充今天；不会修改交易账户。字段映射、验证与剩余限制见[修复记录](docs/data-source-repair-2026-09-07.md)。

- 本地 Web 扫描台。
- `/api/health` 健康检查。
- `/api/data-health` 全市场必需数据源检查。
- `/api/fund-flow?limit=20` 行业资金流；交易时段标记为 `live`，休市时标记为 `latest_close`。
- `/api/scan` 选股扫描。
- `/api/watchlist` 读取和保存观察池。
- `/api/position-size` 按以损定仓公式计算仓位。
- `/api/records` 查看最近扫描记录。
- `/api/sim` 查看两个模拟盘账户、订单和通知。
- 后台默认每 5 分钟自动扫描一次。
- Tushare 初始化统一引用 `data_sources/tushare_client.py`。
- 样例模式和实时模式分离标注。
- 扫描记录写入 `data/scan_records/`。
- 不下单、不发外部消息、不替 KD 做最终交易决定。
- 自动买入只作用于模拟盘，且非实时数据不会触发自动买入。
- 模拟盘分为 `333-small` 和 `conservative` 两套账户。
- 自动模拟规则记录在 `config/trading_rules.json` 和 `docs/trading-rules/codex-auto-rules.md`。

## 双模拟盘

`333-small`：

```text
本金 13000
股价 > 15 元不买
每次只买 100 股
单股最多 300 股
总持仓金额最多 5000
只在盈利确认后加第二笔/第三笔
```

`conservative`：

```text
本金 100000
只买实时高确定性候选
单股通常不超过 10%
总仓通常不超过 40%
```

## 观察池

观察池文件：

```text
config/watchlist.json
```

页面里也可以直接编辑，每行格式：

```text
600111.SH,北方稀土,稀土
```

## 以损定仓

公式：

```text
每笔可承受亏损 = 总资金 × 风险百分比
每股风险 = 买入价 - 结构止损价
可买股数 = 每笔可承受亏损 ÷ 每股风险
```

软件按 A 股一手 100 股取整，并默认执行 KD 保守规则：单股暴露通常不超过 10%。

## 评分纪律

- 龙头优先。
- 成交量放大超过 200% 加权。
- 底部首次启动加权。
- 回调缩量、地量群加权。
- 明显追高、跟风、量能不足降权。
- 非实时数据必须降权并提示风险。
