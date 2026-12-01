import React, {useEffect, useMemo, useRef, useState} from 'react';
import {DataComponent, SectionHeader} from '../../data-app-public.jsx';
import {numberText} from './cockpit.mjs';
import {validateMarket, modeLabel, healthRows, quoteRows, timeText, expireMarket, evidenceRows} from './live-market.mjs';

export function LiveMarket() {
 const [data,setData]=useState(null);
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState(false);
 const [clock,setClock]=useState(Date.now());
 const request=useRef(null);
 async function refresh() {
  if(request.current) return;
  const controller=new AbortController();
  request.current=controller;
  const timeout=setTimeout(()=>controller.abort(),35000);
  setBusy(true);
  try {
   const response=await fetch('/api/cockpit/market',{cache:'no-store',signal:controller.signal});
   if(!response.ok) throw new Error('read_failed');
   const next=validateMarket(await response.json());
   if(request.current===controller) {setData(next);setClock(Date.now());setError(false);}
  } catch {if(request.current===controller) setError(true);}
  finally {clearTimeout(timeout);if(request.current===controller) {request.current=null;setBusy(false);}}
 }
 useEffect(()=>{refresh();return ()=>{const current=request.current;request.current=null;current?.abort();};},[]);
 useEffect(()=>{const timer=setInterval(()=>setClock(Date.now()),1000);return()=>clearInterval(timer);},[]);
 const age=clock-Date.parse(data?.checkedAt);
 const expired=!Number.isFinite(age)||age<0||age>30000;
 // Serialize the full universe only on batch/state changes, not every clock tick.
 const current=useMemo(()=>expireMarket(data,expired?Infinity:Date.parse(data?.checkedAt),error),[data,expired,error]);
 const quotes=useMemo(()=>quoteRows(current,error),[current,error]);
 const health=useMemo(()=>healthRows(current,error),[current,error]);
 const evidence=useMemo(()=>evidenceRows(current,error),[current,error]);
 const evidenceJson=useMemo(()=>JSON.stringify(current?{...current,clientDisconnected:error}:{status:'loading',readOnly:true},null,2),[current,error]);
 const indices=quotes.filter(r=>r.kind==='index'), stocks=quotes.filter(r=>r.kind==='stock');
 const component=id=>current?.components?.find(c=>c.id===id);
 const industry=component('industry')?.rows??[];
 const breadth=component('breadth');
 const breadthRow=breadth?.status!=='unavailable'?breadth?.rows?.[0]:null;
 const status=error?'客户端失联 · 保留值不可作当前行情':busy?'正在读取 · 旧值仅供对照':current?.clientExpired?'批次已超30秒 · 请手动刷新核验':data?.status==='ok'?'数据健康检查通过':data?'数据降级 · 请逐项核对':'等待首次读取';
 const priceTone=r=>r.dataMode==='cached_stale'?'':r.changePct>0?'kd-up':r.changePct<0?'kd-down':'';
 return <section className="kd-live">
  <div className="kd-statusbar"><div><span className="kd-badge">只读行情</span><strong>{status}</strong></div><button className="kd-button" disabled={busy} onClick={refresh}>{busy?'读取中…':'刷新行情与健康'}</button></div>
  <p className="kd-service-status" role="status">本批检查：{timeText(data?.checkedAt)} · 服务端响应：{timeText(data?.servedAt)} · {data?.cached?'服务端内存缓存':'独立数据源读取'}。30秒内复用缓存；无自动网络轮询；页面时效自动降级。</p>
  <p className="kd-warning">行情不覆盖历史研究，不重算旧计划的R值，不自动升级候选资格。源端时点 ≠ 抓取时间；公开行情不是交易所L2或逐笔订单流。</p>
  <SectionHeader id="kd-live-quotes-heading" title="独立行情截面"/>
  <DataComponent id="kd-live-indices" queryId="live_quotes" title="三大指数 · 各源时点独立" kind="custom" variant="card" sourceRows={indices} displayRows={indices} loading={busy} loadingError={error?'行情服务失联，显示数据不可作为当前行情。':undefined} onRetry={refresh}>
   <div className="kd-index-row" data-reviewed-rows>{indices.map(r=><div key={r.code}><span>{r.name}</span><strong>{numberText(r.price)}</strong><b className={priceTone(r)}>{r.changePct>0?'+':''}{numberText(r.changePct)}%</b><small>{modeLabel(r.dataMode)}</small><small>源端 {timeText(r.asOf)}</small><small>抓取 {timeText(r.fetchedAt)}</small></div>)}</div>
   {!indices.length&&<p className="kd-empty">指数未覆盖，不填零、不借历史值冒充。</p>}
  </DataComponent>
  <DataComponent id="kd-live-stocks" queryId="live_quotes" title="原观察对象 · 仅报价对照" kind="table" variant="card" sourceRows={stocks} displayRows={stocks} loading={busy}>
   <div className="kd-table-scroll"><table className="kd-table kd-live-quotes" data-reviewed-rows><thead><tr><th>对象</th><th>报价</th><th>涨跌幅</th><th>数据模式</th><th>源端时间</th><th>抓取时间</th></tr></thead><tbody>{stocks.map(r=><tr key={r.code}><td>{r.name}<small>{r.code}</small></td><td>{numberText(r.price)}</td><td className={priceTone(r)}>{r.changePct>0?'+':''}{numberText(r.changePct)}%</td><td>{modeLabel(r.dataMode)}</td><td>{timeText(r.asOf)}</td><td>{timeText(r.fetchedAt)}</td></tr>)}</tbody></table></div>
   {!stocks.length&&<p className="kd-empty">观察股报价未覆盖。</p>}
  </DataComponent>
  <DataComponent id="kd-live-breadth" queryId="live_breadth" title="全A宽度 · 名单与逐只时间核对" kind="custom" variant="card" sourceRows={breadth?[{...breadthRow,source:breadth.source,asOf:breadth.asOf,dataMode:breadth.dataMode,coverageJson:JSON.stringify(breadth.coverage),timeEvidenceJson:JSON.stringify(breadth.timeEvidence)}]:[]} displayRows={breadthRow?[breadthRow]:[]} loading={busy}>
   {breadthRow?<div data-reviewed-rows><div className="kd-breadth-counts">{[['上涨','up'],['下跌','down'],['平盘','flat'],['无成交','noTrade'],['缺失 / 时点不合格','missing']].map(([label,key])=><div key={key}><small>{label}</small><strong>{numberText(breadthRow[key],0)}</strong></div>)}</div>
    <p>核验覆盖 {numberText(breadth.coverage?.received,0)} / {numberText(breadth.coverage?.expected,0)} · {modeLabel(breadth.dataMode)}</p>
    <p className="kd-muted">{breadthRow.scope==='all_A_listed'?'沪深京上市A股名单；涨跌平 + 无成交 + 缺失 = 总数。':'降级：仅回退股票池，不代表完整全A。'} {breadth.note} 源时间范围：{timeText(breadth.timeEvidence?.min)} — {timeText(breadth.timeEvidence?.max)}。</p>
   </div>:<p className="kd-empty">宽度不可用，不能将缺失解释为零。</p>}
  </DataComponent>
  <SectionHeader id="kd-live-health-heading" title="数据健康 · 可用不等于实时"/>
  <DataComponent id="kd-live-health" queryId="live_health" title="独立来源检查" kind="table" variant="card" sourceRows={health} displayRows={health} loading={busy}>
   <div className="kd-table-scroll"><table className="kd-table kd-health" data-reviewed-rows><thead><tr><th>组件 / 来源</th><th>读取 / 时效</th><th>源端时点</th><th>检查 / 成功抓取</th><th>覆盖</th><th>精度证据 / 限制</th></tr></thead><tbody>{health.map(r=><tr key={r.id}><td><strong>{r.label}</strong><small>{r.source}</small></td><td><span className="kd-badge">{r.status}</span><small>{r.dataMode}</small></td><td>{timeText(r.asOf)}</td><td>检查 {timeText(r.checkedAt)}<small>成功 {timeText(r.fetchedAt)}</small></td><td>{numberText(r.received,0)} / {numberText(r.expected,0)}</td><td>{r.timeEvidenceText&&<strong>{r.timeEvidenceText}</strong>}<p>{r.note}</p><small>{(r.attempts??[]).map(a=>`${a.source}: ${a.status}`).join('；')}</small>{r.error&&<small>错误码：{r.error}</small>}</td></tr>)}</tbody></table></div>
   <p className="kd-muted">日频行业只有交易日期；专题池核验qdate并不证明实时成员或最终收盘。总数未知不填分母，故整体仍可能降级。L2、逐笔与净R未覆盖。</p>
  </DataComponent>
  <DataComponent id="kd-live-evidence" queryId="live_payload" title="本批原始证据 · 行业 / 宽度 / 专题池" kind="custom" variant="card" sourceRows={evidence} displayRows={evidence} loading={busy}>
   <p className="kd-muted">保留全部返回行与尝试记录，可用组件菜单查看/复制。下方不按未知时点数据生成当前主线排名。</p>
   <div data-reviewed-rows><p>行业返回 {numberText(industry.length||null,0)} 行；宽度：{breadth?.rows?.length?'已返回，见原始记录':'未覆盖'}。</p>
   <details><summary>展开本批只读 JSON</summary><pre className="kd-json">{evidenceJson}</pre></details></div>
  </DataComponent>
  <p className="kd-muted">整页静态/离线导出只包含历史快照和接口说明；当前动态批次请在“本批原始证据”组件复制。刷新不会写入磁盘行情缓存、计划或模拟盘。</p>
 </section>;
}
