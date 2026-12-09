/** Where one Today block stands; the page says "Done for today" only when every block is empty. */
export type BlockStatus = "loading" | "error" | "empty" | "ready";
