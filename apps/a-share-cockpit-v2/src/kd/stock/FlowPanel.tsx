import { useState } from "react";
import { sumFlowWindow } from "./metrics";
import { ProvenanceNote, ResultNote } from "./panelShared";
import { finite, flowSeriesKey, flowText, number, orderedDates, scaleY, signed } from "./chartgeometry";
import type { FlowDay, FlowPayload, FlowSeries, Provenance, ResearchResult } from "./types";
import {flowField,flowDefinitionLabel,preferredFlowSeries} from '../flow-presentation';
import {verifiedCompleteFlowDates} from './metrics';

const fieldFor = flowField;
const fieldLabel = (field: "mainNetYuan" | "netYuan") => field === "mainNetYuan" ? "主力净额" : "分类净额（非主力净额）";
const percentage = (value: unknown) => finite(value) ? `${number(value)}%` : "未提供";
const activeBucketMethod = "tushare-active-l2-net-not-bucket-sum-v1";
const activeBucketDescription = "供应商主动买卖原生分桶合计；非全市场总额，不从净额反推";
const bucketNames: Record<string, string> = { lgNet: "大单净额", mdNet: "中单净额", smNet: "小单净额", buy_sm: "小单买入总额", sell_sm: "小单卖出总额", buy_md: "中单买入总额", sell_md: "中单卖出总额", buy_lg: "大单买入总额", sell_lg: "大单卖出总额", buy_elg: "超大单买入总额", sell_elg: "超大单卖出总额" };
function Gross({ row, methodology }: { row?: FlowDay; methodology?: string }) {
  return <p>{methodology === activeBucketMethod ? '分单买入合计' : '总流入'}{finite(row?.buyYuan) && row.buyYuan >= 0 ? ` ${number(row.buyYuan / 1e8)} 亿元` : "未提供"} · {methodology === activeBucketMethod ? '分单卖出合计' : '总流出'}{finite(row?.sellYuan) && row.sellYuan >= 0 ? ` ${number(row.sellYuan / 1e8)} 亿元` : "未提供"}（{methodology === activeBucketMethod ? activeBucketDescription : "仅供应商原生字段；不从净额反推"}）</p>;
}
function Snapshot({ row, provenance }: { row: FlowDay | null | undefined; provenance: Provenance | null | undefined }) {
  return <section className="kd-stock-card"><h2>盘中资金快照 · 独立口径</h2>{row ? <><p>{row.date} · 主力{flowText(row.mainNetYuan)} · 净占比 {percentage(row.mainNetPct)}</p><Gross row={row} /><ProvenanceNote value={provenance} /></> : <p className="kd-muted">盘中快照未提供；不当作零，不与多日资金拼接。</p>}</section>;
}
export function FlowSummary({ result }: { result?: ResearchResult<FlowPayload> }) {
  return <div className="kd-stock-flow-summary">{result?.data?.series.length ? result.data.series.map((series) => {
    const field = fieldFor(series), last = series.rows.at(-1);
    return <p key={flowSeriesKey(series)}>{flowDefinitionLabel(series)} · {last?.date ?? "日期未核验"} · {flowText(last?.[field])}{series.provenance.stale ? ' · 已过期' : ''}{!series.provenance.complete ? ' · 部分覆盖' : ''}</p>;
  }) : <p>多日资金未返回；不补零。</p>}<p className="kd-muted">不同定义独立列示；不平均、不合并、不据此判定冲突。</p></div>;
}
function FlowChart({ series, field }: { series: FlowSeries; field: "mainNetYuan" | "netYuan" }) {
  const rows = series.rows;
  const [point, setPoint] = useState<number | null>(null);
  if (!rows.length) return <p className="kd-empty">该口径多日记录未返回。</p>;
  const valid = orderedDates(rows) && series.provenance.frequency === "daily" && series.provenance.unit === "CNY";
  const values = rows.map(row => row[field]);
  const finiteValues = values.filter(finite);
  const scale = scaleY(Math.min(0, ...finiteValues), Math.max(0, ...finiteValues), 12, 176);
  const x = (i: number) => 8 + (i + .5) * 624 / rows.length;
  const selectedIndex = Math.min(point ?? rows.length - 1, rows.length - 1), last = rows[selectedIndex];
  const path = values.map((value, i) => {
    return finite(value) ? `${finite(values[i - 1]) ? "L" : "M"}${x(i)},${scale.y(value)}` : "";
  }).join(" ");
  return <>
    {!valid ? <p className="kd-warning">日期顺序 / 日频 CNY 口径未核验，资金图不可用。</p> : finiteValues.length ? <figure className="kd-stock-chart">
      <figcaption>{fieldLabel(field)} · 亿元 · 红正 / 绿负；缺口不连接</figcaption>
      <div className="kd-stock-chart-scale"><span>上沿 {signed(scale.high, 1e8)}</span><span>下沿 {signed(scale.low, 1e8)}</span></div>
      <svg viewBox="0 0 640 200" role="img" aria-label="有符号资金净额柱线图，零线为共同基准；精确值见选点及表格">
        <line data-zero-baseline="true" x1="0" x2="640" y1={scale.y(0)} y2={scale.y(0)} className="kd-chart-zero" />
        {values.map((value, i) => finite(value) ? <rect key={rows[i].date} data-flow-bar={rows[i].date} x={x(i) - Math.min(12, 200 / rows.length)} width={Math.min(24, 400 / rows.length)} y={Math.min(scale.y(0), scale.y(value))} height={Math.max(.8, Math.abs(scale.y(value) - scale.y(0)))} className={value > 0 ? "kd-chart-up" : value < 0 ? "kd-chart-down" : "kd-chart-neutral"} /> : null)}
        <path d={path} className="kd-chart-net" /><line x1={x(selectedIndex)} x2={x(selectedIndex)} y1="0" y2="200" className="kd-chart-selected" />
      </svg><div className="kd-stock-chart-scale"><span>{rows[0].date}</span><span>{rows.at(-1)!.date}</span></div>
    </figure> : <p className="kd-empty">净额未提供；无可用资金图，不补零。</p>}
    <label className="kd-stock-point">资金交易日选点（方向键 / Home / End）<input aria-label="资金交易日选点" type="range" min="0" max={rows.length - 1} value={selectedIndex} onChange={event => setPoint(Number(event.target.value))} /></label>
    <p aria-live="polite" className="kd-stock-selected">{last.date} · {fieldLabel(field)} · {flowText(last[field])}（{signed(last[field])} 元） · 主力净占比 {percentage(last.mainNetPct)}</p>
    {field === "netYuan" && <p className="kd-muted">分类净额为独立统计，不等于主力净额，也不等于总流入。</p>}
    <Gross row={last} methodology={series.methodologyVersion} />
    <details className="kd-stock-data"><summary>资金对应数据表 · {rows.length} 个交易日</summary><div className="kd-stock-table-scroll" tabIndex={0} aria-label="资金数据表，可横向滚动"><table><caption>独立口径净额 / {series.methodologyVersion === activeBucketMethod ? activeBucketDescription : "供应商原生总额"}（元）；主力占比（%）</caption><thead><tr>{["日期", `${fieldLabel(field)}（元）`, "主力净占比 %", "大单净额（元）", "超大单净额（元）", series.methodologyVersion === activeBucketMethod ? "分单买入合计（元）" : "总流入（元）", series.methodologyVersion === activeBucketMethod ? "分单卖出合计（元）" : "总流出（元）"].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead><tbody>{rows.map((row, i) => <tr key={`${row.date}-${i}`} aria-current={i === selectedIndex ? "true" : undefined}><th scope="row">{row.date}</th><td>{signed(row[field])}</td><td>{number(row.mainNetPct)}</td><td>{signed(row.largeNetYuan)}</td><td>{signed(row.extraLargeNetYuan)}</td><td>{finite(row.buyYuan) && row.buyYuan >= 0 ? number(row.buyYuan) : "未提供"}</td><td>{finite(row.sellYuan) && row.sellYuan >= 0 ? number(row.sellYuan) : "未提供"}</td></tr>)}</tbody></table></div></details>
    {!!last.supplierBucketsYuan && <details className="kd-stock-data"><summary>选中交易日分单统计</summary><p>{last.date}</p><dl className="kd-stock-buckets">{Object.entries(last.supplierBucketsYuan).map(([key, value]) => <div key={key}><dt>{bucketNames[key] ?? "其他分类"}</dt><dd>{key.endsWith("Net") ? signed(value, 1e8) : finite(value) && value >= 0 ? number(value / 1e8) : "未提供"} 亿元</dd></div>)}</dl><p className="kd-muted">净额保留正负方向，买入 / 卖出总额独立展示；分单差额不替代整项净额。</p></details>}
  </>;
}
export function FlowPanel({ result }: { result?: ResearchResult<FlowPayload> }) {
  const [selected, setSelected] = useState<string | null>(null);
  const series = result?.data?.series ?? [];
  const current = series.find(item => flowSeriesKey(item) === selected) ?? preferredFlowSeries(series);
  const field = current ? fieldFor(current) : "mainNetYuan";
  const latest=current?.rows.at(-1);
  const verified=current&&verifiedCompleteFlowDates(current)!==null;
  return <>
    <section className="kd-stock-card"><h2>收盘资金 · 独立口径</h2><ResultNote result={result} />
      <p className="kd-muted">主力净额、分类净额和主动买卖净额不是同一指标；不同定义不合并、不平均，方向不同不自动判为冲突。</p>
      {current ? <><label className="kd-stock-selector">计算口径<select value={flowSeriesKey(current)} onChange={event => setSelected(event.target.value)}>{series.map(item => <option key={flowSeriesKey(item)} value={flowSeriesKey(item)}>{flowDefinitionLabel(item)} · {item.rows.at(-1)?.date??'日期未核验'}{item.provenance.stale?' · 已过期':''}{!item.provenance.complete?' · 部分覆盖':''}</option>)}</select></label>
        <p className="kd-flow-date">{latest?.date??'日期未核验'} · {verified?'已核验交易日':'覆盖或日期待核验'}{current.provenance.stale===true?' · 已过期':current.provenance.stale===null?' · 时效待核验':''} · 非盘中资金</p>
        <div className="kd-flow-kpis">
          <div><span>最新{fieldLabel(field)}</span><strong className={finite(latest?.[field])?latest[field]!>0?'kd-up':latest[field]!<0?'kd-down':'':''}>{flowText(latest?.[field])}</strong></div>
          <div><span>主力净占比</span><strong>{percentage(latest?.mainNetPct)}</strong></div>
          <div><span>5 日净额合计：{total(current,5,field)}</span></div>
          <div><span>20 日净额合计：{total(current,20,field)}</span></div>
        </div>
        {field==='mainNetYuan'&&<div className="kd-flow-split"><p>大单净额 <b>{flowText(latest?.largeNetYuan)}</b></p><p>超大单净额 <b>{flowText(latest?.extraLargeNetYuan)}</b></p></div>}
        <details className="kd-stock-data"><summary>数据日期与覆盖</summary><ProvenanceNote value={current.provenance}/></details>
        <p className="kd-muted">合计要求同一口径、完整且已核验交易日覆盖；部分序列不拼日历、不补零。</p>
        <FlowChart key={flowSeriesKey(current)} series={current} field={field} />
      </> : <p className="kd-empty">多日资金未返回；当前无可用口径。</p>}
    </section><Snapshot row={result?.data?.snapshot} provenance={result?.data?.snapshotProvenance} /></>;
}
function total(series: FlowSeries, n: number, field: "mainNetYuan" | "netYuan") {
  const value = sumFlowWindow(series, n, { field });
  return value === null ? "不可用" : `${signed(value, 1e8)} 亿元`;
}
