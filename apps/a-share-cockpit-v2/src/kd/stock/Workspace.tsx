import { useEffect, useMemo, useRef } from "react";
import { detailRequests, displayNumber, formatTime, type Envelope, type Row } from "../model";
import { Percent, Source, Status, useRead } from "../shared";
import type { ContextPayload, EventsPayload, FlowPayload, MarketResearchPayload, PricesPayload, ResearchResult } from "./types";
import type { StockPanel } from "./location";
import { PricePanel, PriceSummary, type MinutePayload } from "./PricePanel";
import { priceMetrics } from "./chartgeometry";
import { FlowPanel, FlowSummary } from "./FlowPanel";
import { ProvenanceNote, ResultNote } from "./panelShared";
import { SourcePanel } from "./SourcePanel";
import { EventsPanel } from "./EventsPanel";
import { FinancePanel } from "./FinancePanel";
import { EmotionContent } from "./EmotionPanel";
import { evaluateStock } from "./evaluation";
import { EvidencePanel, EvidenceSummary } from "./EvidencePanel";
import { useResearch } from "./readResearch";
import { BuyAnalysisPanel } from "./BuyAnalysisPanel";
import "./workspace.css";
export interface WorkspaceProps { code: string; panel: StockPanel; context: ResearchResult<ContextPayload>; refresh: number; onPanel: (panel: StockPanel) => void; onClose: () => void; onRefresh?: () => void }
const tabs: { id: StockPanel; label: string }[] = [
  { id: "overview", label: "概览" }, { id: "price", label: "行情" }, { id: "flow", label: "资金" }, { id: "evidence", label: "评估" }, { id: "finance", label: "财务" },
];
function ContextSource({ context, prices, flow, events, retained }: { context: ResearchResult<ContextPayload>; prices?: ResearchResult<PricesPayload>; flow?: ResearchResult<FlowPayload>; events?: ResearchResult<EventsPayload>; retained: { prices: boolean; flow: boolean; events: boolean } }) {
  return <section className="kd-stock-card kd-stock-source">
    <h2>数据日期与完整性</h2>
    <p>身份核验不等于通过交易模型；行业归属和相对表现各有独立日期。</p>
    <SourcePanel label="身份与行业上下文" result={context} />
    {prices && <SourcePanel label="日线价格" result={prices} stale={retained.prices} />}
    {flow && <><SourcePanel label="资金数据" result={flow} stale={retained.flow} />{flow.data?.snapshotProvenance && <SourcePanel label="资金快照" result={flow} provenance={flow.data.snapshotProvenance} stale={retained.flow} />}{flow.data?.series.map((series, index) => <SourcePanel key={`${series.provenance.channel}-${series.methodologyVersion}`} label={`资金口径 ${index + 1}`} result={flow} provenance={series.provenance} stale={retained.flow} />)}</>}
    {events && <SourcePanel label="公司公告" result={events} stale={retained.events} />}
    <p>行业归属日期：{context.data?.industry?.membershipAsOf ?? "未核验"}</p>
    {!!context.data?.coverageReasons.length && <p className="kd-warning">行业或相对表现数据尚未完整，保留待验证。</p>}
    <p>前排资格待验证；身份核验不代表龙头地位。</p>
  </section>;
}
export function Workspace({ code, panel, context, refresh, onPanel, onClose, onRefresh }: WorkspaceProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const quote = useRead<Envelope<Record<string, Row>>>(detailRequests(code).quote, refresh);
  const needsPrices = panel === "overview" || panel === "price" || panel === "evidence", needsFlow = panel === "overview" || panel === "flow" || panel === "evidence";
  const prices = useResearch<PricesPayload>(needsPrices ? `/api/research?code=${encodeURIComponent(code)}&part=prices` : null, refresh);
  const flow = useResearch<FlowPayload>(needsFlow ? `/api/research?code=${encodeURIComponent(code)}&part=flow` : null, refresh);
  const events = useResearch<EventsPayload>(panel === "overview" || panel === "evidence" ? `/api/research?code=${encodeURIComponent(code)}&part=events` : null, refresh);
  const market = useResearch<MarketResearchPayload>(panel === "overview" || panel === "evidence" ? '/api/research-market?days=3' : null, refresh);
  const minute = useRead<Envelope<MinutePayload>>(panel === "price" ? detailRequests(code).minute : null, refresh);
  const metrics = useMemo(() => priceMetrics(prices.data), [prices.data]);
  const busy = quote.loading || prices.loading || flow.loading || minute.loading || events.loading || market.loading;
  const retained = { prices: prices.stale, flow: flow.stale, events: events.stale };
  const q = quote.data?.data[code];
  const evaluation = evaluateStock({code, prices:prices.data, flow:flow.data, context, events:events.data, market:market.data, quote:quote.data,
    retained:{...retained,market:market.stale,quote:quote.stale}});
  const data = context.data!;
  useEffect(() => { document.getElementById("kd-detail-title")?.focus(); }, [code]);
  useEffect(() => { if (scrollRef.current) scrollRef.current.scrollTop = 0; }, [code, panel]);
  return <div className="kd-stock-overlay">
    <section className="kd-stock-workspace" role="dialog" aria-modal="true" aria-labelledby="kd-detail-title">
      <header className="kd-stock-header">
        <div><p className="kd-eyebrow">KD / STOCK RESEARCH</p><h1 id="kd-detail-title" tabIndex={-1}>{data.identity?.name ?? code}<span>{code} · 只读研究</span></h1></div>
        <div className="kd-stock-actions"><button onClick={onRefresh} disabled={busy}>刷新研究数据</button><button onClick={onClose} aria-label="返回列表并保留筛选">← 返回列表</button></div>
      </header>
      <div className="kd-stock-tabs" role="tablist" aria-label="个股研究栏目">
        {tabs.map((tab, index) => <button key={tab.id} id={`stock-tab-${tab.id}`} role="tab" aria-selected={panel === tab.id} aria-controls="stock-panel" tabIndex={panel === tab.id ? 0 : -1}
          onClick={() => onPanel(tab.id)} onKeyDown={event => {
            const offset = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
            const next = event.key === "Home" ? tabs[0] : event.key === "End" ? tabs.at(-1) : offset ? tabs[(index + offset + tabs.length) % tabs.length] : undefined;
            if (next) { event.preventDefault(); onPanel(next.id); document.getElementById(`stock-tab-${next.id}`)?.focus(); }
          }}>{tab.label}</button>)}
      </div>
      <div className="kd-stock-scroll" ref={scrollRef}>
        <div className="kd-stock-grid">
          <main className="kd-stock-main" id="stock-panel" role="tabpanel" aria-labelledby={`stock-tab-${panel}`} tabIndex={0}>
            {panel === "overview" ? <>
              <section className="kd-stock-card">
                <p className="kd-eyebrow">VERIFIED IDENTITY / PARTIAL CONTEXT</p>
                <h2>已核验身份，研究结论待证据</h2>
                <Status {...quote} />
                <div className="kd-stock-quote"><strong>{displayNumber(q?.price)}</strong><Percent value={q?.pct} /><span>原始行情时间：{formatTime(q?.time)}</span></div>
                <p className="kd-muted">{quote.stale ? "上次快照，非本次确认。" : ""}行情时间未知时不宣称实时；缺失价格不补值。</p>
                <Source meta={quote.data?.meta} />
              </section>
              <section className="kd-stock-card"><h2>日线、均量与独立资金摘要</h2>
                <Status {...prices} />{prices.stale && <p className="kd-warning">上次日线快照，非本次确认。</p>}<ResultNote result={prices.data} />
                <PriceSummary result={prices.data} metrics={metrics} /><ProvenanceNote value={prices.data?.provenance} />
                <Status {...flow} />{flow.stale && <p className="kd-warning">上次资金快照，非本次确认。</p>}<ResultNote result={flow.data} /><FlowSummary result={flow.data} />
              </section>
              <section className="kd-stock-card">
                <h2>板块与同日相对表现</h2>
                <p>行业：{data.industry?.name ?? "待核验"} <span className="kd-muted">{data.industry?.code}</span></p>
                <p>比较日期：{data.comparisonDate ?? "未核验；不跨日拼接比较"}</p>
                <dl className="kd-stock-relative"><div><dt>个股日涨跌</dt><dd><Percent value={data.stockReturnPct} /></dd></div><div><dt>行业日涨跌</dt><dd><Percent value={data.industryReturnPct} /></dd></div><div><dt>沪深300 日涨跌</dt><dd><Percent value={data.indexReturnPct} /></dd></div></dl>
                <p className="kd-muted">日频同日比较不是盘中强弱或龙头排名；未核验前排资格。</p>
              </section>
              <EvidenceSummary evaluation={evaluation}/>
              <Status {...events} />{events.stale && <p className="kd-warning">上次公告快照，非本次确认。</p>}<EventsPanel code={code} result={events.data} compact />
              <Status {...market}/><EmotionContent result={market.data} stale={market.stale}/>
            </> : panel === "price" ? <><Status {...prices} />{prices.stale && <p className="kd-warning">上次日线快照，非本次确认。</p>}<PricePanel code={code} result={prices.data} metrics={metrics} minute={minute} /></> : panel === "flow" ? <><Status {...flow} />{flow.stale && <p className="kd-warning">上次资金快照，非本次确认。</p>}<FlowPanel result={flow.data} /></> : panel === "finance" ? <FinancePanel key={code} code={code} refresh={refresh} /> : <>
              <BuyAnalysisPanel key={code} code={code}/>
              <Status {...prices}/><Status {...flow}/><EvidencePanel evaluation={evaluation}/>
              <Status {...market}/><EmotionContent result={market.data} stale={market.stale}/>
              <Status {...events} />{events.stale && <p className="kd-warning">上次公告快照，非本次确认。</p>}<EventsPanel code={code} result={events.data} />
            </>}
            <div className="kd-stock-mobile-source"><ContextSource context={context} prices={prices.data} flow={flow.data} events={events.data} retained={retained} /></div>
          </main>
          <aside className="kd-stock-aside" aria-label="研究数据状态"><ContextSource context={context} prices={prices.data} flow={flow.data} events={events.data} retained={retained} /></aside>
        </div>
      </div>
    </section>
  </div>;
}
