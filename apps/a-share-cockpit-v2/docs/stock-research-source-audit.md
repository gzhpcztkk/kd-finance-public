# Stock research source audit

Audit date: 2026-10-26. This is a static inspection of existing local modules only; no network probes were made. Rows describe implemented code paths, not current endpoint availability or account entitlement.

The initial inventory below remains a static baseline. The separate Task 2 probe log appended below records later bounded live requests and must not be interpreted as blanket source qualification.

## Repository baseline

| Repository | HEAD | Working tree at audit start |
|---|---|---|
| V2 (`apps/a-share-cockpit-v2`) | `26a575e9e8934808837431a11982180a21865416` | Clean (`git status --short` empty) |
| SITE (`apps/a-share-cockpit-cloud/site`) | `8ad574ba2c732fac0fcd8c3ef21bd02644f58c24` | Clean (`git status --short` empty) |

## Dataset and channel inventory

| Dataset | Provider / channel | Upstream origin | Permission basis | Field definition / unit | Expected frequency | Local verification evidence | Coverage / limits |
|---|---|---|---|---|---|---|---|
| Single-stock quote snapshot | Tushare `rt_k` via `data_sources.tushare_client.fetch_realtime_quote`; research adapter `data_sources.stock_research_client.fetch_quote` | Tushare service, through the configured Tushare HTTP endpoint | Requires configured Tushare credential; no credential value is recorded here. Entitlement is not established by code inspection. | Snapshot row; low/high/close validated; `as_of` intentionally unknown, `fetched_at` is retrieval time; volume in hands, amount in CNY | On-demand snapshot | Local code checks requested symbol and OHLC bounds; source/time mode marked `snapshot_unverified` | One requested equity at a time. No exchange event time, so do not label as precisely timed/live. |
| Daily OHLCV | Tencent `fqkline` `qfqday` through `stock_research_client.fetch_daily_prices` | Tencent quote/kline service | Public endpoint in source; code inspection does not establish service terms or present availability | Completed prior-session qfq bars; OHLC and volume, `volume_hands`; excludes current date's candle | On-demand; endpoint request asks for up to 180 bars | Rejects missing qfq series, future/duplicate bars and invalid OHLCV; records `adjustment=qfq`, historical mode, last bar date | Single symbol; prior completed sessions only; no unadjusted substitution. |
| Intraday stock minute bars | Tushare `rt_min` (and separately historical `stk_mins`) via `tushare_client` | Tushare service | Configured Tushare credential and endpoint; actual entitlement unknown | Timestamped OHLC minute rows; only rows matching requested session date survive | Endpoint frequency parameter, on demand | Local code rejects wrong-day/empty responses; `rt_min` and historical `stk_mins` are kept distinct | Requested stock/session only; code comments warn historical archive may return a prior date. |
| Individual stock main-flow snapshot | Eastmoney `ulist.np` through `stock_research_client.fetch_fund_flow` | Eastmoney | Direct public endpoint in code; availability/terms not checked in this audit | `f62` main net CNY, `f72` large net, `f66` extra-large net, `f184` percent; definition is supplier-classified large + extra-large net, not institutional account flow or CVD | On demand; market timestamp from `f124` | Validates symbol, timestamp, amount/percent consistency, bucket sum and stale/data mode; endpoint-specific field mapping is documented in code | One requested stock; direct hosts are Eastmoney mirrors, not independent sources. |
| Individual stock daily flow fallback | Tushare `moneyflow_dc` plus Tushare `daily`, via `stock_research_client.fetch_daily_fund_flow` | Eastmoney DC dataset delivered through Tushare; same Eastmoney-origin flow evidence | Configured Tushare credential and endpoint; entitlement unknown | Eastmoney DC supplier bucket classification, amount converted from 10k CNY to CNY; turnover from daily amount (thousand CNY to CNY); trade-date precision | Daily completed session; can be historical/stale intraday | Verifies exchange calendar session, requested symbol/date, close match, ratio and bucket consistency; labels no intraday confirmation | One requested stock/session; **DC via Tushare remains Eastmoney-origin** and must not count as independent confirmation of direct Eastmoney. |
| Industry fund flow | Tonghuashun through `data_sources.fund_flow_client.industry_fund_flow_with_status`, called by `stock_research_client.fetch_industry_snapshot` | Tonghuashun web dataset; local Node/AKShare JS machinery is a client mechanism, not a separate provider | Existing module may need runtime JS assets and any applicable site access; entitlement/terms not verified | THS industry classification; unit `亿元`; snapshot response has no verified market `as_of` and is explicitly `snapshot_unverified` | On demand; cache snapshot is opt-in and stale-labeled | Local wrapper labels classification, unit, null `as_of`; module distinguishes fresh request from explicitly allowed stale cache | Industry table; retrieval time is not market time. **THS via Tushare**, if later used, is still THS-origin and not independent. |
| Market quote APIs in V2 | Tencent quote handlers (`server/sources/tencent.cjs`); Eastmoney stock-flow handlers (`server/sources/eastmoney.cjs`) | Tencent and Eastmoney respectively | Existing read-only application paths; no live entitlement assertion | Tencent quote fields are supplier quote values; Eastmoney flow follows endpoint-specific supplier fields | Short-cache / on-demand handlers | Existing source and endpoint tests are part of V2 baseline; this audit does not invoke upstreams | API-level codes/request bounds apply; actual market-time precision depends on returned source metadata. |

