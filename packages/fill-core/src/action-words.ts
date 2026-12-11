import { normalise } from "./detect";
import type { Confidence } from "./detect";

/**
 * The words for an ACTION the app proposes (a form-fill answer, an agent step), each with what to
 * do. FACTS read from a posting or mail use another set (Sure / Fairly sure / Estimate / Not
 * stated, see truth-tag.tsx). The two sets are never mixed in one label. No percent, no model
 * self-rating: the word comes from a code check (CO-UX-15).
 */
export const ACTION_WORDS: Record<Confidence, { word: Confidence; todo: string }> = {
  Sure: { word: "Sure", todo: "Safe to fill" },
  Check: { word: "Check", todo: "Look at it before you send" },
  Unknown: { word: "Unknown", todo: "You must answer this" },
};

export const actionWord = (level: Confidence) => ACTION_WORDS[level];

/** Up to 3 options that start with the answer, when 2 or more could fit: the person picks one. */
export function candidateOptions(options: string[], answer: string): string[] {
  const want = normalise(answer);
  const near = options.filter((o) => normalise(o).startsWith(`${want} `));
  return near.length >= 2 ? near.slice(0, 3) : [];
}
