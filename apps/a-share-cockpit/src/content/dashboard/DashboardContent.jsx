import React, {useState} from 'react';
import {DataComponent, Dialog, EvidenceChart, SectionHeader, SortableItem, SortableRegion, useDataApp, useDashboardTabs} from '../../data-app-public.jsx';
import {filterCandidates, grossR, numberText, ratio, poolFailureRatio} from './cockpit.mjs';
import './cockpit.css';
import {LiveMarket} from './LiveMarket.jsx';

const tabs = [{id:'live', label:'行情与健康'}, {id:'market', label:'历史市场与候选'}, {id:'ledger', label:'计划与失效'}, {id:'health', label:'历史数据覆盖'}];
const signed = n => Number.isFinite(n) ? `${n > 0 ? '+' : ''}${numberText(n)}%` : '未覆盖';
const tone = n => !Number.isFinite(n) || n === 0 ? '' : n > 0 ? 'kd-up' : 'kd-down';
const pct = value => value === null ? '未覆盖' : `${numberText(value*100,1)}%`;
const sectorSpec = {type:'horizontalBar', x:'name', y:'涨跌幅(%)', startAtZero:true, colorBySign:false, colors:{'白酒':'light-dark(#b52b39,#f07580)','保险':'light-dark(#b52b39,#f07580)','工程机械':'light-dark(#b52b39,#f07580)','自动化':'light-dark(#b52b39,#f07580)','软件':'light-dark(#b52b39,#f07580)','半导体':'light-dark(#087862,#58c5a7)','元件':'light-dark(#087862,#58c5a7)'}, showLegend:false, showXAxisLabel:false, showYAxisLabel:false, valueDecimals:2};

function Evidence({stock, onClose}) {
  return <Dialog open={Boolean(stock)} onClose={onClose} title={stock ? `${stock.name} · 研究证据` : '研究证据'} expanded className="kd-evidence">
    {stock && <DataComponent id={`evidence-${stock.code.replace('.','-')}`} queryId="candidates" title={stock.version} kind="custom" sourceRows={[stock]} displayRows={[stock]}>
      <div data-reviewed-rows>
        <p className="kd-warning">历史观察版 · 未触发 · 非买单 · 不延续执行</p>
        <p className="kd-muted">参考报价抓取：{stock.quoteFetchedAt}；报价源端时间未知。5分钟信号 / 1–3交易日研究周期。</p>
        <div className="kd-levels">{[['E 重新研究区',`${numberText(stock.zoneLow)}–${numberText(stock.zoneHigh)}`],['I 微观失效',numberText(stock.invalidation)],['S 隔夜结构',numberText(stock.stop)],['T 当时首供给',numberText(stock.target)]].map(([k,v])=><div key={k}><small>{k}</small><strong>{v}</strong></div>)}</div>
        <p>参考毛R <strong>{numberText(grossR(stock))}</strong>；净R <strong>{numberText(stock.netR)}</strong>；完整评分 <strong>{numberText(stock.score)}</strong>。</p>
        <p className="kd-muted">毛R = (T − 参考价) / (参考价 − S)，未计成本与滑点。回区后须重核首供给，不把I当S凑2R。</p>
        <dl className="kd-evidence-list"><dt>有证据维度</dt><dd>{stock.passed}</dd><dt>待验证维度</dt><dd>{stock.pending}</dd><dt>未通过 / 反证</dt><dd>{stock.failed}</dd><dt>催化记录</dt><dd>{stock.catalyst}</dd><dt>反向证据</dt><dd>{stock.counter}</dd><dt>升级条件</dt><dd>{stock.trigger}</dd><dt>否决条件</dt><dd>{stock.reject}</dd></dl>
        <p className="kd-warning">T+1下结构止损不是保证成交价；正常资本模式，不套333-small。本版不计算仓位、不产生订单。</p>
      </div>
    </DataComponent>}
  </Dialog>;
}

