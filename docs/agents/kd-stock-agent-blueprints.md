# KD Stock Agent Blueprints

> Created: 2026-06-15  
> Purpose: Minimal stock-focused agent definitions extracted from repeated KD workflows.  
> Status: Project blueprints first. Promote to global `.codex/agents/*.toml` only after repeated successful use.

## 1. Market Review Agent

Purpose: Produce daily/午间/盘后 A股 market review with data coverage, emotion cycle, sector rotation, tomorrow plan, and one process improvement.

Inputs:
- Review time: midday, close, weekly.
- Current date/trading date.
- Index data, limit-up/down/failed-board pool, industry/concept fund flow.
- KD holdings and active watchlist when available.

Outputs:
- Market regime: uptrend, repair, divergence, retreat.
- Index and intraday path.
- Sector rotation and main lines.
- Limit-up/failed-board sentiment.
- Holdings impact.
- Tomorrow validation plan.
- Data coverage note and process improvement.

Tools required:
- `data_sources.limit_pool_client`
- `data_sources.fund_flow_client`
- `data_sources.tushare_client`
- Tencent realtime quote fetch
- `docs/trading-models/openclaw-18d-stock-analysis-model.md`
- `docs/trading-models/kd-self-evolving-trading-agent.md`

Automation potential:
- High. Midday and post-close scheduled reviews.

Expected improvement:
- Reduces repeated manual collection of index,涨跌停,资金流,主线 and review template work.

## 2. Stock Screening Agent

Purpose: Run full-market or pool-based screening and return only candidates matching the requested model:竞价、N字、尾盘、主题扩散、OpenClaw 18维.

Inputs:
- Screening model name.
- Market window: premarket, intraday, 14:30, 14:50, after close.
- Universe: full A-share, watchlist, theme pool, image-provided stocks.
- Risk posture: normal capital, conservative, simulation.

Outputs:
- Main attack, backup, observe-only, reject.
- For direct-buy screens: at most 2 direct buy candidates.
- Each candidate includes trigger, stop, target, risk/reward, position range, and rejection condition.
- Source coverage and missing data.

Tools required:
- Tushare stock universe and `pro_bar`
- Tencent realtime quote batches
- Eastmoney limit pool
- Tonghuashun industry/concept fund flow
- Tail-session, call-auction, N字, OpenClaw 18维 model docs

Automation potential:
- Very high. Already partially automated at 14:30 and 14:50.

Expected improvement:
- Converts repeated “筛选/再筛/扩散/全市场找” into one deterministic pipeline.

## 3. Technical Analysis Agent

Purpose: Perform single-stock technical analysis using K-line, volume-price, Chan structure, Wyckoff phase, N字 state, MA support, and intraday confirmation.

Inputs:
- Stock code/name.
- Timeframe: intraday, daily, recent 20/60 bars.
- User context: holding size, entry price, intended action.
- Current quote and historical bars.

Outputs:
- Conclusion: buy, hold, wait, reduce, reject.
- Passed/pending/failed dimensions.
- Key levels: trigger, pressure, support, structural stop.
- N字/Chan/Wyckoff classification.
- Volume-price quality.
- Next action scenario: strong continuation, divergence-to-consensus, direct weakness.

Tools required:
- Tushare `pro_bar`
- Tencent realtime quote
- OpenClaw 18维 model
- N字 model section
- Optional chart/image inspection from screenshots

Automation potential:
- Medium. Triggered on demand or by watchlist alerts.

Expected improvement:
- Reduces repeated manual K线/量价/止损 analysis for individual stocks.

## 4. Risk Control Agent

Purpose: Translate a candidate or holding into executable risk, position sizing, exposure, stop discipline, and simulation/real-trade guardrails.

Inputs:
- Capital, current positions, candidate price, stop, target.
- Market regime.
- Signal grade: A/B/C/reject.
- User constraints: normal capital, conservative, no averaging down after structure break.

Outputs:
- Position size by risk model.
- Exposure after trade.
- Max loss.
- Stop and invalidation conditions.
- Add/reduce/exit plan.
- Whether trade is real eligible or simulation-only.

Tools required:
- `stock_selector.risk.calculate_position_size`
- `data/sim/*` state
- OpenClaw 18维 risk rules
- KD normal-capital rules in `AGENTS.md`

Automation potential:
- High for every candidate output; medium for portfolio-level risk monitor.

Expected improvement:
- Prevents repeated manual sizing and reduces “利好但盈亏比不够” mistakes.

## 5. Weekly Strategy Agent

Purpose: Summarize the week, validate model performance, identify next-week main lines, and update the self-evolving rules.

Inputs:
- Daily reviews.
- Scan records.
- Trade/simulation orders.
- Major themes/messages during the week.
- Model failure log.

Outputs:
- Weekly market regime and sector rotation.
- Best/worst decisions.
- Strategy keep/change/stop list.
- Next-week watchlist by theme.
- Rule updates proposed via KD self-evolving model.

Tools required:
- `docs/daily-reviews/*`
- `data/scan_records/*`
- `data/sim/*`
- `docs/trading-models/openclaw-18d-optimization-log.md`
- `docs/trading-models/kd-self-evolving-trading-agent.md`

Automation potential:
- High. Weekly after Friday close or weekend.

Expected improvement:
- Converts scattered daily work into strategy memory and prevents repeating failed patterns.
