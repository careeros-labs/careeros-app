/** Where one Today block stands; the page says "Done for today" only when every block is empty. */
export type BlockStatus = "loading" | "error" | "empty" | "ready";

/** A block's status from the query it reads and how many items it shows. */
export function blockStatus(
  query: { isPending: boolean; isError: boolean },
  count: number,
): BlockStatus {
  if (query.isPending) return "loading";
  if (query.isError) return "error";
  return count > 0 ? "ready" : "empty";
}
