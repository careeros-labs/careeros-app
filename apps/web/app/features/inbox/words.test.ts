import { describe, expect, it } from "vitest";

import { makeMail } from "../../mocks/mail";
import { afterRemoving, chipsOf, initials, mailParts, needsYou, shortWhen } from "./inbox-words";

describe("inbox words", () => {
  it("makes two-letter initials from the address name", () => {
    expect(initials("priya.k@apex.example")).toBe("PK");
    expect(initials("lee@example.com")).toBe("LE");
    expect(initials("no-reply@hire.lever.co")).toBe("NR");
    expect(initials("@x")).toBe("?");
  });

  it("flags mail that waits for the person", () => {
    expect(needsYou(makeMail({ category: "offer" }))).toBe(true);
    expect(needsYou(makeMail({ category: "confirmation" }))).toBe(false);
    expect(needsYou(makeMail({ category: "confirmation", sender_warnings: ["x"] }))).toBe(true);
    expect(needsYou(makeMail({ category: "confirmation", document_mention: "passport" }))).toBe(
      true,
    );
  });

  it("shows terms and pay for a vendor mail, else the kind of mail; never invents either", () => {
    expect(chipsOf(makeMail({ category: "rejection" }))).toEqual(["Not selected"]);
    const vendor = makeMail({
      kind: "vendor_requirement",
      understood: {
        tax_terms: { value: ["c2c"], quote: null },
        pay: { min: { amount: "70", currency: "USD", period: "hour" }, max: null, quote: null },
        end_client: null,
      },
    });
    expect(chipsOf(vendor)).toEqual(["C2C", "From $70/hr"]);
    const bare = makeMail({
      kind: "vendor_requirement",
      category: "recruiter_outreach",
      understood: { tax_terms: { value: [] }, pay: null, end_client: null },
    });
    expect(chipsOf(bare)).toEqual(["Recruiter or vendor"]);
  });

  it("says Yesterday and weekday names, not long dates", () => {
    const now = new Date(2026, 11, 10, 12, 0);
    expect(shortWhen(new Date(2026, 11, 9, 20, 0).toISOString(), now)).toBe("Yesterday");
    expect(shortWhen(new Date(2026, 11, 7, 9, 0).toISOString(), now)).toBe(
      new Intl.DateTimeFormat(undefined, { weekday: "short" }).format(new Date(2026, 11, 7)),
    );
  });

  it("picks the mail to show after one is done", () => {
    expect(afterRemoving(["a", "b", "c"], "b")).toBe("c");
    expect(afterRemoving(["a", "b", "c"], "c")).toBe("b");
    expect(afterRemoving(["a"], "a")).toBeNull();
  });

  it("splits a mail into its own paragraphs and the tail, and never cuts a 'Thanks for' sentence", () => {
    const { main, rest } = mailParts(
      "Hi,\n\nThanks for the rate, it works.\nMore.\n\nRegards,\nSam\n> old",
    );
    expect(main).toEqual(["Hi,", "Thanks for the rate, it works.\nMore."]);
    expect(rest).toBe("Regards,\nSam\n> old");
    // A mail that starts with a quote or a sign-off is shown whole.
    expect(mailParts("Thanks,\nSam")).toEqual({ main: ["Thanks,\nSam"], rest: null });
    expect(mailParts("")).toEqual({ main: [], rest: null });
  });
});
