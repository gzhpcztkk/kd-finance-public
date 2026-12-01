import { useState } from "react";
import { Link } from "react-router";
import { formatTime, text, safeUrl, type Row, type Envelope } from "./model";
import { Box, Empty, Source, Status, useRead } from "./shared";
export function NewsList({ rows }: { rows: Row[] }) {
  return (
    <div className="kd-news-list">
      {rows.map((r, i) => {
        const url = safeUrl(r.canonicalUrl || r.url);
        return (
          <article key={text(r.id ?? i)}>
            <div className="kd-news-meta">
              <time>{formatTime(r.time)}</time>
            </div>
            <h3>
              {url ? (
                <a href={url} target="_blank" rel="noopener noreferrer">
                  {text(r.title || r.briefContent || r.content)} ↗
                </a>
              ) : (
                text(r.title || r.briefContent || r.content)
              )}
            </h3>
            {Boolean(r.title) && (
              <p>{text(r.briefContent || r.content || "正文未返回")}</p>
            )}
          </article>
        );
      })}
      {!rows.length && <Empty message="当前筛选无快讯，或数据未返回。" />}
    </div>
  );
}
export function News({
  refresh = 0,
  compact = false,
}: {
  refresh?: number;
  compact?: boolean;
}) {
  const [keyword, setKeyword] = useState("");
  const { data, error, loading } = useRead<Envelope<Row[]>>(
    "/api/news?size=60",
    refresh,
  );
  const rows = (data?.data || []).filter((r) =>
    `${text(r.title)} ${text(r.content)} ${text(r.briefContent)}`.includes(
      keyword,
    ),
  );
  return (
    <Box
      title={compact ? "最新快讯" : "快讯时间线"}
      kicker="手动刷新 · 不自动插入抢滚动"
    >
      <Status error={error} loading={loading} />
      {!compact && (
        <label className="kd-search-label">
          关键词筛选
          <input
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            placeholder="事件、公司、行业关键词"
          />
        </label>
      )}
      <NewsList rows={compact ? rows.slice(0, 5) : rows} />
      <Source meta={data?.meta} />
      {compact && (
        <Link className="kd-text-link" to="/news">
          查看完整时间线 →
        </Link>
      )}
    </Box>
  );
}
