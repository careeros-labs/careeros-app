import { describe, expect, it } from "vitest";

// CO-LEGAL-05: no "guaranteed job", no made-up accuracy numbers, no "undetectable" (FTC Operation AI Comply).
// The promise is banned, not the word: "CareerOS cannot guarantee a job" is honest and allowed.
const BANNED = [
  /\bwe guarantee/i,
  /guarantee[sd]? (a |an |your )?(job|interview|offer|hire|placement)/i,
  /\bguaranteed\b/i,
  /undetectable/i,
  /\d+\s?%\s?(accura|success|interview|hire)/i,
];
// Files that may quote a banned phrase to say we do not do it. Empty today: add a path here only
// with a reason, and only for a line that names the rule itself.
const QUOTES_THE_RULE: string[] = [];
const copy = import.meta.glob(["../../**/*.{ts,tsx}", "!../../**/*.test.{ts,tsx}"], {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;

// CO-LEGAL-06 (D48): CareerOS takes no fee per job or application from anyone. These three
// name other people's money: a posting that asks the seeker for a fee (a warning sign), the
// user's own invoice terms, and a client's fee to hire a contractor. A new one needs review.
const KNOWN_MONEY_FIELDS = ["asks_fee", "payment_terms", "right_to_hire_fee"];
const MONEY_WORDS =
  /^\s+([a-z_]*(fee|price|payment|commission|subscription|charge|billing)[a-z_]*)\??:/gm;

describe("Honest marketing and no fees (CO-LEGAL-05, CO-LEGAL-06)", () => {
  it("bans the promise, not the honest word", () => {
    const promises = (text: string) => BANNED.some((word) => word.test(text));
    expect(promises("We guarantee you a job in 30 days")).toBe(true);
    expect(promises("Guaranteed interview!")).toBe(true);
    expect(promises("Your reply is guaranteed")).toBe(true);
    expect(promises("An undetectable bot with 100% success")).toBe(true);
    expect(promises("97% accuracy on every resume")).toBe(true);
    expect(promises("CareerOS cannot promise a job, and gives no guarantee.")).toBe(false);
  });

  it("no screen text promises a job, claims to be undetectable or quotes a made-up rate", () => {
    expect(Object.keys(copy).length).toBeGreaterThan(100);
    const found = Object.entries(copy)
      .filter(([file]) => !QUOTES_THE_RULE.some((allowed) => file.endsWith(allowed)))
      .flatMap(([file, text]) =>
        BANNED.filter((word) => word.test(text)).map((word) => `${file}: ${word}`),
      );
    expect(found).toEqual([]);
  });

  it("the API has no field for a fee CareerOS would take; a new money field needs review", () => {
    const api = Object.values(
      // Every generated file: one api.ts today, one file per tag and model after the split (#359).
      import.meta.glob("../../../../../packages/api-client/src/generated/**/*.ts", {
        query: "?raw",
        import: "default",
        eager: true,
      }) as Record<string, string>,
    ).join("");
    expect(api.length).toBeGreaterThan(1000);
    const fields = [...new Set([...api.matchAll(MONEY_WORDS)].map((match) => match[1]))].sort();
    expect(fields).toEqual(KNOWN_MONEY_FIELDS);
  });
});
