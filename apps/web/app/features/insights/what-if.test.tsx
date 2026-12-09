import type { WhatIfOut } from "@careeros/api-client";
import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { WhatIf } from "./what-if";

function answer(body: WhatIfOut) {
  const asked: string[] = [];
  server.use(
    http.get("/api/v1/insights/what-if", ({ request }) => {
      asked.push(request.method);
      return HttpResponse.json(body);
    }),
  );
  return asked;
}

function open() {
  return renderScreens({ "/": WhatIf }, "/");
}

describe("What if", () => {
  it("shows how many more good matches each looser preference would bring, with examples", async () => {
    const asked = answer({
      days: 7,
      matches: 3,
      changes: [
        {
          key: "any_job_type",
          text: "If any job type were fine",
          more: 2,
          examples: ["Data Engineer", "Platform Engineer"],
        },
        { key: "any_level", text: "If any level were fine", more: 0, examples: [] },
      ],
    });
    open();

    const panel = await screen.findByRole("region", { name: "What if you widened your search?" });
    expect(
      await within(panel).findByText("3 jobs from the last 7 days fit you well now."),
    ).toBeTruthy();
    const items = within(panel).getAllByRole("listitem");
    expect(items[0]?.textContent).toContain("If any job type were fine: 2 more");
    expect(items[0]?.textContent).toContain("Data Engineer");
    expect(items[1]?.textContent).toContain("If any level were fine: no more");
    const link = within(panel).getByRole("link", { name: "Change your preferences" });
    expect(link.getAttribute("href")).toBe("/me");
    expect(within(panel).getByText(/Nothing changes until you save/)).toBeTruthy();
    expect(asked).toEqual(["GET"]);
  });

  it("says plainly when there is nothing to widen", async () => {
    answer({ days: 7, matches: 0, changes: [] });
    open();

    const panel = await screen.findByRole("region", { name: "What if you widened your search?" });
    expect(await within(panel).findByText(/Nothing to widen yet/)).toBeTruthy();
  });
});
