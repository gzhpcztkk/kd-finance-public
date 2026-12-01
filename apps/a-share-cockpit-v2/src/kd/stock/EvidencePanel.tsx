import type { Evidence, StockEvaluation } from './evaluation';

const labels:Record<string,string> = {
  close:'完成日收盘（元）',ma25:'MA25（元）',mav5:'MAV5（手）',mav60:'MAV60（手）',
  completedVolumeHands:'完成日柱 V（手）',prior5MeanHands:'事前5日均量 Vref（手）',volumeToPrevious5Mean:'完成日 V / Vref（倍，非盘中量比）',
  distanceMA25Pct:'收盘距 MA25（%）',drawdownHigh20Pct:'距20日高点回撤（%）',range20Pct:'20日高低区间幅度（%）',
  amountYuan:'日线成交额（元）',quoteAmountYuan:'行情成交额（元，已从万元换算）',turnoverPct:'实际换手（%）',
  relativeIndustryPct:'相对行业（百分点）',relativeIndexPct:'相对沪深300（百分点）',emotionCycle:'共享市场情绪',issuerRecordCount:'身份匹配公告条数（非催化结论）',
};
const statusLabels={passed:'通过',failed:'不通过',pending:'待验证'};
function evidenceLabel(e:Evidence) {
  if(e.displayLabel) return e.displayLabel;
  if(labels[e.id]) return labels[e.id];
  const flowIndex = /^flow(\d+):/.exec(e.id);
  if(flowIndex) return `资金口径 ${Number(flowIndex[1]) + 1} · ${e.id.endsWith(':latest')?'最近完成日':`${e.id.split(':').at(-1)}日累计`}（元；口径不合并）`;
  return e.id;
}
function readableReason(reason:string, evidence:Evidence[]) {
  return [...evidence].sort((a,b)=>b.id.length-a.id.length).reduce((text,e)=>text.split(e.id).join(evidenceLabel(e)),reason);
}
const value=(e:Evidence)=>typeof e.value==='number'?e.value.toLocaleString('zh-CN',{maximumFractionDigits:4}):e.value ?? '缺失，不补零';
export function EvidenceSummary({evaluation:r}:{evaluation:StockEvaluation}) {
  const failed=r.dimensions.filter(d=>d.verdict==='failed');
  return <section className="kd-stock-card kd-stock-evaluation-summary">
    <h2>研究结论与可验证变化</h2>
    <p>{failed.length?'存在明确否决证据':'交易条件尚未完整核验'} · 通过 {r.counts.passed} / 不通过 {r.counts.failed} / 待验证 {r.counts.pending}。</p>
    <p>已证实优势：{r.counts.passed?r.dimensions.filter(d=>d.verdict==='passed').map(d=>d.label).join('、'):'尚无复合维度完整通过；局部事实另列，不冒充交易资格。'}</p>
    {(failed.length>0||r.risks.length>0) && <ul className="kd-warning">{failed.map(d=><li key={d.id}>{d.label}：{readableReason(d.reason,d.evidence)}</li>)}{r.risks.map(text=><li key={text}>{text}</li>)}</ul>}
    <ul>{r.observations.length?r.observations.map(text=><li key={text}>{text}</li>):<li>价格、量能、资金与同日板块输入尚未返回；不能推定市场平静或结构成立。</li>}</ul>
    <p>观察触发：先固定入场模式，核验同周期结构 S / 第一有效供给 T，再取得确认后的可得价、当前承接与费用压力；条件补齐后重新评估，不是下单指令。</p>
    <p>否决条件：结构防守破坏、确认失效、实际供给下净 2R 不足或风险预算不合格；旧确认不可移植。</p>
  </section>;
}
export function EvidencePanel({evaluation:r}:{evaluation:StockEvaluation}) {
  return <>
    <EvidenceSummary evaluation={r}/>
    <section className="kd-stock-card kd-stock-evidence">
      <h2>18 维证据评估</h2>
      <div className="kd-stock-evidence-counts"><span>通过 {r.counts.passed}</span><span>不通过 {r.counts.failed}</span><span>待验证 {r.counts.pending}</span></div>
      <p>可用证据覆盖：{r.coverage.usable} / {r.coverage.total} 个去重事实字段。覆盖不是评分或胜率；完整事实不等于复合规则通过。</p>
      <p>模式：{r.mode}。首次突破 / N字二波 / B级修复分别确认，不叠加不适用条件。</p>
      {r.dimensions.map(d=><details key={d.id} data-dimension={d.id} className={`kd-stock-dimension kd-verdict-${d.verdict}`}>
        <summary><span>{String(d.id).padStart(2,'0')} · {d.label}</span><span>{statusLabels[d.verdict]}</span></summary>
        <p>{readableReason(d.reason,d.evidence)}</p>
        {d.evidence.length>0?<ul className="kd-stock-facts">{d.evidence.map((e,i)=><li key={`${e.id}-${i}`}><strong>{evidenceLabel(e)}：{value(e)}</strong><span>{e.usable?'事实可用，非整维通过':'仅展示 / 不计通过'} · {e.asOf ?? '时间未核验'}</span></li>)}</ul>:<p>本维输入尚未返回，不补默认数值。</p>}
        {d.missing.length>0 && <><h3>改变判定所需证据</h3><ul>{d.missing.map((text,i)=><li key={i}>{text}</li>)}</ul></>}
      </details>)}
    </section>
    <section className="kd-stock-card">
      <h2>结构止损与计划边界</h2>
      <p>{r.plan.executable?'研究计划结构与净 2R 门禁满足；仍不构成实际交易许可或成交证明。':'计划不可执行 / 证据待验证，不制造入场价区。'}</p>
      {r.plan.missing.length>0 && <ul>{r.plan.missing.map(gap=><li key={gap}>{gap}</li>)}</ul>}
      {r.plan.executable && r.plan.plan && <p>模式 {r.plan.plan.mode} · 信号周期 {r.plan.plan.signalCycle} / 持有周期 {r.plan.plan.holdingCycle} · E {r.plan.plan.entry} / I {r.plan.plan.microInvalidation} / S {r.plan.plan.stop} / T {r.plan.plan.target} · 成本压力净R {r.plan.netR?.toFixed(2)}；版本 {r.plan.plan.version}。</p>}
      <p>正常资金模式：333-small / 固定100股不作为准入限制。按信号质量、止损距离和组合风险核仓；T+1、费用 / 滑点和隔夜跳空另审，结构破坏不补仓。实际交易由 KD 决定。</p>
    </section>
  </>;
}
