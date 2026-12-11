import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { PREPARED, SETTINGS, autopilotApi } from "../../mocks/autopilot";
import { renderScreens, server } from "../../mocks/test-server";
import Autopilot from "../../routes/autopilot";

function open(path = "/autopilot?tab=runs") {
  return renderScreens({ "/autopilot": Autopilot }, path);
}

function tab(name: RegExp) {
  return screen.getByRole("button", { name });
}

describe("Autopilot runs", () => {
  it("explains Careful mode, starts off, and shows every tab with a count", async () => {
    server.use(...autopilotApi().handlers);
    open();

    expect(
      await screen.findByText(/Careful mode: nothing is sent without your click/),
    ).toBeTruthy();
    expect(screen.getByRole<HTMLInputElement>("radio", { name: /^Off/ }).checked).toBe(true);
    expect(
      screen.getByRole<HTMLInputElement>("spinbutton", { name: /^New jobs a day/ }).value,
    ).toBe("5");
    expect(screen.getByText("Only Submitted means the employer got it.")).toBeTruthy();
    for (const name of ["Queued", "Needs you", "Ready for you", "Submitted", "Failed", "Skipped"])
      expect(await screen.findByRole("button", { name: new RegExp(`^${name} 0$`) })).toBeTruthy();
    expect(await screen.findByText(/Nothing needs you/)).toBeTruthy();
  });

  it("saves Careful mode, prepares today's list and sorts the runs into tabs", async () => {
    const api = autopilotApi();
    server.use(...api.handlers);
    const sent = (path: string) => api.sent.filter((s) => s.path === path);
    open();

    fireEvent.click(await screen.findByRole("radio", { name: /^Careful/ }));
    fireEvent.click(screen.getByRole("checkbox", { name: "C2C" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Jobs a vendor sent" }));
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    expect(await screen.findByText("Settings saved.")).toBeTruthy();
    expect(sent("/api/v1/autopilot/settings")[0]?.body).toMatchObject({
      mode: "careful",
      daily_cap: 5,
      tax_terms: ["c2c"],
      review_direct: true,
      review_vendor_submitted: false,
      review_auto_prepared: true,
    });

    fireEvent.click(screen.getByRole("button", { name: "Prepare today's list" }));
    expect(
      await screen.findByText("Prepared 2 jobs for you. Skipped 1 for your safety."),
    ).toBeTruthy();
    expect(sent("/api/v1/autopilot/runs/prepare")[0]?.headers.get("Idempotency-Key")).toMatch(
      /^[0-9a-f-]{36}$/,
    );
    expect(await screen.findByRole("button", { name: /^Needs you 1$/ })).toBeTruthy();
    expect(tab(/^Ready for you 1$/)).toBeTruthy();
    expect(tab(/^Skipped 1$/)).toBeTruthy();
    expect(screen.getByText(/security clearance/)).toBeTruthy();

    fireEvent.click(tab(/^Skipped 1$/));
    expect(await screen.findByText(/possible scam/)).toBeTruthy();
    expect(screen.getByLabelText("Address").textContent).toBe("/autopilot?tab=runs&state=skipped");
    // A closed run has no buttons to change it.
    expect(screen.queryByRole("button", { name: /I applied/ })).toBeNull();
  });

  it("marks a run submitted only on the user's click, with the loaded version", async () => {
    const api = autopilotApi({ settings: { ...SETTINGS, mode: "careful" }, runs: PREPARED });
    server.use(...api.handlers);
    const sent = api.sent;
    open("/autopilot?tab=runs&state=ready_for_you");

    const row = await screen.findByRole("listitem", { name: /Java Developer/ });
    expect(
      within(row)
        .getByRole("link", { name: /Open to apply myself/ })
        .getAttribute("href"),
    ).toBe("https://jobs.example.com/java/apply");
    fireEvent.click(within(row).getByRole("button", { name: "I applied to Java Developer" }));
    expect(await screen.findByRole("button", { name: /^Submitted 1$/ })).toBeTruthy();
    expect(sent[0]?.body).toEqual({ state: "submitted" });
    expect(sent[0]?.headers.get("If-Match")).toBe('"1"');
  });

  it("co_ux_16_shows a run's six fields: what, why, source, how sure, if ignored, undo", async () => {
    const api = autopilotApi({ settings: { ...SETTINGS, mode: "careful" }, runs: PREPARED });
    server.use(...api.handlers);
    open("/autopilot?tab=runs&state=ready_for_you");

    const row = await screen.findByRole("listitem", { name: /Java Developer/ });
    const field = (name: string) => within(row).getByText(name).nextElementSibling?.textContent;
    expect(
      within(row).getByRole("heading", { name: "Ready for you to apply: Java Developer" }),
    ).toBeTruthy();
    expect(field("Why:")).toBeTruthy();
    expect(field("Source:")).toContain("Open the job");
    // RunOut has no confidence yet, so it says so rather than guess.
    expect(field("How sure:")).toBe("not stated");
    expect(field("If you do nothing:")).toBe(
      "Nothing is sent: CareerOS never applies for you. It stays here until you apply or skip it.",
    );
    // "I applied" stays; a skip can be put back (#289), so the card says both before you choose.
    expect(field("Undo:")).toBe(
      "Cannot undo: marking it applied stays; a skip you can undo later.",
    );
  });

  it("co_ux_16_a_skip_that_cannot_be_undone_never_says_you_did_it", async () => {
    const api = autopilotApi({ settings: { ...SETTINGS, mode: "careful" }, runs: PREPARED });
    server.use(...api.handlers);
    open("/autopilot?tab=runs&state=skipped");

    const row = await screen.findByRole("listitem", { name: /Easy Remote Assistant/ });
    expect(
      within(row).getByRole("heading", { name: "Skipped: Easy Remote Assistant" }),
    ).toBeTruthy();
    expect(within(row).getByText("Undo:").nextElementSibling?.textContent).toBe(
      "Cannot undo: this skip cannot be put back; the reason is above.",
    );
    expect(within(row).queryByRole("button", { name: /Undo skip/ })).toBeNull();
  });

  it("skips a run with the user's reason", async () => {
    const api = autopilotApi({ settings: { ...SETTINGS, mode: "careful" }, runs: PREPARED });
    server.use(...api.handlers);
    const sent = api.sent;
    open("/autopilot?tab=runs&state=needs_you");

    const row = await screen.findByRole("listitem", { name: /Data Engineer/ });
    fireEvent.click(within(row).getByRole("button", { name: "Skip Data Engineer" }));
    fireEvent.change(within(row).getByRole("textbox", { name: "Why skip? (optional)" }), {
      target: { value: "Pay too low" },
    });
    fireEvent.click(within(row).getByRole("button", { name: "Skip this job" }));
    expect(await screen.findByRole("button", { name: /^Skipped 2$/ })).toBeTruthy();
    expect(sent[0]?.body).toEqual({ state: "skipped", reason: "Pay too low" });
  });

  it("shows the pause banner and resumes on a click", async () => {
    const paused = {
      ...SETTINGS,
      mode: "careful" as const,
      pause_until: "2999-01-01",
      paused: true,
    };
    const api = autopilotApi({ settings: paused });
    server.use(...api.handlers);
    const sent = api.sent;
    open();

    const banner = await screen.findByRole("status", { name: "Autopilot is paused" });
    expect(banner.textContent).toContain("Paused until");
    fireEvent.click(within(banner).getByRole("button", { name: "Resume now" }));
    expect(await screen.findByRole("button", { name: "Pause for 7 days" })).toBeTruthy();
    expect(sent[0]?.body).toEqual({ until: null });
  });

  it("pauses until the same day as the top-bar pill (today + 6)", async () => {
    const api = autopilotApi({ settings: { ...SETTINGS, mode: "careful" as const } });
    server.use(...api.handlers);
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Pause for 7 days" }));
    await screen.findByRole("status", { name: "Autopilot is paused" });
    const d = new Date();
    d.setDate(d.getDate() + 6);
    expect(api.sent[0]?.body).toEqual({ until: d.toLocaleDateString("en-CA") });
  });

  it("after 14 quiet days, points to the card's 'still looking?' answer", async () => {
    const api = autopilotApi({ settings: { ...SETTINGS, still_looking_due: true } });
    server.use(...api.handlers);
    open();

    const banner = await screen.findByRole("status", { name: "Autopilot waits for your answer" });
    expect(banner.textContent).toContain("nothing new is prepared");
    expect(
      within(banner)
        .getByRole("link", { name: 'Answer "Still looking?" to restart' })
        .getAttribute("href"),
    ).toBe("/me#submit-card");
  });

  it("says plainly when the runs cannot load, with a retry", async () => {
    server.use(
      http.get("/api/v1/autopilot/runs", () =>
        HttpResponse.json({ error: { code: "x", message: "" } }, { status: 500 }),
      ),
      ...autopilotApi().handlers,
    );
    open();

    expect(await screen.findByText(/Your runs could not be loaded/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("links to the settings when autopilot is off", async () => {
    server.use(...autopilotApi().handlers);
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Prepare today's list" }));
    const link = await screen.findByRole("link", { name: "Go to the autopilot settings" });
    expect(link.getAttribute("href")).toBe("#autopilot-settings-heading");
  });

  it("walks the demo: review what was prepared, skip, then undo", async () => {
    const api = autopilotApi({ settings: { ...SETTINGS, mode: "careful" }, runs: PREPARED });
    server.use(...api.handlers);
    open("/autopilot?tab=runs&state=ready_for_you");
    const row = await screen.findByRole("listitem", { name: /Java Developer/ });
    fireEvent.click(within(row).getByRole("button", { name: "Review what we prepared" }));
    expect(await within(row).findByText("If you do nothing, we will not apply.")).toBeTruthy();
    const confirm = within(row).getByRole("link", {
      name: "Confirm your work status is still true",
    });
    expect(confirm.getAttribute("href")).toBe("/#legal-reconfirm");
    fireEvent.click(within(row).getByRole("button", { name: "Skip Java Developer" }));
    fireEvent.click(within(row).getByRole("button", { name: "Skip this job" }));
    fireEvent.click(await screen.findByRole("button", { name: /^Skipped 2$/ }));
    const skipped = await screen.findByRole("listitem", { name: /Java Developer/ });
    // CO-UX-16: a skip of yours can be undone, and the card's Undo field says so, with its button.
    expect(within(skipped).getByText("Undo:").nextElementSibling?.textContent).toBe(
      "you can undo this",
    );
    expect(within(skipped).getAllByRole("button", { name: /Undo skip/ })).toHaveLength(1);
    fireEvent.click(within(skipped).getByRole("button", { name: /Undo skip/ }));
    expect(await screen.findByRole("button", { name: /^Skipped 1$/ })).toBeTruthy();
  });

  it("offers each task only the levels it may pick today and saves a choice", async () => {
    const api = autopilotApi();
    server.use(...api.handlers);
    open();

    const pick = await screen.findByRole<HTMLSelectElement>("combobox", {
      name: /Pick jobs to apply to/,
    });
    expect([...pick.options].map((o) => o.text)).toEqual(["L0", "L1"]);
    const cold = screen.getByRole<HTMLSelectElement>("combobox", { name: /Write to a new person/ });
    expect(cold.options.length).toBe(2);
    expect(
      screen.getByRole<HTMLSelectElement>("combobox", { name: /Apply on other sites/ }).options
        .length,
    ).toBe(1);

    fireEvent.change(pick, { target: { value: "0" } });
    await screen.findByText(/Suggest: you do it/);
    expect(api.sent.filter((s) => s.path === "/api/v1/autopilot/levels/pick")[0]?.body).toEqual({
      level: 0,
    });
  });
});