## Candidate channels not qualified by this audit

Sina quote/flow channels and other possible quote, daily-bar, flow, breadth, limit-pool, filing, or news sources remain candidates unless a local implementation's identity/date/field/permission/coverage behavior has been tested. Existing Sina market/news modules elsewhere in V2 do not by themselves qualify them for this research dataset. Tushare, AKShare, and other SDK/client libraries are access mechanisms, not independent data providers. A new route or hostname does not create an independent origin when the underlying dataset is unchanged.

## Baseline test evidence

- V2 baseline before edits: `npm test` passed (10 Vitest files / 78 tests and 72 Node tests).
- Workspace Python baseline before edits: `python3 -m unittest discover -s tests -p 'test_stock_research_client.py' -v` passed (17 tests).
- No service was started, no deployment or external source probe was performed, and no credentials were read or recorded.

## Task 2 adapter probe log (2026-10-26, pre-open)

Single-channel adapter probes at approximately 07:53–07:54 Asia/Shanghai used symbol `sh600519`, with fixed `prices` or `flow` parts. No token, account identifier, configured gateway URL, or raw exception is recorded here. These are actual source responses, not synthetic fixtures. Existing services and published UI were unchanged.

| Channel | Upstream origin | Actual result | Time / coverage limits |
|---|---|---|---|
| tencent-qfq | Tencent | Initial parser returned 180 daily qfq bars; volume qualification withdrawn pending strengthened unit validation | Last date 2026-10-23, latest_close during pre-open; symbol syntax verified, instrument identity and volume-unit validation still require qualification |
| tushare-qfq | Undisclosed by configured transport | 180 daily+adj_factor qfq bars | Same last date; not independent confirmation merely because transport differs |
| tushare-dc | Eastmoney | 20 daily flow rows, close/turnover/bucket checks passed | Last date 2026-10-23; primary agent independently repeated the bounded read successfully |
| tushare-moneyflow | Undisclosed | 20 daily rows | Supplier active-order net is not Eastmoney main net or bucket buy/sell difference |
| tushare-ths | THS | 20 daily rows | Supplier net and signed net buckets; not relabeled gross buy/sell or Eastmoney main net |
| eastmoney-live | Eastmoney | SOURCE_UNAVAILABLE | Not qualified for timed live flow by this probe |

The DC independent check returned `status=ok`, `received=20`, `complete=true`, `stale=false`, `dataMode=latest_close`, `asOf=2026-10-23`. It verifies this sample and time only. Other boards, intraday behavior, actual downstream API budgets, and source admission remain later gates. No source is promoted to `live` from retrieval time. Offline tests use injected synthetic fixtures and are not production fallback data.

