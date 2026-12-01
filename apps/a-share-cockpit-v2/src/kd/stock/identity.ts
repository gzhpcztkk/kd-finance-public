import type { ContextPayload, ResearchResult } from "./types";

/** Permission comes from the exact stock master identity, never from a code prefix. */
export function researchIdentity(
  code: string,
  context?: ResearchResult<ContextPayload>,
  readState: { error?: string; stale?: boolean } = {},
): "stock" | "legacy" | "unverified" {
  if (code === "sh000001") return "legacy";
  if (readState.error || readState.stale || !/^(sh|sz|bj)\d{6}$/.test(code) ||
      context?.code !== code || !context.data || context.state === "unavailable") return "unverified";
  const data = context.data;
  if (data.securityKind === "index" || data.securityKind === "fund") return "legacy";
  const identity = data.identity;
  const tsCode = `${code.slice(2)}.${code.slice(0, 2).toUpperCase()}`;
  const exchange = { sh: "SSE", sz: "SZSE", bj: "BSE" }[code.slice(0, 2)];
  return data.securityKind === "stock" && identity?.code === code && identity.tsCode === tsCode &&
    identity.exchange === exchange && identity.listStatus === "L" && identity.provider === "Tushare" &&
    typeof identity.name === "string" && !!identity.name.trim() ? "stock" : "unverified";
}
