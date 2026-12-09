import { ApiError } from "@careeros/api-client";
import { describe, expect, it } from "vitest";

import { EMPTY_PREFERENCES, checkDraft, fieldErrors, toDraft, toInput } from "./preferences";

describe("preferences draft", () => {
  it("turns saved rate floors into one row per tax term and back, amounts kept as text", () => {
    const draft = toDraft({
      ...EMPTY_PREFERENCES,
      rate_floors: [{ tax_term: "c2c", amount: "65.50", currency: "USD", period: "hour" }],
    });
    expect(draft.rates.c2c).toEqual({ amount: "65.50", period: "hour" });
    expect(draft.rates.full_time).toEqual({ amount: "", period: "year" });

    draft.rates.full_time = { amount: " 140000 ", period: "year" };
    expect(toInput(draft).rate_floors).toEqual([
      { tax_term: "c2c", amount: "65.50", currency: "USD", period: "hour" },
      { tax_term: "full_time", amount: "140000", currency: "USD", period: "year" },
    ]);
  });

  it("accepts only plain positive amounts with at most 2 decimals", () => {
    const draft = toDraft(EMPTY_PREFERENCES);
    draft.rates.c2c.amount = "65";
    draft.rates.w2.amount = "1e3";
    draft.rates["1099"].amount = "0";
    draft.rates.full_time.amount = "12.345";
    expect(checkDraft(draft)).toEqual({
      "rate_floors.w2": "Use a number like 65 or 65.50.",
      "rate_floors.1099": "Use a number like 65 or 65.50.",
      "rate_floors.full_time": "Use a number like 65 or 65.50.",
    });
    draft.rates.w2.amount = "";
    draft.rates["1099"].amount = "70.5";
    draft.rates.full_time.amount = "140000.00";
    expect(checkDraft(draft)).toEqual({});
  });

  it("puts each 422 error next to its field, rate errors next to their tax term", () => {
    const sent = toInput(toDraft(EMPTY_PREFERENCES));
    sent.rate_floors = [{ tax_term: "w2", amount: "60", currency: "USD", period: "hour" }];
    const error = new ApiError(422, "validation_failed", {
      fields: [
        { loc: ["body", "titles", 3], msg: "String should have at most 100 characters" },
        { loc: ["body", "rate_floors", 0, "amount"], msg: "Input should be greater than 0" },
      ],
    });
    expect(fieldErrors(error, sent)).toEqual({
      titles: "String should have at most 100 characters",
      "rate_floors.w2": "Input should be greater than 0",
    });
    expect(fieldErrors(new ApiError(500, "internal_error"), sent)).toEqual({});
  });
});
