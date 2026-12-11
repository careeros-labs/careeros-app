import { PlanLine } from "./plan-line";

/**
 * CO-UX-18: a fixed catalog of cards. An AI may only choose a type from this list and fill its fields;
 * it never writes markup. Anything else (an unknown type, a wrong field) shows as plain text.
 */
type Known = { type: "note"; text: string } | { type: "plan"; steps: string[]; stopsWhen?: string };

const isText = (value: unknown): value is string => typeof value === "string";

function parse(card: unknown): Known | null {
  if (typeof card !== "object" || card === null) return null;
  const c = card as Record<string, unknown>;
  if (c.type === "note" && isText(c.text)) return { type: "note", text: c.text };
  if (c.type === "plan" && Array.isArray(c.steps) && c.steps.every(isText)) {
    return {
      type: "plan",
      steps: c.steps,
      stopsWhen: isText(c.stopsWhen) ? c.stopsWhen : undefined,
    };
  }
  return null;
}

export function AgentCard({ card }: { card: unknown }) {
  const known = parse(card);
  if (known?.type === "plan") return <PlanLine steps={known.steps} stopsWhen={known.stopsWhen} />;
  if (known?.type === "note") return <p>{known.text}</p>;
  return <p className="text-muted">CareerOS could not show this card.</p>;
}