export function DashboardContent() {
  const {snapshot, queries} = useDataApp();
  const {activeTabId} = useDashboardTabs(tabs);
  const [sector, setSector] = useState('all');
  const [search, setSearch] = useState('');
  const [selected, setSelected] = useState(null);
  const [reloadStatus, setReloadStatus] = useState('');
  const [checking, setChecking] = useState(false);
  const rows = id => queries[id]?.rows ?? [];
  const candidates = filterCandidates(rows('candidates'), sector, 'all', search);
  const sectors = rows('sectors');
  const breadth = rows('breadth')[0];
  const pools = rows('pools')[0];
  const tab = activeTabId || 'market';
  const pickSector = name => {setSector(name); setSearch('');};
  async function checkSnapshot() {
    setChecking(true); setReloadStatus('正在核对只读快照…');
    try {
      const response = await fetch('/api/cockpit/snapshot', {cache:'no-store', signal:AbortSignal.timeout(5000)});
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const next = await response.json();
      if (next.id !== snapshot.id || JSON.stringify(next.queries) !== JSON.stringify(snapshot.queries)) setReloadStatus('服务端快照已变化；请保存界面编辑后重新加载页面。本页仍显示原历史版本。');
      else setReloadStatus('快照一致；未请求实时行情，未改计划或模拟盘。');
    } catch {setReloadStatus('快照服务不可用；保留当前历史版本，不能确认服务端状态。');}
    finally {setChecking(false);}
  }
  return <article className="kd-cockpit">
    {tab === 'live' ? <LiveMarket/> : <><div className="kd-statusbar"><div><span className="kd-badge">历史 · 非实时</span><strong>2026年10月23日 · 13:32研究版</strong><span className="kd-muted">Asia/Shanghai · 只读验收</span></div><button className="kd-button" disabled={checking} onClick={checkSnapshot}>{checking ? '核对中…' : '核对只读快照'}</button></div>
    <p role="status" className="kd-service-status">{reloadStatus || '页面生成时间不等于市场时间；下方保留各源独立时点。'}</p></>}
    {tab === 'market' && <>
      <SectionHeader id="market-environment-title" title="市场环境"/>
      <SortableRegion id="kd-market-overview" variant="freeform" authoredRevision={1} className="kd-market-grid">
        <SortableItem id="kd-indices" label="指数截面" kind="custom" className="kd-indices-item"><DataComponent id="kd-indices" queryId="indices" title="指数截面 · 13:28" kind="custom" variant="card" sourceRows={rows('indices')} displayRows={rows('indices')}>
          <div className="kd-index-row" data-reviewed-rows>{rows('indices').map(r=><div key={r.name}><span>{r.name}</span><strong>{numberText(r.close)}</strong><b className={tone(r.changePct)}>{signed(r.changePct)}</b><small>前收 {numberText(r.previous)}</small></div>)}</div>{!rows('indices').length && <p className="kd-empty">指数数据未覆盖，不能判断市场方向。</p>}<p className="kd-muted">报告判断：急跌后修复，未认证趋势反转；不是本轮市场判断。</p>
        </DataComponent></SortableItem>
        <SortableItem id="kd-breadth" label="竞价宽度" kind="custom"><DataComponent id="kd-breadth" queryId="breadth" title="竞价宽度 · 非盘中" kind="custom" variant="card" sourceRows={rows('breadth')} displayRows={rows('breadth')}>
          {breadth ? <div data-reviewed-rows><strong className="kd-large">{pct(ratio(breadth.up,breadth.total))}<small>上涨</small></strong><p><span className="kd-up">↑ {numberText(breadth.up,0)}</span> / <span className="kd-down">↓ {numberText(breadth.down,0)}</span> / 平 {numberText(breadth.flat,0)}</p><p className="kd-muted">可交易池 {numberText(breadth.total,0)} 只；不能代表13:28宽度。</p></div> : <p>竞价宽度未覆盖</p>}
        </DataComponent></SortableItem>
        <SortableItem id="kd-pools" label="专题涨跌停" kind="custom"><DataComponent id="kd-pools" queryId="pools" title="专题涨跌停 · 13:28–29" kind="custom" variant="card" sourceRows={rows('pools')} displayRows={rows('pools')}>
          {pools ? <div data-reviewed-rows><div className="kd-pool-values"><span><b className="kd-up">{numberText(pools.up,0)}</b>涨停</span><span><b className="kd-down">{numberText(pools.down,0)}</b>跌停</span><span><b>{numberText(pools.broken,0)}</b>炸板</span></div><p className="kd-muted">东财专题替代，非交易所官方全量。专题炸板比 {pct(poolFailureRatio(pools))}。</p></div> : <p>专题池未覆盖</p>}
        </DataComponent></SortableItem>
      </SortableRegion>
      <SectionHeader id="sector-research-title" title="行业线索 → 重点候选"/>
      <div className="kd-research-grid">
        <EvidenceChart id="kd-sector-prices" queryId="sectors" title="行业涨跌幅 · 7项研究摘录" variant="card" spec={sectorSpec} rows={sectors.map(r=>({...r,'涨跌幅(%)':r.changePct}))} sourceRows={sectors} height={260} chartOptions={{getMarkActions:({row})=>[{label:`筛选${row.name}候选`,onSelect:()=>pickSector(row.name)}]}}>
          {!sectors.length && <p className="kd-empty">行业行情未覆盖，不能生成主线排名。</p>}<div className="kd-sector-picks" aria-label="按行业筛选候选">{sectors.map(s=><button key={s.name} className="kd-chip" aria-pressed={sector===s.name} onClick={()=>pickSector(s.name)}>{s.name}</button>)}</div><p className="kd-muted">源端时点未知；不是完整排名、龙头认证或交易信号。</p>
        </EvidenceChart>
        <DataComponent id="kd-sector-flows" queryId="sectors" title="行业分类净额 · 亿元" kind="table" variant="card" sourceRows={sectors} displayRows={sectors}>
          {!sectors.length && <p className="kd-empty">行业分类资金未覆盖，不能推断净流入或净流出。</p>}
          <div className="kd-table-scroll"><table className="kd-table" data-reviewed-rows><thead><tr><th>行业</th><th>涨跌幅</th><th>分类净额</th></tr></thead><tbody>{sectors.map(s=><tr key={s.name}><td><button className="kd-link" onClick={()=>pickSector(s.name)}>{s.name}</button></td><td className={tone(s.changePct)}>{signed(s.changePct)}</td><td className={tone(s.netYi)}>{s.netYi>0?'+':''}{numberText(s.netYi)}</td></tr>)}</tbody></table></div><p className="kd-muted">半导体：价格跌、分类净额正；净流入不能替代价格确认或L2。</p>
        </DataComponent>
      </div>
      <div className="kd-candidate-controls"><label>候选行业 <select aria-label="候选行业" value={sector} onChange={e=>setSector(e.target.value)}><option value="all">全部行业</option>{sectors.map(s=><option key={s.name}>{s.name}</option>)}</select></label><label>搜索 <input aria-label="搜索候选" placeholder="名称 / 代码" value={search} onChange={e=>setSearch(e.target.value)}/></label><button className="kd-button" onClick={()=>{setSector('all');setSearch('');}}>重置筛选</button></div>
      <DataComponent id="kd-candidates" queryId="candidates" title={`重点候选 · ${candidates.length} / 最多5只`} kind="table" variant="card" sourceRows={candidates} displayRows={candidates} scopeFilters={[{label:'行业',value:sector==='all'?'全部':sector},{label:'搜索',value:search||'全部'}]}>
        <div className="kd-table-scroll"><table className="kd-table kd-candidate-table" data-reviewed-rows><thead><tr><th>对象 / 行业</th><th>历史状态</th><th>参考价</th><th>重新研究区 ≠ 买价</th><th>参考毛R</th><th>证据</th></tr></thead><tbody>{candidates.map(s=><tr key={s.code}><td><strong>{s.name}</strong><small>{s.code} · {s.sector}</small></td><td><span className="kd-badge">{s.classification} · {s.recordStatus}</span></td><td>{numberText(s.price)}</td><td>{numberText(s.zoneLow)}–{numberText(s.zoneHigh)}</td><td>{numberText(grossR(s))}</td><td><button className="kd-button" onClick={()=>setSelected(s)} aria-label={`查看${s.name}证据`}>查看证据 ↗</button></td></tr>)}</tbody></table></div>
        {candidates.length===0 && <p className="kd-empty">该筛选没有重点候选；不补齐、不编造推荐。可重置筛选。</p>}<p className="kd-muted">13:30抓取报价，源端报价时点未知。三只当时均未通过当前结构2R要求；净R与完整评分未覆盖。主攻0、获准执行备选0是原记录结论。</p>
      </DataComponent>
    </>}
    {tab === 'ledger' && <><SectionHeader id="ledger-heading" title="保留版本，不复活旧计划"/><DataComponent id="kd-plan-ledger" queryId="plans" title="计划与失效记录" kind="table" variant="card" sourceRows={rows('plans')} displayRows={rows('plans')}>
      <div className="kd-table-scroll"><table className="kd-table kd-ledger" data-reviewed-rows><thead><tr><th>对象 / 版本</th><th>记录时状态</th><th>本版展示</th><th>原因与边界</th></tr></thead><tbody>{rows('plans').map((p,i)=><tr key={`${p.code}-${i}`}><td><strong>{p.name}</strong><small>{p.version}</small></td><td>{p.recordStatus}</td><td>{p.nowStatus}</td><td>{p.reason}<small>{p.expiry}</small></td></tr>)}</tbody></table></div><p className="kd-warning">只读研究摘录，不是订单/成交台账；本版没有新增计划、审批、仓位或交易按钮。</p>
      {!rows('plans').length && <p className="kd-empty">历史计划记录未覆盖；不代表没有计划或持仓。</p>}
    </DataComponent></>}
    {tab === 'health' && <><SectionHeader id="health-heading" title="覆盖范围与降级状态"/><DataComponent id="kd-data-health" queryId="coverage" title="来源检查表" kind="table" variant="card" sourceRows={rows('coverage')} displayRows={rows('coverage')}>
      <div className="kd-table-scroll"><table className="kd-table kd-health" data-reviewed-rows><thead><tr><th>数据</th><th>状态</th><th>源端时点</th><th>范围</th><th>限制</th></tr></thead><tbody>{rows('coverage').map(r=><tr key={r.name}><td>{r.name}</td><td><span className="kd-badge">{r.status}</span></td><td>{r.sourceTime??'未知 / 不可用'}</td><td>{r.scope}</td><td>{r.limitation}</td></tr>)}</tbody></table></div><p className="kd-muted">所有数值来自有日期的本地研究报告；本轮未重取市场数据，未认证源接口当前可用。组件菜单保留来源与原始行检查。</p>
      {!rows('coverage').length && <p className="kd-empty">覆盖检查表不可用；数据健康状态未知。</p>}
    </DataComponent></>}
    <footer className="kd-footer">本轮优化：保留源端时间；日历核验后分类；失败与过期显式降级；行情与历史计划隔离。软件测试不代表策略收益验证。</footer>
    <Evidence stock={selected} onClose={()=>setSelected(null)}/>
  </article>;
}
