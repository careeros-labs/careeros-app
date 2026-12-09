import type { RateConvertIn, RateConvertOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { RATE_CONVERSION, networkApi } from "../mocks/network";
import { renderScreens, server } from "../mocks/test-server";
import { ComparePay } from "./compare-pay";

function answer(body: RateConvertOut) {
  const sent: RateConvertIn[] = [];
  server.use(
    http.post("/api/v1/rates/convert", async ({ request }) => {
      sent.push((await request.json()) as RateConvertIn);
      return HttpResponse.json(body);
    }),
  );
  return sent;
}

function openDialog(initial?: { amount: string; from: RateConvertIn["from_tax_type"] }) {
  renderScreens({ "/": () => <ComparePay initial={initial} /> }, "/");
  fireEvent.click(screen.getByRole("button", { name: "Compare pay" }));
  return screen.getByRole("dialog", { name: "Compare pay" });
}

describe("Compare pay", () => {
  it("shows the 0, 4 and 8 bench-week cases, a missing amount's note, the labelled assumptions and Not tax advice", async () => {
    const lastCase = RATE_CONVERSION.cases[2];
    const sent = answer({
      ...RATE_CONVERSION,
      cases: [
        ...RATE_CONVERSION.cases.slice(0, 2),
        {
          ...lastCase!,
          equivalents: [
            {
              tax_type: "w2",
              amount: null,
              period: "hour",
              note: "Worth less than nothing after costs.",
            },
          ],
        },
      ],
    });
    const dialog = openDialog({ amount: "70", from: "c2c" });

    const table = await within(dialog).findByRole("table");
    const rows = within(table).getAllByRole("row");
    expect(rows.map((r) => r.firstElementChild?.textContent)).toEqual([
      "Bench weeks",
      "0",
      "4",
      "8",
    ]);
    expect(within(rows[1]!).getByText("$59/hr")).toBeTruthy();
    expect(within(rows[1]!).getByText("$118,000/yr")).toBeTruthy();
    expect(within(rows[3]!).getByText("Worth less than nothing after costs.")).toBeTruthy();
    expect(sent).toEqual([{ amount: "70", from_tax_type: "c2c", assumptions: {} }]);

    expect(within(dialog).getByText(/unpaid weeks between two contracts/)).toBeTruthy();
    expect(within(dialog).getAllByText(/not tax advice/i).length).toBeGreaterThan(0);
    const facts = within(dialog).getByRole("list", { name: "What this is based on" });
    expect(within(facts).getByText(/Paid holidays a year: 8/).textContent).toContain("Fact");
    expect(within(facts).getByText(/Hours a week: 40/).textContent).toContain("Guess");
    expect(within(facts).getAllByRole("link", { name: "Source" })[0]?.getAttribute("href")).toBe(
      "https://www.bls.gov/opub/ted/2018/holidays.htm",
    );
  });

  it("sends an edited assumption, and shows a 422 on hours next to hours per week", async () => {
    const fake = networkApi();
    server.use(...fake.handlers);
    const dialog = openDialog();
    fireEvent.change(within(dialog).getByLabelText("Amount"), { target: { value: "120000" } });
    fireEvent.change(within(dialog).getByLabelText("Pay type"), { target: { value: "salary" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Compare" }));
    expect(await within(dialog).findByRole("table")).toBeTruthy();

    const hours = within(dialog).getByLabelText("Hours a week");
    fireEvent.change(hours, { target: { value: "5" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Compare" }));

    await waitFor(() => expect(hours.getAttribute("aria-invalid")).toBe("true"));
    const error = document.getElementById(hours.getAttribute("aria-describedby") ?? "");
    expect(error?.textContent).toBe(
      "Hours a year after days off and 8 bench weeks must be at least 200.",
    );
  });

  it("asks for an amount before sending anything", async () => {
    const sent = answer(RATE_CONVERSION);
    const dialog = openDialog();
    fireEvent.click(within(dialog).getByRole("button", { name: "Compare" }));
    expect(await within(dialog).findByText("Enter an amount above 0.")).toBeTruthy();
    expect(sent).toEqual([]);
  });
});
