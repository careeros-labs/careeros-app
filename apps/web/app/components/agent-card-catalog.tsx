import { Card, type Tone } from "./card";

/** CO-UX-18: the cards an agent may ask for. It picks a type and fills text fields; this code
 * draws them. Nothing from the agent becomes markup, and an unknown type draws nothing. */
const CATALOG = {
  job: "sky",
  decision: "butter",
  diff: "lavender",
  approval: "peach",
  plan: "sky",
  progress: "mint",
  handoff: "rose",
  evidence: "mint",
  undo: "butter",
  recap: "lavender",
} as const satisfies Record<string, Tone>;

export const CARD_TYPES = Object.keys(CATALOG);

type Fields = { title?: string; detail?: string };

export function AgentCard({ type, fields }: { type: string; fields: Fields }) {
  if (!Object.hasOwn(CATALOG, type)) return null;
  const tone = CATALOG[type as keyof typeof CATALOG];
  return (
    <Card tone={tone}>
      <div className="px-5 py-4">
        {fields.title ? <h3 className="font-semibold">{fields.title}</h3> : null}
        {fields.detail ? <p>{fields.detail}</p> : null}
      </div>
    </Card>
  );
}
