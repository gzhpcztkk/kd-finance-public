import {useState} from 'react';
import {Box,Empty,Status,type Pick} from './shared';
import {formatTime,type Component,type Market} from './model';
import {poolLadder,closedLadder,searchLadderGroups} from './sector-ladder';
import {useResearch} from './stock/readResearch';
import type {MarketResearchPayload,ResearchResult} from './stock/types';

export function LadderContent({pool,session,result,stale=false,closeStale=false,onPick}:{pool?:Component;session?:string;result?:ResearchResult<MarketResearchPayload>;stale?:boolean;closeStale?:boolean;onPick:Pick}){
  const [view,setView]=useState<'pool'|'close'>('pool'),[date,setDate]=useState(''),[query,setQuery]=useState('');
  const close=closedLadder(result,date,closeStale),observation=poolLadder(pool,session,stale),v=view==='pool'?observation:close;
  const groups=searchLadderGroups(v.grouped,query);
  return <Box title="连板梯队" kicker={view==='pool'?'名单结构 · 非实时确认':'完成日 · 非 ST 口径'}>
    <div className="kd-toolbar">
      <button aria-pressed={view==='pool'} onClick={()=>setView('pool')}>当日观察</button>
      <button aria-pressed={view==='close'} onClick={()=>setView('close')}>收盘确认</button>
    </div>
    {view==='close'&&<label className="kd-search-label">收盘梯队日期<select aria-label="收盘梯队日期" value={close.date||''} onChange={e=>setDate(e.target.value)}>
      {!close.dates.length&&<option value="">日期待核验</option>}{close.dates.map(d=><option key={d} value={d}>{d}</option>)}
    </select></label>}
    {view==='close'&&<p className="kd-muted">历史名单仅含代码与连板高度，名称及历史行业分类未覆盖，不用当前分类回填。</p>}
    <p className="kd-muted">{view==='pool'?'名单日期':'收盘日期'}：{formatTime(v.date)}<br/>{view==='pool'?'整池更新时间未核验；封板时刻是个股事件时刻，不是池更新时间。名单与非 ST 收盘梯队口径不同，不直接作强弱比较。':'沪深京非 ST A 股 · 按实际涨停价格及完整收盘名单核验；不使用前五强势股篮子代替全梯队。'}</p>
    {!v.complete&&<p className="kd-warning">{view==='pool'?'名单日期、覆盖或连板字段未齐全，只保留已取得样本，不判断完整梯队结构。':'所选日完整收盘梯队尚未通过核验，不能用盘中名单补齐。'}</p>}
    {!!v.rows.length&&<>
      <div className="kd-ladder-stats"><span>样本 {v.rows.length} 只</span><span>{v.complete?'名单最高':'已知最高'} {v.max||'—'} 板</span><span>高度待核 {v.rows.filter(r=>r.height===null).length} 只</span></div>
      {v.complete&&<p>{v.holes.length?`名单中 ${v.holes.join('、')} 板层级为空，注意梯队断层。`:'名单内首板至最高板层级连续。'}这仅描述名单结构，不认证龙头、强化或退潮。</p>}
      {view==='pool'&&<p className="kd-muted">行业分布：{v.industries.slice(0,5).map(x=>`${x.name} ${x.count} 只`).join('；')||'待核验'}{v.unknownIndustry>0?`；行业缺失 ${v.unknownIndustry} 只`:''}。仅统计本池样本，不等同于行业整体强度。</p>}
      <input className="kd-ladder-search" aria-label="搜索梯队股票" placeholder="名称 / 代码 / 行业" value={query} onChange={e=>setQuery(e.target.value)}/>
      <div className="kd-ladder-groups">{groups.map(g=><details key={`${view}-${v.date}-${g.level}-${query.trim()}`} open={g.open}>
        <summary>{g.level===0?'高度待核':g.level===1?'首板':g.level===4?'4 板及以上':`${g.level} 板`} <b>{query.trim()?`${g.matched} / ${g.total}`:g.total}</b></summary>
        {g.rows.map(r=><button className="kd-row kd-click-row" key={r.code} onClick={()=>onPick(r.code,r.name)}>
          <span>{r.name}<small>{r.code}{r.industry?` · ${r.industry}`:''}</small>
            {view==='pool'&&<small>首封 {r.firstSeal||'待核'} · 最后封板 {r.lastSeal||'待核'}<br/>开板 {r.brokenCount??'待核'} 次</small>}</span>
          <span>{r.height===null?'待核':`${r.height} 板`}<small>研究 →</small></span>
        </button>)}
        {!g.rows.length&&<p className="kd-muted">{g.total?'没有匹配股票':'该样本层级无成员'}</p>}
      </details>)}</div>
    </>}
    {!v.rows.length&&<Empty message={v.complete?'已核验名单为空；不推断为市场平静。':'暂无可核验的完整梯队名单。'}/>}
    <p className="kd-muted">晋级率 / 断板率：暂不可用。连续日期名单之外，还需核对前日成员在次日的 ST、退市及交易资格；缺席不直接算断板。仅供研究，不构成交易许可。</p>
  </Box>;
}
export function LadderPanel({market,onPick,refresh=0,stale=false}:{market?:Market;onPick:Pick;refresh?:number;stale?:boolean}){
  const result=useResearch<MarketResearchPayload>('/api/research-market?days=3',refresh);
  return <><Status {...result}/><LadderContent pool={market?.components.find(c=>c.id==='limit_up')} session={market?.calendar?.session} result={result.data} stale={stale} closeStale={result.stale||result.loading} onPick={onPick}/></>;
}
