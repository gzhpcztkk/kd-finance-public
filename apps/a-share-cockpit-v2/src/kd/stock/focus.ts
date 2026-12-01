export function researchReturnFocus<T extends { isConnected: boolean }>(
  opener: T | null | undefined,
  search: T | null,
  content: T | null,
): T | null {
  if (opener?.isConnected) return opener;
  // A disappeared search result should return to its search field. Direct links
  // have no opener, so main content is the most meaningful landing point.
  const fallbacks = opener ? [search, content] : [content, search];
  return fallbacks.find(element => element?.isConnected) ?? null;
}
