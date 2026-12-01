import { useEffect, useState, type ReactNode } from "react";
import {
  read,
  formatTime,
  statusLabel,
  staleLabel,
  displayNumber as num,
  text,
  sourceTime,
  modeLabel,
  type Component,
  type Meta,
  type Row,
} from "./model";
export function useRead<T>(path: string | null, refresh = 0, native = false) {
  const [state, setState] = useState<{
    path?: string | null;
    data?: T;
    error?: string;
    loading: boolean;
    /** Retained same-path snapshot is not confirmation of this refresh. */
    stale: boolean;
  }>({ loading: !!path, stale: false });
  useEffect(() => {
    let alive = true;
    const controller = new AbortController();
    if (!path) {
      setState({ path, loading: false, stale: false });
      return;
    }
    setState((old) => ({
      ...(old.path === path ? old : {}),
      path,
      error: undefined,
      loading: true,
      stale: old.path === path && old.data !== undefined,
    }));
    read<T>(path, native, controller.signal)
      .then((data) => {
        if (alive) setState({ path, data, loading: false, stale: false });
      })
      .catch((e) => {
        if (alive)
          setState((old) => ({
            ...(old.path === path ? old : {}),
            path,
            error: String(e.message || e),
            loading: false,
            stale: old.path === path && old.data !== undefined,
          }));
      });
    return () => {
      alive = false;
      controller.abort();
    };
  }, [path, refresh, native]);
  return state.path === path ? state : { loading: !!path, stale: false };
}
export function Box({
  title,
  kicker,
  children,
  className = "",
}: {
  title: string;
  kicker?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`kd-box ${className}`}>
      <header className="kd-box-head">
        <h2>{title}</h2>
        {kicker && <span>{kicker}</span>}
      </header>
      {children}
    </section>
  );
}
export function Empty({
  message = "数据待验证，不据此作交易判断。",
}: {
  message?: string;
}) {
  return <p className="kd-empty">{message}</p>;
}
export function Status({
  loading,
  error,
}: {
  loading?: boolean;
  error?: string;
}) {
  return (
    <>
      {loading && (
        <p className="kd-muted" role="status">
          正在更新数据…
        </p>
      )}
      {error && (
        <p className="kd-warning" role="alert">
          本次更新未完成，请稍后刷新。已有内容仅作上次快照，非本次确认。
        </p>
      )}
    </>
  );
}
export function Source({
  component,
  meta,
}: {
  component?: Component;
  meta?: Meta;
}) {
  const value = component || meta;
  return (
    <details className="kd-source">
      <summary>数据时间 · {formatTime(sourceTime(value || {}))} · {modeLabel(value?.dataMode)}</summary>
      <dl>
        <dt>行情 / 内容时间</dt>
        <dd>{formatTime(sourceTime(value || {}))}</dd>
        <dt>模式</dt>
        <dd>
          {modeLabel(value?.dataMode)} · {statusLabel(value?.status)}
        </dd>
        <dt>过期状态</dt>
        <dd className={component?.stale === true ? "kd-warning" : undefined}>
          {staleLabel(component?.stale)}
          {component?.stale === false && "（不代表实时）"}
        </dd>
        {component?.coverage && (
          <>
            <dt>覆盖</dt>
            <dd>
              {text(component.coverage.received)} /{" "}
              {text(component.coverage.expected)} ·{" "}
              {component.coverage.complete ? "完整" : "部分"}
            </dd>
          </>
        )}
      </dl>
      {(component?.error || !!meta?.warnings?.length) && <p className="kd-warning">部分数据尚未核验，请结合各项缺失提示使用。</p>}
    </details>
  );
}
export function Percent({ value }: { value: unknown }) {
  return (
    <span
      className={
        typeof value === "number"
          ? value > 0
            ? "kd-up"
            : value < 0
              ? "kd-down"
              : ""
          : ""
      }
    >
      {typeof value === "number" && value > 0 ? "+" : ""}
      {num(value)}
      {typeof value === "number" ? "%" : ""}
    </span>
  );
}
export type Pick = (code: string, name?: string) => void;
export function StockRows({ rows, onPick }: { rows: Row[]; onPick: Pick }) {
  return (
    <>
      {rows.map((r, i) => (
        <button
          className="kd-row kd-click-row"
          key={`${text(r.code || r.symbol)}-${i}`}
          onClick={() => onPick(text(r.code || r.symbol), text(r.name))}
        >
          <span>
            {text(r.name)}
            <small>{text(r.code || r.symbol)}</small>
          </span>
          <span>
            {num(r.price)} <Percent value={r.pct ?? r.changePct} />
          </span>
        </button>
      ))}
    </>
  );
}
