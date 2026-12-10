import type { SkillReturnOut } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { SkillReturn } from "./skill-return";

const FEW: SkillReturnOut = {
  skill: "Databricks",
  days: 60,
  looked_at: 120,
  capped: false,
  already_proven: false,
  listed: false,
  more: 23,
  examples: ["Data Engineer", "Analytics Engineer"],
  with_pay: 12,
  hourly: 9,
  by_term: [{ tax_term: "c2c", hourly: 9, median_hourly: null, your_floor: null }],
  unstated: 0,
};

function answer(body: SkillReturnOut | { status: number }) {
  const asked: string[] = [];
  const briefs: unknown[] = [];
  server.use(
    http.get("/api/v1/insights/skill-return", ({ request }) => {
      asked.push(new URL(request.url).searchParams.get("skill") ?? "");
      if ("status" in body) {
        return HttpResponse.json(
          { error: { code: "validation_failed", message: "Not a known skill." } },
          { status: body.status },
        );
      }
      return HttpResponse.json(body);
    }),
    http.post("/api/v1/projects/briefs", async ({ request }) => {
      briefs.push(await request.json());
      return HttpResponse.json({}, { status: 201 });
    }),
  );
  return { asked, briefs };
}

function open() {
  renderScreens({ "/": SkillReturn }, "/");
  return screen.findByRole("region", { name: "Is learning a skill worth it?" });
}

async function ask(skill: string, panel?: HTMLElement) {
  panel ??= await open();
  fireEvent.change(within(panel).getByLabelText("Skill"), { target: { value: skill } });
  fireEvent.click(within(panel).getByRole("button", { name: "Check" }));
  return panel;
}

describe("Is learning a skill worth it?", () => {
  it("asks nothing until a skill is sent, then shows counts only under 30 rates", async () => {
    const { asked } = answer(FEW);
    const shown = await open();
    expect(asked).toEqual([]);
    const panel = await ask("databricks", shown);

    expect(
      await within(panel).findByText(
        "With a proven Databricks story, 23 more of the jobs we saw in the last 60 days would score Good or better by our fit scoring.",
      ),
    ).toBeTruthy();
    expect(within(panel).getByText("12 of the 23 state pay.")).toBeTruthy();
    expect(
      within(panel).getByText("C2C: 9 jobs state an hourly rate (too few for a typical rate)."),
    ).toBeTruthy();
    expect(within(panel).queryByText(/typical \$|%/)).toBeNull();
    expect(within(panel).getByText(/not a promise of interviews or pay/)).toBeTruthy();
    expect(asked).toEqual(["databricks"]);
  });

  it("keeps each tax term apart: its own count, typical rate from 30, and your floor for it", async () => {
    const floor = (tax_term: "c2c" | "w2", amount: string) => ({
      tax_term,
      amount,
      currency: "USD",
      period: "hour" as const,
    });
    answer({
      ...FEW,
      more: 46,
      with_pay: 45,
      hourly: 44,
      by_term: [
        {
          tax_term: "c2c",
          hourly: 34,
          median_hourly: { amount: "78.00", currency: "USD", period: "hour" },
          your_floor: floor("c2c", "70"),
        },
        { tax_term: "w2", hourly: 9, median_hourly: null, your_floor: floor("w2", "60") },
      ],
      unstated: 1,
    });
    const panel = await ask("Databricks");

    const lines = (await within(panel).findAllByRole("listitem")).map((li) => li.textContent);
    expect(lines).toEqual([
      "C2C: 34 jobs state an hourly rate; typical $78/hr; your C2C floor $70/hr.",
      "W2: 9 jobs state an hourly rate (too few for a typical rate); your W2 floor $60/hr.",
      "1 job states an hourly rate but no tax term.",
    ]);
  });

  it("names the 200 closest jobs when the list reached its limit", async () => {
    answer({ ...FEW, looked_at: 200, capped: true });
    const panel = await ask("Databricks");
    expect(
      await within(panel).findByText(
        "With a proven Databricks story, 23 more of the 200 jobs closest to your titles from the last 60 days would score Good or better by our fit scoring.",
      ),
    ).toBeTruthy();
  });

  it("says plainly when only 1 job would change, or when a story already proves it", async () => {
    answer({ ...FEW, more: 1, with_pay: 0, hourly: 0, examples: ["Data Engineer"] });
    const panel = await ask("Databricks");
    expect(
      await within(panel).findByText(
        "Only 1 of the jobs we saw in the last 60 days would score Good or better with a proven Databricks story.",
      ),
    ).toBeTruthy();
    expect(within(panel).getByText("It states no pay.")).toBeTruthy();
  });

  it("offers no project when a proven story exists", async () => {
    answer({ ...FEW, already_proven: true, more: 0, examples: [], with_pay: 0, hourly: 0 });
    const panel = await ask("Databricks");
    expect(
      await within(panel).findByText(
        "You already have a proven Databricks story, so your fit counts it.",
      ),
    ).toBeTruthy();
    expect(within(panel).queryByRole("button", { name: "Start a practice project" })).toBeNull();
  });

  it("starts a practice project only on click, with the existing briefs endpoint", async () => {
    const { briefs } = answer(FEW);
    const panel = await ask("databricks");
    const start = await within(panel).findByRole("button", { name: "Start a practice project" });
    expect(briefs).toEqual([]);
    fireEvent.click(start);

    expect(
      await within(panel).findByText(/Planned a practice project for Databricks/),
    ).toBeTruthy();
    expect(briefs).toEqual([{ skill: "Databricks" }]);
  });

  it("explains a skill outside the skills list", async () => {
    answer({ status: 422 });
    const panel = await ask("Basket weaving");
    expect((await within(panel).findByRole("alert")).textContent).toContain(
      "not in our skills list",
    );
  });
});
