export type Truth = "fact" | "estimate" | "unknown";

// Border style carries the meaning too, so it never depends on colour alone.
const STYLE: Record<Truth, string> = {
  fact: "border-solid border-line-strong text-ink",
  estimate: "border-dashed border-info text-info",
  unknown: "border-dotted border-line-strong text-muted",
};

/** FACT words only (Sure / Fairly sure / estimate / not stated); action words are in fill-core. "Sure" only for the person's own data; public facts are "Fairly sure"; estimates say so. */
export function certaintyWord(kind: Truth, ownData = false): string {
  if (kind === "estimate") return "estimate";
  if (kind === "unknown") return "not stated";
  return ownData ? "Sure" : "Fairly sure";
}

/** A small tag that always carries a word: the source of a fact, "estimate", or "not stated". */
export function TruthTag({ kind, source }: { kind: Truth; source?: string }) {
  const word = kind === "fact" ? (source ?? "from the posting") : certaintyWord(kind);
  return (
    <span
      data-truth={kind}
      className={`inline-flex items-center rounded-full border px-2 text-small font-semibold ${STYLE[kind]}`}
    >
      {word}
    </span>
  );
}
