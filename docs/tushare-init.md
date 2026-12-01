# Tushare 初始化方式

来源：KD 于 2026-06-08、2026-06-29、2026-07-01 提供的接口调用要求，以及桌面文件 `/Users/local-user/Desktop/tushare.docx`。

## 核心规则

后续实时选股软件统一从 `data_sources/tushare_client.py` 初始化 Tushare，不要在各处重复写初始化代码。

KD 明确要求：盘面分析、个股分析、尾盘选股、收盘复盘优先按此文件初始化 Tushare；不要因为东方财富、同花顺、腾讯等备用源失败，就跳过 Tushare。

默认使用 KD 指定的新 Tushare HTTP/MCP 代理地址：

```python
pro._DataApi__http_url = "https://api.tushare.pro"
```

如果显示 Token 不对，先检查是否漏了上面这行。后续所有代码必须引用 `data_sources/tushare_client.py` 初始化，不要在业务代码里重复写 token、endpoint 或 `ts.pro_api(...)`。

## 使用方式

先在本地环境设置 token：

```bash
export TUSHARE_TOKEN="你的token"
export TUSHARE_API_URL="https://api.tushare.pro"
```

普通 Pro API：

```python
from data_sources.tushare_client import get_pro_api

pro = get_pro_api()
df = pro.index_basic(limit=5)
print(df)
```

`pro_bar` 必须注入 `api=pro`，后续统一用封装函数：

```python
from data_sources.tushare_client import pro_bar

df = pro_bar(ts_code="000001.SZ", limit=3)
print(df)
```

## 安全要求

- 不把 token 明文写进仓库文件。
- 选股软件启动时从 `TUSHARE_TOKEN` 环境变量或被 git 忽略的 `.env.local` 读取。
- `TUSHARE_API_URL` 默认值为 `https://api.tushare.pro`。
- 行情结果必须标注数据来源和获取时间。

## MCP 配置

本地 MCP 配置保存到被 git 忽略的 `.mcp.json`，服务名为 `stock_api`。当前会话不会自动热加载新增 MCP；需要重启或重新加载 MCP 后才会在工具列表中出现。

## 盘中数据优先级

盘中分析默认优先使用本接口，不能因为个别新闻接口无权限而放弃整套数据源：

```text
1. Tushare `rt_k`：个股实时价、开高低、成交量和成交额的主来源。
2. Tushare `rt_min`：个股当日实时分钟线主来源，用于分时承接、尾盘模型、盘口回放，必须校验返回 `time` 属于当日。
3. Tushare `stk_mins`：个股历史分钟线主来源，不能因代理缓存回传上一交易日数据就当作当日分时。
4. Tushare `stk_auction`：集合竞价主来源，用于竞价量价、竞价金额、量比、竞价强弱判断。
5. Tushare `index_daily`：指数日线主来源；指数实时/分钟线要使用指数专用接口，不要误用 `rt_k`。
6. Tushare `daily` / `daily_basic` / `moneyflow`：个股日线、估值、盘后资金确认。若盘中尚未落库，标记“待收盘确认”。
7. 腾讯行情/东方财富：仅作为实时指数、涨跌停池、Tushare 单接口失败时的交叉或兜底源。
8. Tushare `news` / `major_news`：当前账号可能返回 403；失败后改用巨潮公告、Google News RSS、原始产业媒体，并标注证据等级。
```

## 盘中空返回处理

这三类空响应不能混为“数据源不可用”：

1. 指数 `rt_k` 为空：这是接口范围限制。改用 `rt_min`，通过
   `fetch_realtime_index_snapshot()` 生成当日指数快照；不可改用昨日
   `index_daily` 冒充实时。
2. 当日 `daily` 为空：这是收盘落库前的正常状态。盘中全A横截面固定用
   `stk_auction` + 腾讯实时报价，个股用 `rt_k`；收盘后再使用 `daily`、
   `daily_basic`、`moneyflow` 做确认。
3. `stk_mins` 当日为空或返回旧日：这是历史分钟库/代理缓存行为。盘中必须
   改用 `rt_min`，并校验分钟时间属于当日；不满足则标记分钟路径不可用。

盘中健康检查的合格标准：单个股票 `rt_k` 成功、指数 `rt_min` 成功、抽样
个股 `rt_min` 成功、`stk_auction` 成功。`daily` 是否在盘中落库不作为实时
源可用性的判断条件。

每次盘中报告必须写明：

```text
实时行情：Tushare rt_k，获取时间。
分钟数据：Tushare stk_mins；若只取到前一交易日分钟线，必须明说。
竞价数据：Tushare stk_auction。
资金数据：若未收盘或接口返回空，标记“待收盘/待接口确认”。
新闻：写明接口权限状态与替代来源。
```

如果 KD 质疑“为什么不用 Tushare”，先执行最小健康检查：

```bash
scripts/tushare_query.sh index_basic '{"limit":3}'
scripts/tushare_query.sh rt_k '{"ts_code":"603005.SH"}'
scripts/tushare_query.sh stk_mins '{"ts_code":"603005.SH","freq":"1min"}'
scripts/tushare_query.sh stk_auction '{"ts_code":"603005.SH","trade_date":"20260702"}'
```

只有这两项失败，才允许把 Tushare 标记为不可用；如果其中一项成功，必须说明“可用范围”，例如 `rt_k` 可用于个股实时，但 `daily` 盘中可能尚未落库。

## 已验证接口状态

2026-07-02 盘中验证：

- `rt_k`：可用，返回个股实时开高低收、成交量、成交额。
- `rt_min`：可用，返回A股当日分钟线；盘中分钟数据统一优先调用此接口，并校验返回 `time` 属于当日。
- `stk_mins`：可用作历史分钟线；不能把代理缓存的前一交易日数据当实时分时。
- `stk_auction`：可用，返回集合竞价成交量、竞价价、竞价金额、量比、换手等。
- `daily`：可用，返回个股日线。
- `index_daily`：可用，返回指数日线。
- `rt_k` 查询指数代码返回空，不能据此判断 Tushare 不可用；应改用指数专用接口或腾讯/东方财富兜底。
- `moneyflow` 单票盘中可能返回空，必须标记为“待确认”，不可伪造资金流。

## 请求节流

`rt_k` 在短时间并发请求过多时可能返回 HTTP 429。盘中监控应按代码串行或小批次限速调用；只有单只 Tushare 请求失败时，才切换腾讯行情交叉源，并在报告中注明。
