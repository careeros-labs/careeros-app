import type { SignalOutcomesOut } from "@careeros/api-client";
import { screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { SignalOutcomes } from "./signal-outcomes";

function rate(n: number, of: number, text = `${n} of ${of}`) {
  return {
    numerator: n,
    denominator: of,
    rate: null,
    wilson_low: null,
    wilson_high: null,
    enough_data: false,
    maturity: "still_open" as const,
    text,
  };
}

const ANSWER: SignalOutcomesOut = {
  days: 30,
  applications: 3,
  signals: [
    {
      signal: "fit",
      title: "Fit",
      groups: [
        {
          value: "excellent",
          label: "Excellent fit",
          sent: 2,
          reply: rate(1, 2),
          interview: rate(1, 2),
          offer: rate(0, 2),
        },
      ],
    },
    { signal: "sponsorship", title: "Sponsorship in the posting", groups: [] },
    { signal: "poster", title: "Who posted it", groups: [] },
  ],
  note: "Fit is scored with your profile as it is now, not as it was when you applied.",
};

function answer() {
  const asked: string[] = [];
  server.use(
    http.get("/api/v1/insights/signals", ({ request }) => {
      asked.push(new URL(request.url).searchParams.get("days") ?? "");
      return HttpResponse.json(ANSWER);
    }),
  );
  return asked;
}

describe("Signal outcomes", () => {
  it("shows what followed each signal, for the page's period, with the honest note", async () => {
    const asked = answer();
    renderScreens({ "/": () => <SignalOutcomes days={30} /> }, "/");

    const table = await screen.findByRole("table", { name: "Fit" });
    const row = within(table).getByRole("row", { name: /Excellent fit/ });
    expect(row.textContent).toContain("2");
    expect(row.textContent).toContain("1 of 2");
    expect(screen.getByText(/as it is now/)).toBeTruthy();
    expect(screen.queryByRole("table", { name: "Who posted it" })).toBeNull();
    await waitFor(() => expect(asked).toEqual(["30"]));
  });
});
