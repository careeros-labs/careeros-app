import type { DataCount } from "@careeros/api-client";

/** CO-UX-11: "3 applications, 1 interview round and 1 story", for a delete to say what goes. */
export function countsText(items: DataCount[]): string {
  const parts = items.map((c) => `${c.count} ${c.label}`);
  return parts.length > 1
    ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}`
    : (parts[0] ?? "");
}
