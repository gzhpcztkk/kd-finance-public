# Layered intraday emotion implementation plan

> Execute the approved design with test-driven implementation and independent specification/code reviews. Preserve the existing dirty feature checkout and parent workspace; no blanket commit or new worktree copying credentials.

**Goal:** Separate today's timestamp-qualified breadth/index strength from completed-three-day emotion; show pool member quote times without manufacturing pool membership time.

**Architecture:** A pure Python module derives an `intraday` evidence envelope and `quoteVerification` for each pool when the existing market response is served. Reuse existing breadth constituents and three index quotes, no new fetches, accounts or polling. Frontend renders separate cards and expires confirmations by local clock without network activity.

**Tech stack:** Python unittest, React/TypeScript/Vitest, Node test, Vite, existing readonly gateways.

## Approved definition

- `intraday-breadth-index-v1`: current full listed-A universe (including ST) and three indexes; not non-ST three-day cycle, board sentiment, order flow, or trade permission. This is an explicit descriptive research rule, not a tested trading strategy.
- Only verified open-day continuous trading (09:30–11:30, 13:00–14:57), same-day source times within 120 seconds, full coverage, and aggregate min/max skew <=120 seconds can produce a classification.
- Breadth ratio = up/(up+down), excluding flat/no-trade; denominator zero blocks. Above 50% plus >=2 positive indexes => 偏强; below 50% plus >=2 negative => 偏弱; otherwise 信号混合. No arbitrary weighted score or probability.
- Lunch => 午间暂停; preopen/auction => 非连续交易时段; after close/closed day => 非盘中时段. Missing/stale/future/invalid/calendar disagreement => 暂不能判断. Do not reuse yesterday's conclusion.
- Pool `asOf` remains date-only. Separate `quoteVerification` reports matched valid member quote time range and verified/expected count. Missing, duplicate, stale, no-trade, invalid-price members cannot count verified; zero-member pool does not invent a timestamp. Member quotes do not prove current pool completeness or that a stock is still limit-up/down. No pool figures contribute to intraday judgment.
- Preserve source metadata internally; frontend shows list date, quote time range, stale/missing notices only. Completed-day card explicitly titled 收盘三日情绪. Readonly and manual refresh retained.

## Task 1: Python evidence layers

完成状态（2026-10-27）：任务 1、2 已完成；任务 3 的候选/正式设备尺寸测试、备份替换、外网只读接口核对和清理已完成。真实手机原入口视觉验收仍未确认，私有 Site 读屏工具超时，未当作通过。详细验收记录见 ROOT `docs/cockpit-intraday-layers-2026-10-27.md`。506 项测试通过；正式资源 `index-BWBb0WtC.js`。

Files: ROOT `a_share_cockpit/intraday.py`, `tests/test_cockpit_intraday.py`, narrow integration in `a_share_cockpit/market.py` `_serve`.

- [ ] Write synthetic pure-function tests for strong/weak/mixed and every time/coverage/identity gate; observe red.
- [ ] Implement `apply_intraday_layers(data, now)` called after `_serve` revalidates cached components. No I/O. Recompute all added fields rather than trusting previous values.
- [ ] Test partial pools, duplicate members, stale retained components, empty pools, different dates, no-trade rows and min/max timestamps. Run `python3 -m unittest tests.test_cockpit_intraday tests.test_cockpit_market`.
- [ ] Independent spec and Python quality review; fix findings before production restart.

## Task 2: frontend presentation and expiry

Files: V2 `src/kd/intraday.ts`, `IntradayPanel.tsx`, associated tests, `model.ts`, `market.tsx`, `review.tsx`, `stock/EmotionPanel.tsx`, `src/App.tsx`.

- [ ] Add failing tests for separate headings, pool date/member times, no provider identifiers, stale-fetch suppression and clock expiry. Use server-provided evidence only, never recompute strength from unqualified pool counts.
- [ ] Add typed contracts and pure validator/view selector, then compact UI. Pass retained-fetch stale flag through overview/review/mainline pool displays. Recheck local time every 15 seconds and on visibility/focus; no data fetch from the clock hook.
- [ ] Run all Vitest/Node suites and correct-base build: `VITE_KD_BASE=/v2 npm run build -- --outDir dist-intraday-candidate`.
- [ ] Independent spec and code review, repair all blocking findings.

## Task 3: acceptance and replacement

- [ ] Candidate loopback preview uses production readonly gateway with candidate dist. Verify real data responses; no synthetic market facts in production.
- [ ] Desktop and 360/390/430px mobile: cards, expansion, navigation, no overflow; preserve distinct data dates. Record screenshot through supported browser tooling.
- [ ] Back up exact live static dist and changed Python service sources as available. Replace only tested files/build; restart V1 for new serve-time layer and V2 only if needed. Keep bridge, tunnel, Site proxy and audience unchanged.
- [ ] Check final `/v2/` asset prefix, GET API schemas, POST 405 and external authenticated bridge assets/data. If private-Site browser automation remains unavailable, explicitly report the limitation rather than claim full phone E2E.
- [ ] Record evidence, current scope/limits and versioned rule. Stop owned preview. Do not commit unrelated dirty files or expose secrets.
