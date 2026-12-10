import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it, onTestFinished, vi } from "vitest";

import { applicationPage, makeApplication } from "../../mocks/applications";
import { makeRound, roundsApi } from "../../mocks/rounds";
import { renderScreens, server } from "../../mocks/test-server";
import { ApplicationsPage } from "./applications-page";

const application = makeApplication({ stage: "interview" });
const DAY = 86_400_000;
const inDays = (days: number) => new Date(Date.now() + days * DAY).toISOString();

/** The application list plus an in-memory rounds API holding `rounds`. */
function api(...rounds: ReturnType<typeof makeRound>[]) {
  server.use(
    http.get("/api/v1/applications", () => HttpResponse.json(applicationPage([application]))),
  );
  const fake = roundsApi((id) => (id === application.id ? application.job : undefined));
  fake.rounds.push(...rounds);
  server.use(...fake.handlers);
  return fake;
}

async function openRounds() {
  renderScreens({ "/applications": ApplicationsPage }, "/applications?view=table");
  fireEvent.click(await screen.findByRole("button", { name: "Rounds for Senior Data Engineer" }));
  return screen.findByRole("region", { name: "Rounds for Senior Data Engineer" });
}

function fill(scope: HTMLElement, label: string, value: string) {
  fireEvent.change(within(scope).getByLabelText(label), { target: { value } });
}

describe("Interview rounds on an application", () => {
  it("adds a round; a double click on Save sends it once", async () => {
    const fake = api();
    const panel = await openRounds();
    expect(await within(panel).findByText("No rounds yet.")).toBeTruthy();

    fireEvent.click(within(panel).getByRole("button", { name: "Add a round" }));
    const form = within(panel).getByRole("form", { name: "New round" });
    fill(form, "Round type", "vendor_screen");
    fill(form, "Format", "phone");
    fill(form, "Starts (your time)", "2027-03-16T10:00");
    fill(form, "With whom", "Sam");
    const save = within(form).getByRole("button", { name: "Save round" });
    fireEvent.click(save);
    fireEvent.click(save);

    expect(await within(panel).findByText("Vendor screen · Phone · Pending")).toBeTruthy();
    expect(fake.created).toHaveLength(1);
    expect(fake.created[0]).toMatchObject({
      round_type: "vendor_screen",
      starts_at: new Date("2027-03-16T10:00").toISOString(),
      with_whom: "Sam",
    });
  });

  it("says what is missing and sends nothing", async () => {
    const fake = api();
    const panel = await openRounds();
    fireEvent.click(await within(panel).findByRole("button", { name: "Add a round" }));
    const form = within(panel).getByRole("form", { name: "New round" });

    fireEvent.click(within(form).getByRole("button", { name: "Save round" }));

    expect(within(form).getByText("Choose the round type.")).toBeTruthy();
    expect(within(form).getByText("Pick the start date and time.")).toBeTruthy();
    expect(within(form).getByLabelText("Round type").getAttribute("aria-invalid")).toBe("true");
    expect(fake.created).toHaveLength(0);
  });

  it("locks the result until the round has started", async () => {
    api(
      makeRound({ id: "r-future", starts_at: inDays(2), ends_at: null }),
      makeRound({ id: "r-past", round_type: "hr_final", starts_at: inDays(-2), ends_at: null }),
    );
    const panel = await openRounds();

    fireEvent.click(await within(panel).findByRole("button", { name: /^Edit Client technical/ }));
    let form = within(panel).getByRole("form", { name: "Edit round" });
    expect(within(form).getByLabelText<HTMLSelectElement>("Result").disabled).toBe(true);
    expect(within(form).getByText("You can set the result after the round starts.")).toBeTruthy();
    fireEvent.click(within(form).getByRole("button", { name: "Cancel" }));

    fireEvent.click(within(panel).getByRole("button", { name: /^Edit HR final/ }));
    form = within(panel).getByRole("form", { name: "Edit round" });
    fill(form, "Result", "passed");
    fireEvent.click(within(form).getByRole("button", { name: "Save round" }));
    expect(await within(panel).findByText("HR final · Video · Passed")).toBeTruthy();
  });

  it("sends the loaded version and says so when the round changed elsewhere", async () => {
    // No end: the default end (16 Mar 2027) would come before a start 2 days from now.
    const fake = api(makeRound({ starts_at: inDays(2), ends_at: null, version: 4 }));
    const sent: (string | null)[] = [];
    server.use(
      http.patch("/api/v1/rounds/:id", ({ request }) => {
        sent.push(request.headers.get("If-Match"));
        return HttpResponse.json({ error: { code: "conflict", message: "" } }, { status: 409 });
      }),
    );
    const panel = await openRounds();

    fireEvent.click(await within(panel).findByRole("button", { name: /^Edit Client technical/ }));
    const form = within(panel).getByRole("form", { name: "Edit round" });
    fill(form, "With whom", "Priya");
    fireEvent.click(within(form).getByRole("button", { name: "Save round" }));

    expect(
      await within(form).findByText(
        "This changed in another tab or device. Reload to see the latest.",
      ),
    ).toBeTruthy();
    expect(sent).toEqual(['"4"']);
    expect(fake.rounds[0]?.with_whom).toBe("Lina");
  });

  it("warns about rounds whose times overlap, and saves them anyway", async () => {
    // The rounds are on 16 Mar 2027; the clock stands before them so the warnings still show.
    vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
    vi.setSystemTime(new Date("2027-01-01T12:00:00Z"));
    onTestFinished(() => {
      vi.useRealTimers();
    });
    api(
      makeRound({ id: "r-a", starts_at: "2027-03-16T15:00:00Z", ends_at: "2027-03-16T16:00:00Z" }),
      makeRound({ id: "r-b", round_type: "hr_final", starts_at: "2027-03-16T15:30:00Z" }),
      makeRound({
        id: "r-c",
        round_type: "client_panel",
        starts_at: "2027-03-16T16:30:00Z",
        ends_at: null,
      }),
    );
    const panel = await openRounds();

    const warnings = await within(panel).findAllByText(/^Clashes with/);
    expect(warnings).toHaveLength(2);
    expect(warnings[0]?.textContent).toMatch(
      /^Clashes with HR final · Acme Analytics at .+\. Move one of them\.$/,
    );
    expect(warnings[1]?.textContent).toMatch(/^Clashes with Client technical · Acme Analytics/);
  });

  it("deletes a round after the user confirms", async () => {
    const fake = api(makeRound({ starts_at: inDays(2) }));
    const asked: string[] = [];
    Object.assign(window, { confirm: (text: string) => asked.push(text) > 0 });
    const panel = await openRounds();

    fireEvent.click(await within(panel).findByRole("button", { name: /^Delete Client technical/ }));

    expect(await within(panel).findByText("No rounds yet.")).toBeTruthy();
    expect(fake.rounds).toHaveLength(0);
    expect(asked[0]).toMatch(/^Delete the Client technical on .+ round\?$/);
  });
});

