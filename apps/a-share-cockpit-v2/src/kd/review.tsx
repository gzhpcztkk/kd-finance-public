import { useRef, useState } from "react";
import { Link } from "react-router";
import archive from "../../docs/kd-v2-review-archive.json";
import { safeUrl, REVIEW_SECTIONS, SCENARIOS, type Market } from "./model";
import { Box, type Pick } from "./shared";
import { Health, Indices, Breadth, Pools, Industry } from "./market";
import {LadderPanel} from './LadderPanel';
import { EmotionPanel } from "./stock/EmotionPanel";
import { IntradayPanel } from './IntradayPanel';
export function Review({
  market,
  onPick = () => {},
  refresh = 0,
  marketStale=false,
}: {
  market?: Market;
  onPick?: Pick;
  refresh?: number;
  marketStale?: boolean;
}) {
  const [date, setDate] = useState("current");
  const [selectionRequest,setSelectionRequest]=useState<{code:string;revision:number}>();
  const industryRef=useRef<HTMLDivElement>(null);
  const selectIndustry=(code:string)=>{
    setSelectionRequest(previous=>({code,revision:(previous?.revision??0)+1}));
    industryRef.current?.scrollIntoView({block:'start',behavior:'smooth'});
    industryRef.current?.focus({preventScroll:true});
  };
  const historical = date !== "current";
  return (
    <>
      <div className="kd-page-heading">
        <div>
          <p className="kd-eyebrow">REVIEW / CONDITIONS BEFORE CONCLUSIONS</p>
          <h1>复盘与次日脚本</h1>
        </div>
        <label>
          复盘日期
          <select value={date} onChange={(e) => setDate(e.target.value)}>
            <option value="current">
              当前事实 · {market?.calendar?.session || "日期待核"}
            </option>
            <option value={archive.date}>{archive.date} 历史研究</option>
          </select>
        </label>
      </div>
      {historical ? (
        <>
          <p className="kd-callout">
            {archive.disclosure} 所有历史条件已经过期，不延用为当前触发。
          </p>
          <Box title={archive.summary} kicker={archive.date}>
            <p>历史研究记录 · {archive.asOf}</p>
          </Box>
          <div className="kd-review-grid">
            {archive.sections.map((s, i) => (
              <section className="kd-box" data-review-module={s.id} key={s.id}>
                <header className="kd-box-head">
                  <h2>
                    <i>{String(i + 1).padStart(2, "0")}</i>
                    {s.title}
                  </h2>
                  <span>{s.status}</span>
                </header>
                <details open>
                  <summary>研究记录与缺口</summary>
                  {s.points.map((p) => (
                    <p key={p}>{p}</p>
                  ))}
                  <p className="kd-warning">缺口：{s.missing}</p>
                  <small>
                    数据日期：{archive.asOf}
                  </small>
                </details>
              </section>
            ))}
          </div>
          <p className="kd-muted">
            历史无成交 8 是另一个成交状态维度，不能再加到上涨 1981 + 下跌 3364 +
            平盘 231 = 5576 上。
          </p>
          {archive.links.map((l) => (
            <a
              className="kd-text-link"
              key={l.url}
              href={safeUrl(l.url)!}
              target="_blank"
              rel="noopener noreferrer"
            >
              {l.label} ↗
            </a>
          ))}
          <p className="kd-callout">本轮优化：{archive.currentOptimization}</p>
        </>
      ) : (
        <>
          <p className="kd-callout">
            未完成复盘：情绪诊断按三日证据生成，不构成完整复盘或选股结论。持仓
            / 交易未知。
          </p>
          <div className="kd-review-grid">
            {REVIEW_SECTIONS.map((title, i) => (
              <section className="kd-box" data-review-module={i} key={title}>
                <header className="kd-box-head">
                  <h2>
                    <i>{String(i + 1).padStart(2, "0")}</i>
                    {title}
                  </h2>
                  <span>{i === 0 ? "事实 / 覆盖见下方" : "待验证"}</span>
                </header>
                <details open>
                  <summary>展开证据与验证条件</summary>
                  {i === 0 ? (
                    <>
                      <p>
                        交易日：{market?.calendar?.session || "未知"}；先核全 A
                        广度、指数、行业资金、涨跌停与炸板池，不以自选代替市场。
                      </p>
                      <Indices market={market} onPick={onPick} />
                      <div className="kd-grid">
                        <Breadth market={market} />
                        <Pools market={market} onPick={onPick} stale={marketStale}/>
                      </div>
                      <div ref={industryRef} tabIndex={-1} aria-label="板块资金与成分研究"><Industry market={market} onPick={onPick} refresh={refresh} stale={marketStale} selectionRequest={selectionRequest}/></div>
                      <p>成交量 / 成交额：未覆盖。不可用数据保留缺口。</p>
                    </>
                  ) : i === 1 ? (
                    <><IntradayPanel market={market} stale={marketStale}/><EmotionPanel refresh={refresh} market={market} marketStale={marketStale} onSelectIndustry={selectIndustry}/></>
                  ) : i === 2 ? (
                    <>
                      <LadderPanel market={market} onPick={onPick} refresh={refresh} stale={marketStale}/>
                      <p>
                        绝对龙头、识别属性、板块梯队、中军、卡位与跟风纵深：均待验证。
                      </p>
                      <p>
                        行业涨幅与资金流分开记录；当前主攻 /
                        备选资格未授予，观察不等于入选。
                      </p>
                      <Link to="/mainline" className="kd-text-link">
                        进入板块与三池核对 →
                      </Link>
                    </>
                  ) : i === 3 ? (
                    <>
                      <p>
                        竞价 → 首次分歧 → 弱转强 → 回封 →
                        失败点，五段均需逐段核对。
                      </p>
                      <p>
                        可在研究详情查看原始分钟曲线；分钟数据不替代逐笔盘口，缺失量能则不认证修复。
                      </p>
                    </>
                  ) : i === 4 ? (
                    <>
                      <p>
                        缠论笔 / 中枢 /
                        背驰与威科夫供需阶段未认证；L2、CVD、完整 18 维待验证。
                      </p>
                      <p>
                        买入触发：所有硬标准通过且计划净收益风险比 ≥
                        2:1。拒绝触发：结构失效、量能不确认或数据缺失。
                      </p>
                      <p>
                        结构止损价待核，333-small
                        执行不作为账户适用假设；按正常资金风险框架研究。
                      </p>
                    </>
                  ) : i === 5 ? (
                    <>
                      <p>
                        公告、业绩和政策需按公司与时间窗核对。快讯仅为线索，不当作已证实的业绩预期差。
                      </p>
                      <Link to="/news" className="kd-text-link">
                        查看原文与时间 →
                      </Link>
                    </>
                  ) : i === 6 ? (
                    <div className="kd-scenarios">
                      {SCENARIOS.map((s) => (
                        <article key={s.name}>
                          <h3>{s.name}</h3>
                          <p>
                            <b>触发：</b>
                            {s.trigger}
                          </p>
                          <p>
                            <b>动作：</b>
                            {s.action}
                          </p>
                          <p>
                            <b>失效 / 止损：</b>
                            {s.invalidation}
                          </p>
                          <p>
                            <b>仓位响应：</b>
                            {s.risk}
                          </p>
                        </article>
                      ))}
                    </div>
                  ) : (
                    <>
                      <p>
                        前案验证：尚无当前交易日已授权计划和成交记录；不补填成交、盈亏或成功率。
                      </p>
                      <p>
                        本轮优化（已落实）：当前事实与历史计划隔离；空缺保留为空，不把抓取时间充当行情时间。
                      </p>
                      <p>
                        待验证：同日期完成市场 → 主线 → 证据 →
                        复盘闭环；下一轮检查是否有足够分钟、公告及订单流证据。无新证据不放宽规则。
                      </p>
                      <p>
                        默认风险核算：最大损失 = 资金 × 风险比例；股数 =
                        最大损失 ÷（入场 −
                        结构止损）。实际账户未知，不生成仓位指令。
                      </p>
                    </>
                  )}
                </details>
              </section>
            ))}
          </div>
          <Health market={market} refresh={refresh} />
        </>
      )}
    </>
  );
}
