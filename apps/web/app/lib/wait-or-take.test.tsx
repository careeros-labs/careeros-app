import type { RateConvertIn, RateConvertOut } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { RATE_CONVERSION } from "../mocks/network";
import { renderScreens, server } from "../mocks/test-server";
import { WaitOrTake } from "./wait-or-take";

// Yearly value in salary dollars by bench weeks, as the rate converter answers with its defaults.
const WORTH: Record<number, Record<string, string>> = {
  0: { "65": "111379", "75": "128953" },
  4: { "65": "101780", "75": "117877" },
  8: { "65": "92180", "75": "106801" },
};

function answer() {
  const sent: RateConvertIn[] = [];
  server.use(
    http.post("/api/v1/rates/convert", async ({ request }) => {
      const body = (await request.json()) as RateConvertIn;
      sent.push(body);
      const cases = [0, 4, 8].map((bench) => ({
        ...RATE_CONVERSION.cases[0]!,
        bench_weeks: bench,
        yearly_value: WORTH[bench]?.[String(body.amount)] ?? "1",
      }));
      return HttpResponse.json({
        ...RATE_CONVERSION,
        amount: String(body.amount),
        cases,
      } satisfies RateConvertOut);
    }),
  );
  return sent;
}

function openDialog() {
  renderScreens({ "/": () => <WaitOrTake /> }, "/");
  fireEvent.click(screen.getByRole("button", { name: "Take now or wait?" }));
  return screen.getByRole("dialog", { name: "Take now or wait?" });
}

function fill(dialog: HTMLElement, wait: string, bench?: string) {
  const type = (label: string, value: string, inside: HTMLElement = dialog) =>
    fireEvent.change(within(inside).getByLabelText(label), { target: { value } });
  type("Savings, in $", "30000");
  type("Costs a month, in $", "5000");
  const a = within(dialog).getByRole("group", { name: "Offer A" });
  const b = within(dialog).getByRole("group", { name: "Offer B" });
  type("Pay", "65", a);
  type("Pay", "75", b);
  type("Pay starts in (months)", wait, b);
  if (bench) type("Bench weeks a year", bench);
  fireEvent.click(within(dialog).getByRole("button", { name: "Compare" }));
}

describe("Take now or wait", () => {
  it("g6_shows_runway_totals_and_when_waiting_draws_level_with_4_bench_weeks", async () => {
    const sent = answer();
    const dialog = openDialog();
    fill(dialog, "2");

    expect(
      await within(dialog).findByText(
        "With $30,000 saved and $5,000 spent a month, you have 6 months.",
      ),
    ).toBeTruthy();
    const a = within(dialog).getByRole("region", { name: "Offer A" });
    const b = within(dialog).getByRole("region", { name: "Offer B" });
    expect(a.textContent).toContain("$65/hr C2C");
    expect(a.textContent).toContain("about $101,780 a year");
    expect(a.textContent).toContain("Adds about $101,780 over 12 months.");
    expect(b.textContent).toContain("Pay starts in 2 months");
    // $117,877 × 10 ÷ 12 = $98,230.83
    expect(b.textContent).toContain("Adds about $98,231 over 12 months.");
    expect(b.textContent).toContain("Savings used before pay starts: $10,000 ($20,000 left)");
    expect(within(dialog).getByText(/Offer A brings about \$3,549 more/)).toBeTruthy();
    // 117,877 × 2 ÷ (117,877 − 101,780) = 14.6, so by the end of month 15.
    expect(within(dialog).getByText(/Offer B draws level by month 15/)).toBeTruthy();
    expect(within(dialog).getByText(/assumes 4 unpaid bench weeks a year/)).toBeTruthy();
    expect(within(dialog).getByText(/not tax advice/i)).toBeTruthy();
    expect(sent).toEqual([
      { amount: "65", from_tax_type: "c2c", assumptions: {} },
      { amount: "75", from_tax_type: "c2c", assumptions: {} },
    ]);
  });

  it("g6_no_bench_weeks_uses_the_converters_0_week_values", async () => {
    answer();
    const dialog = openDialog();
    fill(dialog, "2", "0");
    const b = await within(dialog).findByRole("region", { name: "Offer B" });
    // $128,953 × 10 ÷ 12 = $107,460.83; Offer A brings $111,379 − $107,461 = $3,918 more.
    expect(b.textContent).toContain("Adds about $107,461 over 12 months.");
    expect(within(dialog).getByText(/Offer A brings about \$3,918 more/)).toBeTruthy();
    expect(within(dialog).getByText(/assumes 0 unpaid bench weeks a year/)).toBeTruthy();
  });

  it("g6_warns_when_savings_run_out_before_the_pay_starts", async () => {
    answer();
    const dialog = openDialog();
    fill(dialog, "7");
    const b = await within(dialog).findByRole("region", { name: "Offer B" });
    expect(b.textContent).toContain("Your savings run out after 6 months, before this pay starts.");
  });

  it("g6_asks_for_missing_numbers_before_sending_anything", async () => {
    const sent = answer();
    const dialog = openDialog();
    fireEvent.click(within(dialog).getByRole("button", { name: "Compare" }));
    expect((await within(dialog).findByRole("alert")).textContent).toBe(
      "Enter your savings: $0 or more.",
    );
    expect(sent).toEqual([]);
  });
});
