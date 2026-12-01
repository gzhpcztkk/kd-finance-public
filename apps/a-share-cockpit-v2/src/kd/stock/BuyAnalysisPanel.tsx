import { useEffect, useRef, useState } from 'react';
import { BuyAnalysisRequest, buyDataLabels, type BuyAnalysis } from './buy-analysis';
import { modeLabel, statusLabel } from '../model';
import './buy-analysis.css';

export function BuyAnalysisResult({result}:{result:BuyAnalysis}) {
 const s=result.structure,r=result.report;
 const number=(value:number|null)=>value===null?'待补齐':value.toFixed(2);
 const money=(value:number|null)=>value===null?'覆盖不足':`${(value/10000).toFixed(2)} 万元`;
 const condition=result.status==='不符合'?'买入条件：不符合':result.status==='等待触发'?'买入条件：等待触发':'买入条件：待核验（数据不足）';
 const list=(items:string[])=>items.length?<ul>{items.map((text,i)=><li key={i}>{text}</li>)}</ul>:<p>暂无已核验记录，不代表通过。</p>;
 return <div className="kd-buy-result">
  <header><h3>{r.status}</h3><p>{result.code} · 核验时间 {result.evaluatedAt}</p><p>先看已有价格、量能与资金结论，再核买入条件。研究报告已生成不代表可以买入。</p></header>
  <div className="kd-buy-grid" aria-label="已取得数据的研究报告">
   <section><h4>价格与趋势</h4>{r.price?<><strong>{r.price.trend}</strong><p>{r.price.date} 完成日收盘 <b>{number(r.price.close)}</b></p><p>MA5 {number(r.price.ma5)} · MA25 {number(r.price.ma25)}</p><p>{r.price.summary}</p></>:<p>价格身份、完整性或完成日尚未核验，不能生成趋势结论。</p>}</section>
   <section><h4>量能变化</h4>{r.volume?<><strong>{r.volume.description}</strong><p>{r.volume.date} 成交量 {number(r.volume.currentHands)} 手；此前5日均量 {number(r.volume.previous5MeanHands)} 手。</p><p>完成日量能比 <b>{number(r.volume.ratio)} 倍</b>，不是盘中量比，也不单独证明资金承接。</p></>:<p>量能样本不足，不补零或推断放量。</p>}</section>
  </div>
  <section><h4>资金方向</h4>{r.flows.length?r.flows.map((flow,i)=><div className="kd-buy-flow" key={`${flow.methodology}:${i}`}><strong>{flow.label} · 口径 {i+1}</strong><p>{flow.date} 日频数据，非盘中净额。</p><dl><dt>该日净额</dt><dd>{money(flow.latest)}</dd><dt>近5个完整交易日累计</dt><dd>{money(flow.sum5)}</dd><dt>近20个完整交易日累计</dt><dd>{money(flow.sum20)}</dd></dl><p>{flow.summary}</p></div>):<p>本次资金数据尚不可用，价格和量能分析仍独立保留。</p>}{r.gaps.length>0&&list(r.gaps)}</section>
  <section className="kd-buy-condition"><h4>{condition}</h4><p>这是交易条件核验状态，不是整份报告的生成状态。缺盘口、买点或风险预算时，不能把上述事实升级为买入许可。</p></section>
  <section><h4>本次行情价</h4>{result.currentQuote?<><p>{result.currentQuote.price.toFixed(2)} · {modeLabel(result.currentQuote.mode)}</p><p>源端时刻：{result.currentQuote.asOf} · 行情日期：{result.currentQuote.date}</p><p>独立行情快照，不替换完成日结构参考价，也不代表当前可得成交价。</p></>:<p>本次行情不可用：价格、证券身份或源端时间尚未核验，不补值。</p>}</section>
  <div className="kd-buy-grid">
   <section><h4>价格条件参考</h4>{s?<><p>日线摆动结构参考，非已确认缠论买点。</p><dl>
    <dt>完成日参考价（{s.referenceDate}）</dt><dd>{s.reference.toFixed(2)}</dd>
    <dt>结构防守 S（{s.stopDate}）</dt><dd>{s.stop.toFixed(2)}</dd>
    <dt>第一日线供给 T（{s.targetDate}）</dt><dd>{s.target.toFixed(2)}</dd>
    <dt>{s.net?'成本压力后净2R观察上限':'毛2R观察上限（未计费用 / 滑点）'}</dt><dd>{s.cap>s.stop?s.cap.toFixed(2):'无有效区间'}</dd>
   </dl><p>{s.cap>s.stop?`仅数学观察区间：${s.stop.toFixed(2)} < E ≤ ${s.cap.toFixed(2)}；不是挂单区或买入价。`:'成本后无满足2R的观察区间。'}</p><p>价格进入区间仍须确认买点、承接、量价、板块与风险预算。不得提前抄底。</p></>:<p>结构证据不足，不提供入场区间或最高价格。</p>}</section>
   <section><h4>支持事实</h4>{list(result.reasons)}<h4>反证 / 不通过</h4>{list(result.counterevidence)}</section>
  </div>
  <section><h4>待验证 / 买入触发</h4><p>当前接口不提供同股版本化规则确认，不能将日线事实自动改为18维通过。</p>{list(result.missing)}</section>
  <section><h4>失效条件</h4><p>{result.invalidation}</p><p>未确认仅观察 / 模拟；结构破坏不补仓。实际仓位由KD结合本金、止损距离及组合风险决定。</p></section>
  <details><summary>数据时间与覆盖</summary><ul>{result.sources.map(source=><li key={source.part}>{buyDataLabels[source.part]??'研究数据'} · 数据日期 {source.asOf} · {modeLabel(source.mode)} · {statusLabel(source.state)}</li>)}</ul></details>
  <p className="kd-muted">本轮优化：保留18维硬门槛；将日线摆动观察与净2R执行确认分离。待验证：当前窗口订单流与风险预算；无绩效改善宣称。</p>
 </div>;
}
export function BuyAnalysisPanel({code}:{code:string}) {
 const runner=useRef(new BuyAnalysisRequest()),version=useRef(0);
 const [state,setState]=useState<{code:string;loading:boolean;result?:BuyAnalysis;error?:string}>({code,loading:false});
 useEffect(()=>{version.current++;return()=>{version.current++;runner.current.cancel();};},[code]);
 const current=state.code===code?state:undefined;
 async function analyze(){
  if(current?.loading)return;
  const requestVersion=version.current;
  setState({code,loading:true});
  try{const result=await runner.current.run(code);if(result&&requestVersion===version.current)setState({code,loading:false,result});}
  catch{if(requestVersion===version.current)setState({code,loading:false,error:'本次分析失败，未保留旧结论。请重试；不能据此执行。'});}
 }
 return <section className="kd-stock-card kd-buy-analysis" aria-label="买入条件分析">
  <h2>买入条件分析</h2><p>点击后重新读取价格、资金、上下文、公告、情绪与行情；不调用付费模型、不下单。</p>
  <button type="button" onClick={analyze} disabled={current?.loading} aria-busy={current?.loading??false}>{current?.loading?'正在核验买入条件…':'分析买入条件'}</button>
  <div aria-live="polite">{current?.loading&&<p role="status">正在刷新本次证据，旧结论已撤下。</p>}{current?.error&&<p role="alert">{current.error}</p>}</div>
  {current?.result&&<BuyAnalysisResult result={current.result}/>} 
 </section>;
}
