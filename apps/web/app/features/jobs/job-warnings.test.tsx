import type { QualityFlagOut } from "@careeros/api-client";
import { render, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { WarningChips, WarningList } from "./job-warnings";

// A code this web build has never seen: the server may add new warning codes (BREAKING line 2026-12-09).
const unknown = {
  code: "some_future_code",
  level: "check",
  reason: "Says you must buy your own laptop.",
  quote: "buy your own laptop",
} as unknown as QualityFlagOut;

describe("job warnings", () => {
  it("shows an unknown warning code as a plain warning with its reason", () => {
    const { container } = render(<WarningChips flags={[unknown]} />);
    const chips = within(container).getByRole("list", { name: "Warnings" });
    expect(within(chips).getByText("Check: Says you must buy your own laptop.")).toBeTruthy();
  });

  it("lists an unknown warning code with the posting's words on the detail page", () => {
    const { container } = render(<WarningList flags={[unknown]} />);
    expect(within(container).getByText("Check: Says you must buy your own laptop.")).toBeTruthy();
    expect(within(container).getByText("buy your own laptop")).toBeTruthy();
  });
});