Official field references checked during implementation: [moneyflow](https://tushare.pro/document/2?doc_id=170), [moneyflow_ths](https://tushare.pro/document/2?doc_id=348), [moneyflow_dc](https://tushare.pro/document/2?doc_id=349). API availability and current entitlement are established only by the recorded bounded requests, not the documentation.

Quality review retrieved a historical unit failure from ROOT `docs/daily-reviews/2026-10-12-evening-news-targets.md`: 688808 Tencent daily raw volume and Tushare daily hands differed by 100× over five dates. This is historical anomaly evidence, not a current universal conversion rule. The new adapter must verify same-symbol/date units and fail closed if it cannot; the initial Tencent probe does not validate that strengthened path. Response streaming bounds and finite aggregation are also under repair before adapter quality admission.

At approximately 08:10 Asia/Shanghai, the primary agent reran the strengthened adapters. `tushare-dc` succeeded again with 20/20 rows through 2026-10-23, `latest_close`, non-stale. `tencent-qfq` returned `VOLUME_UNIT_UNVERIFIED` for sh600519 during daily-volume-validation and returned no price payload; the strengthened path is **not yet admitted** based on this sample. No value was silently relabeled or substituted. Offline final revisions passed 51 new adapter tests plus 17 legacy stock and 6 legacy transport tests, with independent spec/Python/security approvals. Live unit discrepancy diagnosis remains separate from those offline approvals.

### Display precision correction and successful recheck

One subsequent bounded diagnosis paired all 180 dates for sh600519: Tencent raw volume was integer-valued throughout; 177 Tushare daily hand counts had decimals. At the consistent 1× scale, every difference was between -0.49 and +0.49 hands. Examples: 2026-06-25 (48446 vs 48446.49), 2026-08-19 (37548 vs 37547.51), 2026-10-09 (35111 vs 35110.51). The earlier 1ppm rule rejected 159 valid displayed-rounded rows.

The v3 rule therefore uses a fixed absolute raw-unit tolerance: integer raw ±0.5 plus floating-point epsilon; fractional raw ±0.011. There is no expanding relative tolerance and no per-stock/board exception. All dates must still support one common 1× or 100× scale, with at least two positive paired sessions; missing, unknown, or mixed scale fails closed. Raw precision is retained after normalization, not replaced with a falsely exact supplier value.

The primary agent then repeated the actual strengthened CLI: `tencent-qfq` returned `ok`, 180/180 bars, `asOf=2026-10-23`, `latest_close`, method `tencent-qfq-volume-display-precision-verified-v3`; its validation attempt recorded `rawUnitsPerHand=1`, `verifiedPositiveSessions=180`. This supersedes the preceding failed sample for this symbol/path only, not other boards or intraday qualification. Offline regression increased to 53 tests, including 1×/100× 0.49-pass/0.51-fail boundaries; renewed spec review passed.

## Task 3 Node-to-Python integration probe

On 2026-10-26 before open, the primary agent invoked the new Node scheduler and bounded Python worker together in a separate process, with sh600519, fixed `flow` part and DC/THS registered candidates, `check=true`. Both attempts succeeded in 1382 ms total, each returning 20/20 rows through 2026-10-23 with `latest_close`. DC retained origin Eastmoney and method `eastmoney-dc-main-large-extra-v1`; THS retained origin THS and method `ths-supplier-net-not-main-v1`. These non-equivalent definitions were preserved separately, not averaged or labeled independent agreement. Actual-request health reported both successes and no cooldown. No API service was restarted and no UI was published. This probe verifies the new process/parser/scheduler path for this sample only.

## Task 4 HTTP integration probe

The primary agent started the new gateway on an ephemeral loopback port and closed it after the check. Existing 8876/8878/8879 services were not replaced. Actual GET `/v2/api/research?code=sh600519&part=prices` returned HTTP200/state ok, 180 bars and successful Tencent/Tushare attempts. `part=flow` returned HTTP200/state ok, three separate DC/THS/moneyflow series of 20 rows each. Both responses retained 2026-10-23 as source date and `latest_close`; verification was `not_comparable`, not fabricated independent agreement.

The subsequent health GET returned partial with five actually queried channels ok; the unaccepted direct Eastmoney live channel remained not_checked. Health did not launch another source check. Local full regression passed Node140, Site18 and bridge12. This does not constitute cloud/mobile publication, all-board coverage, instrument-identity qualification, or intraday-live qualification.

## Task 5 source admission — actual bounded probes, 2026-10-26

Probe period: approximately **08:59–09:07 Asia/Shanghai**, before 09:15. The actual clock was checked again at 09:09:56. All observations below came from actual read-only responses, not test fixtures. No 8876/8878/8879 process was restarted, no build/dist was produced, and no deployment, account action, registration, purchase, message or schedule was performed. An ephemeral-loopback HTTP server was closed after checking the new endpoints.

### Admission method and primary references

1. One bounded `stock_basic(exchange=...,list_status=L)` query per SSE/SZSE/BSE, with strict `validated_listing`/`listed_codes` validation, returned **2318 / 2906 / 353** active records. Samples were selected from those actual records; no Beijing symbol/listing was guessed.
2. Each sample first ran `/opt/homebrew/bin/python3 -B -m data_sources.stock_research_client CODE.EXCHANGE --timeout 18`, sequentially. The initial log inspected wrapper metadata instead of nested `data` metadata, so it was discarded as a time-mode summary; the sequential baseline was rerun with the correct nested fields. No raw errors/configuration were logged.
3. The fixed-channel Node Python worker then exercised prices, three separate flow definitions, context and events sequentially, at most 12 seconds per invocation, fixed module/argv, no shell, 2 MiB output cap and `-B`. Context with verified comparisons and the stricter event parser were subsequently rerun through that same worker for all five samples.
4. Context uses one exact `stock_basic(ts_code,list_status=L)` request, optional single-stock `index_member_all(ts_code,is_new=Y)`, verified `trade_cal`, and at most one exact dated row each from `daily`, `sw_daily`, `index_daily`. Every request is attempts=1, at most 3 seconds, at most 2,000,000 decoded bytes, within the same 11.5-second Python soft budget. Optional membership/comparison failure preserves verified identity with partial coverage; it cannot disable stock-basic permission. Current context is always partial because full-universe front-row evidence is absent.
5. Official CNINFO transport uses fixed HTTPS directory and query endpoints, `curl -q`, no redirects, no proxy inheritance, controlled status handling, 2,000,000 decoded-byte cap and the same total budget. One directory resolution plus one page of at most 20 filings is the entire production channel; there is no hidden pagination/retry. Returned `secCode` **and** `orgId` must match, PDF basename must match announcement ID, and published timestamps must fall within the explicit window. PDF URLs are navigation, not arbitrary fetch targets.

Official references checked in this turn: [single-stock SW membership](https://tushare.pro/document/2?doc_id=335), [SW daily](https://tushare.pro/document/2?doc_id=327), [index daily](https://tushare.pro/document/2?doc_id=95), [CNINFO official directory](https://www.cninfo.com.cn/new/data/szse_stock.json), [CNINFO official disclosure search](https://www.cninfo.com.cn/new/disclosure). Tushare docs describe interface permissions, not this account's entitlements; only the bounded actual responses establish the capabilities below. Context7 was unavailable; primary official documents were used directly.

### Legacy CLI baseline (nested component metadata)

| Component | Actual result | Time / count / limit |
|---|---|---|
| quote, all five | wrapper ok | `snapshot_unverified`; as_of null, stale null; one snapshot each. Not promoted to live. |
| prices | 180 / 180 / 180 / 121 / unavailable, in the sample order below | historical; last returned date 2026-10-23, stale field absent/null; Beijing old Tencent path unavailable. |
| fund_flow, all five | wrapper ok, one dated daily observation each | latest_close, 2026-10-23, stale=false; this does not establish intraday order flow. |
| industry, all five | wrapper ok, 90 rows each | snapshot_unverified, as_of null, source stale flag=false. Null market timestamp still forbids live/date-aligned comparison. No industry-flow ranking was manufactured. |

### Actual per-board qualification table

All successful price/flow rows below end **2026-10-23**, `latest_close`, non-stale during this pre-open probe. A partial response retains actual rows, not padded sessions.

| Board / verified sample | Active-master listing date | Tencent / Tushare qfq bars | DC / active-order moneyflow / THS rows | Context | CNINFO 30-day result |
|---|---|---|---|---|---|
| 沪主板 `sh600519` 贵州茅台 | 2001-08-27 | 180 / 180, complete | 20 / 20 / 20, complete | stock, SW `801120.SI` 食品饮料, effective 20010731; same-day comparison verified | complete query, 0 returned; only “verified empty in window”, not a rumour judgment |
| 深主板 `sz000001` 平安银行 | 1991-04-03 | 180 / 180, complete | 20 / 20 / 20, complete | stock, SW `801780.SI` 银行, effective 19910403; same-day comparison verified | 5 / 5, complete |
| 创业板 `sz300150` 世纪瑞尔 | 2010-12-22 | 180 / 180, complete | 20 / 20 / 20, complete | stock, SW `801750.SI` 计算机, effective 20101213; same-day comparison verified | 4 / 4, complete |
| 科创板 `sh688808` 联讯仪器 | 2026-04-24 | 121 / 121, partial vs requested 180 | 20 / 20 / 20, complete | stock, SW `801890.SI` 机械设备, effective 20260403; same-day comparison verified | 20 / reported 39, explicitly partial/truncated |
| 北交所 `bj920964` 润农节水 | 2020-07-27 | Tencent INVALID_SCHEMA / Tushare 180 complete | 20 / 20 / THS EMPTY_DATA | stock, SW `801010.SI` 农林牧渔, effective 20200727; same-day comparison verified | unsupported channel scope; BSE official search navigation only |

688808 has a shorter post-listing history; **121 is not evidence that 59 already-listed sessions were lost**, and it is not filled to a fictitious 180. Tencent's per-response same-code/date volume validation passed on all four usable SH/SZ samples under the existing v3 uniform-scale/display-precision rule; no stock/board-specific conversion was added. Beijing Tencent failure and THS empty data remain explicit gaps, not zeros. These five samples establish tested capabilities only, not universal future symbol coverage or intraday service quality. Direct Eastmoney live remains `accepted=false`; Sina/CLS and other candidates were not newly admitted.

Each SW membership response had `is_new=Y` and an empty original `out_date`. Raw `in_date/out_date/is_new` are preserved as membership evidence; `membershipAsOf` is the provider's inclusion date, never retrieval time. Some provider membership dates predate equity listing dates; those original observations are retained, not rewritten as listing dates. Actual benchmark master `index_basic(ts_code=399300.SZ,market=SZSE)` returned **399300.SZ / 沪深300**. It is a comparison benchmark, not the stock's listing-board index or an all-A breadth statistic.

| Sample | Exact comparisonDate | Stock daily % | SW industry daily % | 沪深300 daily % |
|---|---|---:|---:|---:|
| sh600519 | 2026-10-23 | 1.2522 | 1.72 | 1.7103 |
| sz000001 | 2026-10-23 | -0.8850 | -1.30 | 1.7103 |
| sz300150 | 2026-10-23 | 1.4252 | 4.67 | 1.7103 |
| sh688808 | 2026-10-23 | 3.2348 | 3.54 | 1.7103 |
| bj920964 | 2026-10-23 | 1.3575 | -0.03 | 1.7103 |

Each date above was checked in **each returned source row** against the verified last completed exchange session; the requested date was not copied into an absent timestamp. Values remain percentages, not CNY or compounded returns. No return comparison establishes leadership: `frontRowEvidence=[]` and `FRONT_ROW_UNVERIFIED` remain. No SW membership/return was merged with THS/Eastmoney industry definitions.

### Real official-event evidence and bounds

The fixed window in these probes was **2026-09-26 through 2026-10-26**, `lookbackDays=30`, pageSize=20. Actual nonempty evidence includes 平安银行 **关联交易公告**, ID **1225620612**, official source publishedAt **2026-10-24T00:00:00+08:00**, exact issuer association checked. Its [official PDF](https://static.cninfo.com.cn/finalpage/2026-10-24/1225620612.PDF) returned direct HTTP 200 and application/pdf on a bounded HEAD check. `eventAt` remains null: the document's business event date was not inferred from publication time.

This is credential-free issuer disclosure coverage, not paid news, policy coverage, rumour validation or trading intent inference. Empty complete official queries mean only no records returned within that window. A failed request returns unavailable/data=null plus clearly labeled official search **navigation outside data**, never “no announcements”. More than 20 reported filings yields partial even if all first-page records validate. BSE was not guessed into CNINFO's SH/SZ directory scope. Known unsupported BJ and wrong-exchange/non-admitted stock-scope requests return before scheduler admission, with no source attempt or CNINFO failure/cooldown increment; three BJ requests cannot disable SH/SZ filings.

### Temporary HTTP and health evidence

Actual ephemeral HTTP checks returned:

- sz000001 context: HTTP200/partial, stock identity plus exact 2026-10-23 comparisons and named CSI300 benchmark; 1.351 seconds. Legacy stock-boards fallback failed, explicitly `LEGACY_CONTEXT_UNAVAILABLE`, while verified SW context survived.
- sz000001 events: HTTP200/partial at ResearchResult layer, five actual filings, underlying official coverage complete; 0.746 seconds. Reference/event provenance keeps null asOf, unverified mode and no invented market timestamp.
- bj920964 events: initially an actual adapter error was observed; the final pre-admission scope guard now returns HTTP503/data=null, reason UNSUPPORTED_MARKET, attempts=[], fixed BSE official search navigation, without executing the source. Offline regression verifies unchanged CNINFO health after three BJ requests.
- Health is passive, showing only actual scheduler attempts (context partial and CNINFO actual successful/error results in the pre-guard probe), not synthetic green health. The temporary server reported closed. No production process was touched.

Context and event HTTP deadlines include scheduler queue time, worker lifetime and optional legacy work under one 12-second handle deadline. The scheduler owns internal source deadlines; genuine user cancellation is a separate consumer signal. Legacy work derives its abort signal from the original deadline's remaining time, begins only after the Python scheduler permit is released, uses the existing shared global/provider limiter, and makes at most two fixed-route transport calls (individual cap 3 seconds). Existing stock-boards exposes a name but no board ID; board-stocks rows are undated. Names are not joined across taxonomies, synthetic IDs/membership dates are not constructed, and undated rows cannot become front-row evidence.

### Contract handoff for Tasks 6–9

Public query allowlists are unchanged: `/api/research?code=(sh|sz|bj)NNNNNN&part=prices|flow|context|events`. No URL/module/provider/api_name/date override parameter was added. `/api/research-market?days=3` remains CAPABILITY_NOT_READY.

`ContextPayload` is:

```text
securityKind: stock|index|fund|unknown (this stock-master channel emits only stock|unknown)
industry: {code,name,provider:'Tushare/SW'|'Eastmoney',membershipAsOf:ISO-date|null}|null
stockReturnPct,industryReturnPct,indexReturnPct: number|null
comparisonDate: ISO-date|null
frontRowEvidence: string[] (currently always [])
identity: {code,tsCode,name,exchange,market,listDate,listStatus:'L',provider:'Tushare'}|null
coverageReasons: fixed-code[]
membershipEvidence?: {inDate: original YYYYMMDD,outDate: original YYYYMMDD|''|null,isNew:'Y'}
comparisonEvidence?: {frequency:'daily',tradeDate,stockCode,industryCode,
  indexCode:'399300.SZ',indexName:'沪深300',stockProvider:'Tushare',
  industryProvider:'Tushare/SW',indexProvider:'Tushare'}
```

All three comparative values are null unless their source identities, exact returned dates and membership interval align. `comparisonEvidence` is absent in that case. Coverage reasons include INDUSTRY_BOARD_ID_UNAVAILABLE, COMPARISON_DATES_UNVERIFIED, INSTRUMENT_TYPE_UNVERIFIED, MEMBERSHIP_UNAVAILABLE/RESTRICTED, COMPARISON_UNAVAILABLE/RESTRICTED, FRONT_ROW_UNVERIFIED and legacy-specific fixed gaps. No master row means unknown, never index/fund by exclusion.

`EventsPayload` is `{items,searchLinks,coverage,sourceStatus}`. `EventItem` has `{id,code,title,publisher,publishedAt,eventAt,url,kind,verifiedIssuer}`; the wider UI contract permits nullable code/time and filing|policy|news, but this admitted channel emits only exact-issuer canonical SH/SZ code, publisher CNINFO, kind filing, verifiedIssuer true and eventAt null. `publishedAt` retains original source epoch-to-Shanghai conversion. `coverage` is `{start,end,lookbackDays:30,reportedTotal,received,complete,truncated,pagesFetched:1}`. `sourceStatus` is complete|partial|verified_empty_window.

Unavailable official responses preserve the original ResearchResult envelope (`data:null`, `provenance:null`) and add **`navigation:{searchLinks,sourceStatus,lookbackDays:30}`**, where sourceStatus is source_unavailable|unsupported_market|instrument_unverified. Links are fixed server-owned HTTPS official entries and labeled “导航，非公告记录”. Site reconstructs this projection only for a validated events503; it never forwards upstream navigation strings or URLs. Two new safe unavailable reasons are UNSUPPORTED_MARKET and INSTRUMENT_TYPE_UNVERIFIED. Channel allowlists remain part-specific: context only tushare-stock-basic; events only cninfo-filings.

New channel provenance extends the strict boundary with `frequency=reference|event`, `timestampPrecision=unknown`, `unit=none`, `adjustment=none`, `tradeDate=null`, `asOf=null`, original fetchedAt, dataMode=unverified, stale=true. This avoids promoting retrieval time into a source timestamp. Context complete remains false. Events complete is exactly the official page's checked coverage, not complete news or market coverage. Health exposes actual attempt status and explicitly scoped accepted flags; it makes no active probe.

### Offline verification, review and ROOT handoff

Synthetic fixtures are confined to tests, never used as production fallback. Red/green regressions exercised exact/wrong/empty stock master, wrong issuer and missing orgId, ID/PDF mismatch, truncated/empty official pages, controls/HTML, private/token/traversal/non-HTTPS URLs, redirects, duplicate documents, separate publication/event dates, wrong-part/identity envelopes, membership intervals, date-aligned comparison, permit release before legacy work, unsupported-scope health isolation and Site's fixed navigation projection. Independent read-only code review initially found missing-orgId acceptance and stripped Site fallback; both were fixed with regressions, and subsequent focused reviews approved with no actionable findings. Real-source results were recorded separately from that offline review.

Commands at the initial Task 5 freeze (absolute bundled Node runtime used; no build; later corrective gate below supersedes these counts/hashes):

```text
NODE --test server/*.test.cjs                                  => 148 passed
NODE node_modules/vitest/vitest.mjs run                        => 10 files / 78 passed
/opt/homebrew/bin/python3 -B -m unittest tests.test_cockpit_research_context_events tests.test_cockpit_research tests.test_stock_research_client tests.test_tushare_client
                                                              => 86 passed (10 new, 53 adapter, 17 stock, 6 transport)
NODE --test lib/cockpit-proxy.test.mjs                         => 21 passed (SITE)
NODE --test bridge/bridge.test.mjs bridge/key-stdin.test.mjs    => 14 passed (cloud bridge)
```

ROOT remains an unborn/untracked workspace and is **not staged or committed**. Task 5 owns only the following ROOT changes, to carry forward alongside the V2/Site commits:

| ROOT relative file | SHA-256 |
|---|---|
| data_sources/cockpit_research.py | 32881c644f9ec750dc11df049988729e690ddc49a51b3840d13ce93e94fb668c |
| data_sources/cockpit_research_context.py | fe8d3bc28571c49ad4630ceb00eede18436f73dec3588f93e4586db2ef61d3bd |
| data_sources/cockpit_research_events.py | 52e20e2e138eba7e194e09d2306f713dc3a5e5d75490ece12654c67ed8d952a1 |
| tests/test_cockpit_research_context_events.py | f8d21d384ff3f93b948c5e2fcc36344565ca04f81d5baddcde06ef0947771f74 |

**本轮优化：已实施** exact active-master admission, effective SW membership/date-aligned comparison, exact official issuer checks and unsupported-market circuit isolation. **仍待验证** front-row/full-membership ranking, intraday order flow, other symbols/service regimes and BSE official-event ingestion. This is data/process reliability evidence, not a claim of improved trading performance or a recommendation to trade.

### Task 5 corrective quality gate — deadline accounting and malformed envelopes

The parent's final gates found concrete implementation defects after the initial freeze: an outer internal timeout was incorrectly supplied as scheduler consumer cancellation, so deadline expiry became ABORTED (no failure/cooldown) and could discard an already successful primary result; coercive string tests could throw on malformed JSON types, escaping a Python-child close callback; public Python helper annotations were incomplete. Initial read-only review approval did not cover these defects and is not evidence they were absent.

Failing tests first reproduced all three findings. The correction is intentionally limited:

- Default research execution now passes **only genuine user cancellation** to scheduler subscriptions. A server-owned absolute deadline, created at `handle()` entry, may shorten but never extend scheduler's existing 12-second budget. No HTTP/query override was added, and deduplication/cache keys are unchanged. Internal attempt expiry is TIMEOUT, records failed attempts, and preserves earlier successful results as partial. Trusted handlers retain a total-budget signal; legacy work uses only the original handle deadline's remainder.
- Context/event string fields require actual strings before regex, slicing or comparison; arrays and `{toString:null}` are not coerced. `parseEnvelope` catches unexpected validator exceptions as INVALID_ENVELOPE. The child-close process boundary also catches validation exceptions, resolves once, and clears listeners/timers without exposing raw text.
- All nine public functions in ROOT context/events helpers now have accurate input/return annotations. These are annotation-only ROOT production changes; no source, request, numeric calculation, payload contract, qualification scope or permission policy was expanded.

New deterministic regressions cover three entry-point TIMEOUT failures opening CNINFO cooldown; successful Tencent price retention when Tushare check hangs; genuine cancellation excluded from failure counts; and one context request spending **3 seconds queued + 8 seconds in worker + 1 second in legacy = original 12 seconds**, with no nested Python permit. Malformed JSON field fixtures and a fake-child close throwing validator prove safe settlement. No network/source requalification, service restart, deployment, build/dist generation or account action was performed for this corrective patch.

Corrective verification (Node executable `/Users/local-user/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node`):

```text
NODE --test server/research-entry-deadline.test.cjs server/research-source-admission.test.cjs server/research-api.test.cjs server/research-worker.test.cjs server/research-scheduler.test.cjs server/research-shared-limiters.test.cjs
                                                              => 68 passed
NODE --test server/*.test.cjs                                  => 154 passed
NODE node_modules/vitest/vitest.mjs run                        => 10 files / 78 passed
/opt/homebrew/bin/python3 -B -m unittest tests.test_cockpit_research_context_events tests.test_cockpit_research tests.test_stock_research_client tests.test_tushare_client
                                                              => 87 passed (11 context/events + 53 adapter + 17 stock + 6 transport)
NODE --test lib/cockpit-proxy.test.mjs                         => 21 passed; SITE unchanged by this correction
```

The parent independently repeated Node154 / Python87 / Vitest78 / SITE21 + bridge14 successfully. Formal parent-managed spec/code/Python/security gates remain authoritative; this patch does not substitute self-review for those gates.

Current ROOT handoff hashes below **supersede** the initial-freeze hashes above. ROOT remains unstaged/uncommitted; only the two focused modules and their test changed in this correction. The main adapter is unchanged.

| ROOT relative file | Current SHA-256 |
|---|---|
| data_sources/cockpit_research.py | 32881c644f9ec750dc11df049988729e690ddc49a51b3840d13ce93e94fb668c |
| data_sources/cockpit_research_context.py | 2fa25d560f169338975c56e6267c1151dfa155d3f826d9fdc9ba64aa3fcb93b7 |
| data_sources/cockpit_research_events.py | b4330e3610934c27cddc1b6c496fa77f6d31a083d2c379776e6b39cdb4c91d07 |
| tests/test_cockpit_research_context_events.py | 03114a9d334abd4461c49178f2be9d5d0795c62f0f538a7f19e3cec39755924b |

**本轮优化：已实施并通过回归** separate internal deadlines from user cancellations, retain successful observations under check-source timeout, and fail closed on malformed envelope types. No improved trading-performance claim follows from these engineering corrections.
