import { displayNumber as num, fractionPercent, moneyYi, text, type Envelope, type Row } from "../model";
import { Empty, Source, Status, useRead } from "../shared";

export function FinanceContent({ data }: { data: Row }) {
  const reports = Array.isArray(data.reports) ? data.reports as Row[] : [];
  const mainop = Array.isArray(data.mainop) ? data.mainop as Row[] : [];
  // The adapter builds mainop from the latest date of the same mainopHistory input,
  // independently of reports; do not label it using the financial report date.
  const mainopDate = (Array.isArray(data.mainopHistory) ? data.mainopHistory as Row[] : []).map(row => row.date).filter((date): date is string => typeof date === "string" && /^\d{4}-\d{2}-\d{2}$/.test(date)).sort().at(-1);
  return <div><h3>{text(data.name)} · {text(data.industry)}</h3>
    {reports.length ? reports.slice(0, 8).map((report, index) => <details className="kd-fin-report" key={index} open={index === 0}><summary>{text(report.label || report.date)} 财报</summary><p className="kd-muted">财报期：{text(report.date)} · 比率不自行年化。</p><div className="kd-fin-metrics">
      {[["revenue", "营业收入（亿元）"], ["netProfit", "净利润（亿元）"], ["revenueYoY", "营收同比 %"], ["profitYoY", "利润同比 %"], ["roe", "ROE %"], ["grossMargin", "毛利率 %"], ["debtRatio", "资产负债率 %"], ["eps", "每股收益（元/股）"], ["ocfPerShare", "经营现金流（元/股）"]].map(([key, label]) => <div key={key}><span>{label}</span><strong>{key === "revenue" || key === "netProfit" ? num(typeof report[key] === "number" ? (report[key] as number) / 1e8 : null) : num(report[key])}</strong></div>)}
    </div></details>) : <Empty message="财务报告未返回。" />}
    {mainop.length > 0 && <><h3>主营构成</h3><p className="kd-muted">主营期：{mainopDate ?? "未核验"} · 独立报告期，不与财报期拼接。</p>{mainop.map((row, index) => <p key={index}>{text(row.name)} · 收入 {moneyYi(row.income)} · 占比 {fractionPercent(row.incomeRatio)}</p>)}</>}
  </div>;
}
/** Mounted only by the selected finance tab; no finance prefetch on overview. */
export function FinancePanel({ code, refresh }: { code: string; refresh: number }) {
  const finance = useRead<Envelope<Row>>(`/api/finance-main?code=${encodeURIComponent(code)}`, refresh);
  return <section className="kd-stock-card"><h2>公司财务与业务构成</h2><Status {...finance} />
    {finance.stale && <p className="kd-warning">上次财务快照，非本次确认。</p>}
    <p className="kd-muted">按原始报告期展示；金额由元换算为亿元，主营占比按小数转换为百分比。报告不是即时财务状态；不因请求成功认定最新报告。</p>
    <Source meta={finance.data?.meta} />
    {finance.data?.data ? <FinanceContent data={finance.data.data} /> : <Empty message="财务尚未返回；缺失不等于零或无风险。" />}
  </section>;
}
