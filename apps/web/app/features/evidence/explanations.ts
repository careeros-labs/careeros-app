import type { CaseStudyOut } from "@careeros/api-client";

// About 150 spoken words a minute: 30 seconds, 1 minute, 2 minutes.
const BUDGET = { short: 75, medium: 150, long: 300 } as const;
const ORDER = ["problem", "approach", "built", "result", "learned"] as const;
type Part = (typeof ORDER)[number];

export const words = (text: string) => text.split(/\s+/).filter(Boolean).length;
const sentences = (text: string | null | undefined) =>
  (text ?? "")
    // A line end always ends a sentence (bullets often have no full stop); after . ! ? only when
    // the next word starts with a capital or a digit, so "Example Corp. on data." stays whole.
    .split(/(?<=[.!?])\s+(?=[^a-z])|\n+/)
    .map((s) => s.trim())
    .filter(Boolean);

type Pick = { part: Part; n: number; text: string };

/**
 * H9: spoken versions of a case study by rules, never AI: only the person's own sentences, whole,
 * in story order (problem, approach, what was built, result, what was learned). The 30-second one
 * takes the first sentence of the problem, what was built and the result; the 1-minute one may add
 * the approach and the lesson; the 2-minute one may add every sentence. Each longer version holds
 * the shorter one, and a sentence that does not fit is left out, never cut.
 */
export function explanations(study: CaseStudyOut): Record<keyof typeof BUDGET, string> {
  const all: Pick[] = ORDER.flatMap((part) =>
    sentences(study[part]).map((text, n) => ({ part, n, text })),
  );
  const first = (part: Part) => all.filter((p) => p.part === part && p.n === 0);
  const tiers: Pick[][] = [
    [...first("problem"), ...first("built"), ...first("result")],
    [...first("approach"), ...first("learned")],
    all.filter((p) => p.n > 0),
  ];
  const chosen: Pick[] = [];
  const out = {} as Record<keyof typeof BUDGET, string>;
  (["short", "medium", "long"] as const).forEach((size, i) => {
    for (const pick of tiers.slice(0, i + 1).flat()) {
      const used = chosen.reduce((sum, p) => sum + words(p.text), 0);
      if (!chosen.includes(pick) && used + words(pick.text) <= BUDGET[size]) chosen.push(pick);
    }
    out[size] = [...chosen]
      .sort((a, b) => ORDER.indexOf(a.part) - ORDER.indexOf(b.part) || a.n - b.n)
      .map((p) => p.text)
      .join(" ");
  });
  return out;
}
