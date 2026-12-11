import { fireEvent, screen, within } from "@testing-library/react";
import { http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { makeContract, moneyApi } from "../../mocks/money";
import { renderScreens, server } from "../../mocks/test-server";
import { ContractPage } from "../../mocks/money-pages";

const inDays = (days: number) => new Date(Date.now() + days * 864e5).toISOString().slice(0, 10);

function openTab(endsIn: number, status: "active" | "ended" = "active") {
  const asked: string[] = [];
  const fake = moneyApi([], [makeContract({ end_date: inDays(endsIn), status })]);
  server.use(
    http.get("/api/v1/contracts/:id/warm-contacts", ({ params }) => {
      asked.push(String(params.id));
    }),
    ...fake.handlers,
  );
  renderScreens(
    { "/money/contracts/:contractId": ContractPage },
    `/money/contracts/${makeContract().id}`,
  );
  return asked;
}

afterEach(() => vi.unstubAllGlobals());

describe("Line up your next contract", () => {
  it("lists people to contact 5 weeks before the end and copies the note", async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>(() => Promise.resolve());
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    openTab(35);
    const box = await screen.findByRole("region", { name: "Line up your next contract" });
    expect(
      within(box).getByText(/Line up your next contract: ends in 5 weeks\. People to contact:/),
    ).toBeTruthy();
    const people = within(box).getAllByRole("listitem");
    expect(people.map((p) => p.textContent)).toEqual([
      "Arjun Staffing: Your vendor on this contract at Example Bank · last contact 20 Jan 2027",
      "Lakeside Talent: RTR signed 3 Mar 2026 for Example Air · last contact 3 Mar 2026",
      "Careful: Example Bank: Your client on this contract. Check your vendor agreement's" +
        " non-solicitation clause before contacting them directly. · last contact 20 Jan 2027",
    ]);
    fireEvent.click(within(box).getByRole("button", { name: "Copy a short note" }));
    expect(await within(box).findByText(/CareerOS sends nothing/)).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith(expect.stringContaining("My current contract ends on"));
  });

  it("before 6 weeks it waits for a click on Show contacts", async () => {
    const asked = openTab(100);
    const show = await screen.findByRole("button", { name: "Show contacts" });
    expect(screen.queryByRole("region", { name: "Line up your next contract" })).toBeNull();
    expect(asked).toEqual([]);
    fireEvent.click(show);
    expect(await screen.findByText(/ends in 14 weeks/)).toBeTruthy();
    expect(asked).toHaveLength(1);
  });

  it("shows nothing for an ended contract", async () => {
    const asked = openTab(35, "ended");
    await screen.findByRole("form", { name: "Extend the contract" }).catch(() => null);
    await screen.findByText("Ended");
    expect(screen.queryByRole("button", { name: "Show contacts" })).toBeNull();
    expect(asked).toEqual([]);
  });
});
