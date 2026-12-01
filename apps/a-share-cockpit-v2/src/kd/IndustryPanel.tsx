import {useState,useRef,useEffect} from 'react';
import {Box,Empty,Percent,Status,useRead,type Pick} from './shared';
import {displayNumber as num,formatTime,text,type Market} from './model';
import {sortIndustries,industryCode,industrySnapshotRows,validIndustryMembers,type IndustryMembers,type IndustrySort} from './sector-ladder';
import {filterIndustryDirection,industryFlowLabel,type FlowDirection} from './flow-presentation';
import {finite} from './stock/chartgeometry';

export function IndustryPanel({market,onPick=()=>{},refresh=0,stale=false,selectionRequest}:{market?:Market;onPick?:Pick;refresh?:number;stale?:boolean;selectionRequest?:{code:string;revision:number}}){
  const source=market?.components.find(c=>c.id==='industry');
  const [sort,setSort]=useState<IndustrySort>('net-desc'),[query,setQuery]=useState('');
  const [localSelection,setLocalSelection]=useState<{code:string|null;revision?:number}>({code:null});
  const selection=selectionRequest&&selectionRequest.revision!==localSelection.revision?selectionRequest.code:localSelection.code;
  const setSelection=(code:string|null)=>setLocalSelection({code,revision:selectionRequest?.revision});
  const [direction,setDirection]=useState<FlowDirection>('all');
  const sourceRows=industrySnapshotRows(source),detailRef=useRef<HTMLElement>(null);
  useEffect(()=>{if(selection&&window.matchMedia('(max-width:720px)').matches)detailRef.current?.scrollIntoView({block:'start',behavior:'smooth'});},[selection]);
  const rows=sortIndustries(filterIndustryDirection(sourceRows,direction),sort,query);
  const maximum=Math.max(0,...sourceRows.map(r=>finite(r.netYi)?Math.abs(r.netYi):0));
  const identity=(r:typeof sourceRows[number])=>typeof r.code==='string'?r.code:text(r.name);
  const matches=sourceRows.filter(r=>identity(r)===selection),selected=matches.length===1?matches[0]:undefined;
  const code=selected&&industryCode(selected.code)?selected.code:null;
  const members=useRead<IndustryMembers>(code?`/api/cockpit/industry-members?code=${encodeURIComponent(code)}`:null,refresh,true);
  const verified=!!code&&!members.stale&&!members.loading&&validIndustryMembers(members.data,code);
  return <Box title="板块资金流 · 行业" kicker="返回样本内排序 · 非全市场保证">
    <p className="kd-muted">资金日期：{formatTime(source?.asOf)} · {source?.dataMode==='historical_daily'||source?.dataMode==='daily_close'?'盘后日频，非今日盘中资金':'按返回快照展示，时效以日期核验为准'}<br/>返回 {sourceRows.length} 个行业；{source?.coverage?.complete?'覆盖已核验':'全行业覆盖未核验'}。缺失数值不补零。</p>
    {stale&&<p className="kd-warning">当前为上次快照或正在刷新，排序不代表数据已更新。</p>}
    <div className="kd-toolbar kd-sector-toolbar">
      <input aria-label="搜索资金流行业" placeholder="行业名称 / 代码" value={query} onChange={e=>setQuery(e.target.value)}/>
      <select aria-label="资金方向" value={direction} onChange={e=>setDirection(e.target.value as FlowDirection)}>
        <option value="all">全部方向</option><option value="inflow">仅净流入</option><option value="outflow">仅净流出</option>
      </select>
      <select aria-label="资金流排序" value={sort} onChange={e=>setSort(e.target.value as IndustrySort)}>
        <option value="net-desc">净流入优先 ↓</option><option value="net-asc">净流出优先 ↑</option>
        <option value="pct-desc">涨幅优先 ↓</option><option value="pct-asc">跌幅优先 ↑</option>
      </select>
    </div>
    <p className="kd-muted">显示 {rows.length} / {sourceRows.length} 个行业 · 点击一行查看详情与成分</p>
    <div className="kd-row kd-column-label"><span>行业 / 数据日期</span><span>涨跌幅 / 净额（亿元）</span></div>
    <div className="kd-scroll-list kd-sector-list" aria-label="资金流行业列表">
      {rows.map((r,i)=><button className="kd-row kd-click-row" key={`${identity(r)}-${i}`} aria-pressed={selection===identity(r)} onClick={()=>setSelection(identity(r))}>
        <span>{text(r.name)}<small>{formatTime(r.asOf??source?.asOf)}</small></span>
        <span><Percent value={r.changePct}/><b className={`kd-flow ${finite(r.netYi)?r.netYi>0?'kd-up':r.netYi<0?'kd-down':'':''}`}>{industryFlowLabel(r.netYi)}</b>
          {finite(r.netYi)&&maximum>0&&<span className="kd-flow-track" aria-hidden="true"><i className={r.netYi<0?'kd-flow-negative':'kd-flow-positive'} style={{width:`${Math.abs(r.netYi)/maximum*100}%`}}/></span>}
        </span>
      </button>)}
    </div>
    {!rows.length&&<Empty message={sourceRows.length?'没有匹配行业，请调整搜索或资金方向。':'行业资金数据未返回，无法生成排名。'}/>}
    {selected&&<section ref={detailRef} className="kd-sector-detail" aria-label="所选行业详情" aria-live="polite">
      <div className="kd-row"><h3>{text(selected.name)} · 成分研究</h3><button onClick={()=>setSelection(null)} aria-label="关闭行业详情">关闭</button></div>
      <p>{industryFlowLabel(selected.netYi)}{finite(selected.netYi)?' 亿元':''} · 涨跌幅 {num(selected.changePct)}%<br/>资金日期：{formatTime(selected.asOf??source?.asOf)}</p>
      <p className="kd-muted">成分按相同行业代码查询当前名单，不代表资金日期的历史成员；不与其他分类体系按同名拼接。</p>
      <Status {...members}/>
      {!code?<Empty message="该行缺少可核验行业代码，不能查询成分。"/>:!members.loading&&!verified?<Empty message="成分名单未通过核验或暂未取得；行业资金详情仍可查看。"/>:null}
      {verified&&<><p className="kd-muted">当前名单 {members.data!.rows.length} 只 · 名单读取：{formatTime(members.data!.fetchedAt)}（非行情时间）</p>
        <div className="kd-scroll-list kd-sector-list">{members.data!.rows.map(r=><button className="kd-row kd-click-row" key={r.code} onClick={()=>onPick(r.code,r.name)}><span>{r.name}<small>{r.code}</small></span><span>研究 →</span></button>)}</div>
        {!members.data!.rows.length&&<Empty message="返回名单为空，不据此推断行业没有股票。"/>}</>}
    </section>}
  </Box>;
}
