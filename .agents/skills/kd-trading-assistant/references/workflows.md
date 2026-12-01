# 按问题找证据

表内反引号路径相对金融项目根目录。先取当前交易日历与行情时点。历史文档用于提取方法和反例，盘中结论需要本轮数据。

| KD 的问题 | 先打开或运行 | 要解决的判断 |
|---|---|---|
| 盘前、周末、消息找机会 | `docs/market-news-collection-protocol.md`、`docs/event-outlook/README.md`、当月基础台账与最新修订；产业科技线索补 `docs/trading-models/serenity-message-distillation-skill.md` | 全网发现后按沪深北、海外与行业对账，列实际成功来源、翻页与缺口。核未来7日及30日重要事件的原始时区、北京时间、已确认或预期。沿产业链查到公司公告或业务证据，再看市场是否认可。|
| 全市场、盘中找前排 | `scripts/tushare_full_market_daily.py` 用于指定日横截面；盘中用 `a_share_cockpit/breadth.py`、`data_sources/fund_flow_client.py`、`data_sources/limit_pool_client.py`；核算口径见 `docs/trading-models/2026-11-23-market-breadth-arms-v1.md` | 按上涨家数、上涨股成交额占比与指数分别判断。量价、事件、缩量回踩分别发现线索，避免一个成交额榜漏掉整个模式。全市场逐股扫描按 `docs/trading-plans/2026-11-26-full-scan-reporting-rule.md` 留明细与覆盖分母。|
| 集合竞价、一进二、连板接力 | `docs/trading-models/call-auction-stock-selection.md`、`docs/trading-models/one-to-two-stock-selection.md`，调用已安装的 `kd-relay-cycle`；替代入口 `docs/trading-models/2026-11-24-relay-decision-logic.md`、`docs/trading-models/2026-11-24-relay-decision-validation-v03.md` | 9:25分清指示与成交；按上一日同层全体核晋级，分别判板位、首选股票和可成交性。涨停封死或无卖一时保留预测记录。|
| 单股、持仓、现在有没有买点 | 先运行 `python3 -m data_sources.stock_research_client CODE.EXCHANGE --timeout 18`。读 `docs/trading-models/2026-09-18-execution-clarification-v1.md`、`docs/trading-models/2026-11-13-no-signal-model-audit-v1.md`。持仓要区分已有可卖和当日新仓。 | 逐项核 `status/data_mode/as_of/stale`；快照缺分时则补完成柱和报价。分别列通过／待核／失败、触发／否决、结构止损、正常资金风险，另交代 333-small 可行性。持仓成本、可卖量未知时给条件判断。|
| N 字、首次回踩、趋势修复 | `docs/trading-models/n-pattern-series-study.md`、`docs/trading-plans/2026-11-23-course-restoration-audit-v1.md`、`docs/trading-models/2026-11-15-mi-review-experience-v1.md`。实验专用 `data/paper-trading/first-retest-v1/protocol.md`、`scripts/audit_retest_touch.py` | 保留原课程严格／宽口径、H1确认、确认后首次回踩三个研究问题及各自版本。量按启动、回调、恢复的周期比；日线条件使用已收盘数据。盘中曾经进区须按建卡后路径验，同窗口成交另查。|
| 尾盘隔夜 | `docs/trading-models/tail-session-overnight-stock-selection.md`，再查公告、事件、持有结构 | 14:30初筛与14:50复筛分别留时点，核临收盘承接、板块联动、次日兑现空间与跳空损失。收盘竞价不充当可连续成交盘口。|
| 公司是否真受益、资金席位怎么看 | 市场公告先用 `scripts/cninfo_market_announcement_scan.py`，个股用 `scripts/official_announcement_verify.py` 找发行人原件；需要财务或龙虎榜时核对披露期、交易日及席位口径 | 把已签订单、历史供货、互动答复和市场猜测分层。验收入占比、业绩风险、解禁减持、监管公告；龙虎榜只能支持意图推断。用量价和板块反应决定是否值得跟。|
| 日复盘、周复盘、模型输在哪里 | `docs/daily-reviews/`、`docs/trading-plans/kd-candidate-forward-tracker.md`、`docs/trading-models/kd-self-evolving-trading-agent.md`；专门经验可从 `openclaw-memory-consolidated.md`、`stock-reports/` 和 `docs/trading-models/openclaw-18d-optimization-log.md` 按标的／模式检索 | 日复盘先全场，再看指数路径、成交、轮动、指标、缠论、涨跌停与炸板、持仓与偏差。回放核心股竞价、首次分歧、修复或失效，写强延续／分歧修复／直接走弱三种剧本的触发、动作、止损和仓位。周复盘按同版本净结果、未成交和漏选对照查原因。|

## 规则冲突与取数失败

- 研究分层沿 18 维正常资金模式，单笔计划风险通常为本金的0.5%–1%，总敞口上限弱市30%、中性50%、强市70%，结构破坏停止加仓。发布“可执行”再查 `config/trading_rules.json` 的候选、每日数量、审计重启门槛及其范围。当前审计口径要求 A 级、可核分≥88，B 级和直接突破追价受限；B 级修复仍可按原模式研究。研究评分缺失时列依据和待核。每次调用核对新版本及独立验收记录。
- 参考 `docs/data-source-repair-2026-09-07.md`、`docs/data-source-repair-2026-10-21.md`、`docs/data-source-recovery-2026-11-08.md`。指数可用腾讯／独立报价交叉；行业先用项目资金客户端，盘后可补 Tushare 指定日行业。涨跌停池取具日期的源并核板制，官方池缺失时给具名替代及定义差异。分钟源可比较 Tushare 与腾讯。资金字段、量额单位、交易阶段、行情日和接收时点逐组件核。同轮尝试可用备用源后仍缺的数据写明影响。
- 已有扫描台的 `stock_selector/scoring.py` 可复用作粗排；检查行的来源和截止时刻，样例数据只做演示。研究请求直接调用只读取数模块，扫描台后台循环、通知、模拟订单各沿原有授权。模拟成绩只认对应账本与费用。
- 需要补证时按现有连接选 Tushare、交易所／巨潮原文、Vibe Research 的可溯源数据，或用 Scrapling 做公开分页提取。资金观点需核源端定义。旧 333、小资金周目标、模拟日收益目标按各自协议定位。历史记忆中的玄学、作者叙事和工具自带分数均无独立盈利证据。
