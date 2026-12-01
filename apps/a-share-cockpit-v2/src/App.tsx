import { useCallback, useEffect, useRef, useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router";
import { NAV, healthSummary, normalizeCode, type Market } from "./kd/model";
import { readStockLocation, stockHash, withoutStockHash, type StockPanel } from "./kd/stock/location";
import { researchReturnFocus } from "./kd/stock/focus";
import {
  useRead,
  Status,
  Overview,
  Mainline,
  News,
  Review,
  Research,
  Search,
  Detail,
  ResearchEntry,
} from "./kd/ui";
import "./kd/style.css";
export default function App() {
  const [refresh, setRefresh] = useState(0),
    [selection, setSelection] = useState<{
      code: string;
      name?: string;
    } | null>(null);
  const location = useLocation();
  const navigate = useNavigate();
  const { pathname } = location;
  const stockLocation = readStockLocation(location.hash);
  const detailActive = !!stockLocation || !!selection;
  const detailHost = useRef<HTMLDivElement>(null);
  const opening = useRef<{ hash: string; focus: HTMLElement | null } | null>(null);
  const active = NAV.find((n) => n.path === pathname) || NAV[4];
  const market = useRead<Market>("/api/cockpit/market", refresh, true);
  const pick = useCallback((raw: string, name?: string) => {
    const code = normalizeCode(raw);
    opening.current = { hash: location.hash, focus: document.activeElement instanceof HTMLElement ? document.activeElement : null };
    if (/^(sh|sz|bj)\d{6}$/.test(code)) {
      setSelection(null);
      navigate({ pathname, search: location.search, hash: stockHash({ code, panel: "overview" }) });
    } else setSelection({ code, name });
  }, [location.hash, location.search, navigate, pathname]);
  const close = useCallback(() => {
    if (stockLocation) {
      // Only our own opening push may go back; a direct URL must not leave the app.
      if (opening.current) navigate(-1);
      else navigate({ pathname, search: location.search, hash: withoutStockHash(location.hash) }, { replace: true });
    } else setSelection(null);
  }, [location.hash, location.search, navigate, pathname, stockLocation]);
  const changePanel = useCallback((panel: StockPanel) => {
    if (stockLocation) navigate({ pathname, search: location.search, hash: stockHash({ code: stockLocation.code, panel }) }, { replace: true });
  }, [location.search, navigate, pathname, stockLocation]);
  const closeRef = useRef(close);
  useEffect(() => { closeRef.current = close; }, [close]);
  useEffect(() => {
    if (!detailActive) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const returnFocus = opening.current?.focus;
    detailHost.current?.querySelector<HTMLElement>("#kd-detail-title")?.focus();
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape") { event.preventDefault(); closeRef.current(); return; }
      if (event.key !== "Tab") return;
      const focusable = [...(detailHost.current?.querySelectorAll<HTMLElement>('button:not([disabled]), a[href], input, select, summary, [tabindex]:not([tabindex="-1"])') ?? [])]
        .filter(element => element.getClientRects().length > 0 && element.tabIndex >= 0);
      const first = focusable[0], last = focusable.at(-1);
      if (!first) return;
      if (event.shiftKey && (document.activeElement === first || !focusable.includes(document.activeElement as HTMLElement))) {
        event.preventDefault(); last?.focus();
      } else if (!event.shiftKey && (document.activeElement === last || !focusable.includes(document.activeElement as HTMLElement))) {
        event.preventDefault(); first.focus();
      }
    };
    document.addEventListener("keydown", key);
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", key);
      opening.current = null;
      // Wait for React to remove inert before returning keyboard focus.
      requestAnimationFrame(() => {
        researchReturnFocus(
          returnFocus,
          document.querySelector<HTMLElement>('.kd-stock-search input'),
          document.getElementById("kd-content"),
        )?.focus();
      });
    };
  }, [detailActive]);
  const date = market.data?.calendar?.session;
  return (
    <div className="kd-app">
      <div className="kd-app-background" inert={detailActive} aria-hidden={detailActive || undefined}>
      <a className="kd-skip" href="#kd-content">
        跳到主要内容
      </a>
      <aside className="kd-sidebar">
        <NavLink to="/" className="kd-brand">
          <span>
            KD<span className="kd-brand-dot">.</span>
          </span>
          <small>RESEARCH DESK</small>
        </NavLink>
        <nav aria-label="主导航">
          {NAV.map((n) => (
            <NavLink to={n.path} end key={n.path}>
              <i>{n.icon}</i>
              <span>{n.label}</span>
              <small>0{NAV.indexOf(n) + 1}</small>
            </NavLink>
          ))}
        </nav>
        <div className="kd-sidebar-foot">
          <span className="kd-live-dot" /> 私有 · 只读
          <br />
          <small>Verify before trusting.</small>
          <p>
            不接账户 · 不下单
            <br />
            不发送消息 · 不建计划任务
          </p>
        </div>
      </aside>
      <div className="kd-workspace">
        <header className="kd-topbar">
          <div className="kd-topbar-title">
            <b>KD / {active.label}</b>
            <span>
              交易日{" "}
              {date
                ? `${date.slice(0, 4)}-${date.slice(4, 6)}-${date.slice(6, 8)}`
                : "待核验"}{" "}
              ·{" "}
              {market.data?.calendar?.isOpen == null
                ? "日历待核验"
                : market.data.calendar.isOpen
                  ? "交易日内，仍需核时间"
                  : "休市 / 最近收盘"}
            </span>
            <small>{healthSummary(market.data)}</small>
          </div>
          <Search onPick={pick} />
          <button
            className="kd-refresh"
            disabled={market.loading}
            onClick={() => setRefresh((n) => n + 1)}
            aria-label="刷新当前数据，保留筛选"
          >
            ↻ <span>{market.loading ? "核对中" : "刷新"}</span>
          </button>
        </header>
        <main id="kd-content" tabIndex={-1}>
          <Status loading={market.loading} error={market.error} />
          {pathname === "/" ? (
            <Overview market={market.data} refresh={refresh} onPick={pick} marketStale={market.stale || market.loading}/>
          ) : pathname === "/mainline" ? (
            <Mainline market={market.data} refresh={refresh} onPick={pick} marketStale={market.stale || market.loading}/>
          ) : pathname === "/news" ? (
            <>
              <div className="kd-page-heading">
                <div>
                  <p className="kd-eyebrow">NEWS / READ THE SOURCE</p>
                  <h1>事件先核来源</h1>
                </div>
              </div>
              <News refresh={refresh} />
            </>
          ) : pathname === "/review" ? (
            <Review market={market.data} onPick={pick} refresh={refresh} marketStale={market.stale || market.loading}/>
          ) : (
            <Research
              key={pathname}
              refresh={refresh}
              onPick={pick}
              initial={
                pathname === "/goods"
                  ? "commodities"
                  : pathname === "/fin"
                    ? "finance"
                    : pathname === "/ai"
                      ? "ai"
                      : pathname === "/gold"
                        ? "gold"
                        : "global"
              }
            />
          )}
          <footer className="kd-footer">
            研究辅助，不构成交易指令 · 数据有缺口时保留不确定性 ·
            上游开源作品遵循 MIT License
          </footer>
        </main>
      </div>
      <nav className="kd-bottom-nav" aria-label="手机主导航">
        {NAV.map((n) => (
          <NavLink key={n.path} to={n.path} end>
            <i>{n.icon}</i>
            <span>{n.label}</span>
          </NavLink>
        ))}
      </nav>
      </div>
      <div ref={detailHost} className="kd-detail-host">
      {stockLocation ? <ResearchEntry key={stockLocation.code} location={stockLocation} refresh={refresh} onPanel={changePanel} onClose={close} onRefresh={() => setRefresh(n => n + 1)} /> : selection && (
        <Detail
          key={selection.code}
          {...selection}
          refresh={refresh}
          onClose={close}
          manageFocus={false}
        />
      )}
      </div>
    </div>
  );
}
