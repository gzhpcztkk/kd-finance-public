import {marketPosture,sectorWatches,historicalBasket,t1Outlook,type PostureInput} from './market-posture';
import './market-posture.css';

export interface MarketPostureProps extends PostureInput {onSelectIndustry?:(code:string)=>void}
const pct=(v:number|null)=>v===null?'不可用':`${(v*100).toFixed(2)}%`;
export function MarketPosturePanel({onSelectIndustry,...input}:MarketPostureProps){
  const v=marketPosture(input),watches=sectorWatches(input.market,v.assessmentDate,input.marketStale),basket=historicalBasket(input.result);
  const outlook=t1Outlook(input);
  return <section className="kd-box kd-market-posture" aria-label="市场行动卡">
    <header className="kd-box-head"><h2>市场行动卡 · {v.posture}</h2><span>{v.period}</span></header>
    <div className="kd-posture-grid"><div><h3>最近完成日 · {v.closeDate??'日期待核验'}</h3><p>{v.cycle}：{v.reason}</p></div><div><h3>盘中独立校验 · {v.intraday}</h3><p>盘中广度与指数描述不替代收盘周期；不单凭上涨家数判断强市。</p></div></div>
    <p>{v.ceiling===null?'证据不足以确定当前适用的精确仓位上限。':`政策总仓位上限 ≤${v.ceiling}%（${v.ceiling===30?'弱市':v.ceiling===50?'中性': '强市'}研究映射）。`}上限，不是必须满仓；不是可新增仓位。</p>
    <p className="kd-muted">既有规则：弱市 ≤30% / 中性 ≤50% / 强市 ≤70%。缺少持仓、资金、止损距离与组合风险，不能给出买入股数或加仓数量。T+1 下不摊低破位成本，确认后再核净 2R 与个股资格。</p>
    <h3>同日板块观察候选 · {watches.length} / 3</h3>
    <p className="kd-muted">仅返回样本内涨幅与净额共同为正，按净额排序；梯队、前排、持续性、量价与盘口确认待核验，不等于主攻通过。当前成分名单不当作历史成员。</p>
    {watches.length?<ul className="kd-posture-sectors">{watches.map(s=><li key={s.code}><button disabled={!onSelectIndustry} onClick={()=>onSelectIndustry?.(s.code)}>{s.name} · {s.code} → 行业详情</button><span>{s.date} · 涨幅 {s.changePct.toFixed(2)}% · 净额 {s.netYi.toFixed(2)} 亿元 · 仅观察</span><p className="kd-muted">取消观察：{s.name}同日口径失效、涨幅或净额转为非正、梯队或核心确认失败。未知仍待核，不把未取得证据当作确认通过。</p></li>)}</ul>:<p>无可核验的同日双正行业候选；不补造主线。</p>}
    <section aria-label="T+1 预期判断"><h3>T+1 预期判断 · {outlook.judgment}</h3>
      <p>支持证据：{outlook.supporting.join(' ')}</p><p>反证：{outlook.refuting.join(' ')}</p>
      <p>缺口：{outlook.gaps.join(' ')}</p>
      <p className="kd-muted">行情时效：{outlook.asOf}。结论期限：{outlook.validUntil}</p>
      <p className="kd-muted">定性研究判断，不提供收益预测或胜率。上升/修复和历史正样本不能替代行业持续性与个股买点确认；下方历史统计不构成延续证据。</p>
    </section>
    <details><summary>T+1 历史固定篮子 · 非明日预测</summary>
      {basket?.open?<p>开盘溢价 · 预选 {basket.selectedDate??'待核验'} → 观察 {basket.date}；样本 {basket.open.samples} / {basket.total}，缺失 {basket.open.missing}；中位数 {pct(basket.open.median)}，下行参考（样本最差）{pct(basket.open.downside)}，正收益 {basket.open.positive} / {basket.open.samples}。{basket.open.missing>0?'仅已取得样本，缺失不补零。':''}</p>:<p>开盘溢价：不可用（未提供前收至次日开盘的完整证据）。</p>}
      {basket?<p>收盘收益 · 预选 {basket.selectedDate??'待核验'} → 观察 {basket.date}；样本 {basket.samples} / {basket.total}，缺失 {basket.missing}；中位数 {pct(basket.median)}，下行参考（样本最差）{pct(basket.downside)}，正收益 {basket.positive} / {basket.samples}。{basket.missing>0?'仅已取得样本，缺失不补零。':''}</p>:<p>收盘收益：不可用；样本数、缺失数与日期尚未核验。</p>}
      <p className="kd-muted">历史描述统计，不是胜率或卖出价；少量样本均值不可外推明日收益。当前新买需承担 T+1 隔夜风险。</p>
      <p className="kd-muted">前收参考价口径的次日开/收盘表现；非可实现交易收益，未计成本/除权现金流。未复权数据不证明前日原始收盘等于次日前收参考价。</p>
    </details>
    <p className="kd-muted">本轮优化：市场姿态映射 v1（研究假设，待前向验证）；保留完整性门槛，下一交易日验证延续与失效，不据文档变更宣称绩效改善。实际决策由 KD 作出。</p>
  </section>;
}