describe("Interviews tab", () => {
  it("lists upcoming rounds soonest first with the job, and past rounds under Earlier", async () => {
    api(
      makeRound({ id: "r-2", round_type: "client_panel", starts_at: inDays(5), ends_at: null }),
      makeRound({ id: "r-1", round_type: "vendor_screen", starts_at: inDays(1), ends_at: null }),
      makeRound({ id: "r-0", round_type: "prime_screen", starts_at: inDays(-3), ends_at: null }),
    );
    renderScreens({ "/applications": ApplicationsPage }, "/applications?tab=interviews");

    const upcoming = await screen.findByRole("region", { name: "Upcoming interviews" });
    await waitFor(() => expect(within(upcoming).getAllByRole("listitem")).toHaveLength(2));
    const items = within(upcoming).getAllByRole("listitem");
    expect(items[0]?.textContent).toContain("Vendor screen");
    expect(items[1]?.textContent).toContain("Client panel");
    expect(items[0]?.textContent).toContain("Acme Analytics");
    expect(items[0]?.textContent).toContain("Remote");
    expect(within(items[0]!).getByRole("link", { name: "Senior Data Engineer" })).toBeTruthy();
    const ics = within(items[0]!).getByRole("link", { name: "Add to calendar (.ics)" });
    expect(ics.getAttribute("href")).toBe("/api/v1/rounds/r-1/calendar.ics");
    expect(within(items[0]!).queryByRole("link", { name: "Download .ics" })).toBeNull();
    expect(within(items[0]!).getByRole("link", { name: "Join the meeting" })).toBeTruthy();

    const earlier = await screen.findByRole("region", { name: "Earlier" });
    expect(await within(earlier).findByText(/Prime vendor screen/)).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("says what to do when there are no interviews", async () => {
    api();
    renderScreens({ "/applications": ApplicationsPage }, "/applications?tab=interviews");
    expect(
      await screen.findByText(
        "No interviews coming up. Add a round from an application's Rounds button.",
      ),
    ).toBeTruthy();
  });
});
