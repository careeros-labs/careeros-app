import type { PreferencesInput } from "@careeros/api-client";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it } from "vitest";

import { autopilotApi } from "../mocks/autopilot";
import { JOBS, searchPage } from "../mocks/jobs";
import { PROFILE } from "../mocks/profile";
import { renderScreens, server } from "../mocks/test-server";
import { EMPTY_PREFERENCES, toDraft } from "../features/profile/preferences";
import Welcome from "./welcome";

let saved: PreferencesInput | undefined;

const ANSWERS = "careeros.welcome-answers";

beforeEach(() => {
  sessionStorage.clear();
  saved = undefined;
  let made = false;
  server.use(
    http.get("/api/v1/profiles", () => HttpResponse.json(made ? [PROFILE] : [])),
    http.post("/api/v1/profiles", () => {
      made = true;
      return HttpResponse.json(PROFILE, { status: 201 });
    }),
    http.put(`/api/v1/profiles/${PROFILE.id}/preferences`, async ({ request }) => {
      saved = (await request.json()) as PreferencesInput;
      return HttpResponse.json(saved);
    }),
    http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () => HttpResponse.json(saved)),
    http.get("/api/v1/resumes", () => HttpResponse.json([])),
    http.get("/api/v1/jobs/search", () => HttpResponse.json(searchPage(JOBS))),
    ...autopilotApi().handlers,
  );
});

function open(path = "/welcome") {
  return renderScreens({ "/welcome": Welcome, "/": () => <h1>Today</h1> }, path);
}

function address() {
  return screen.getByRole("status", { name: "Address" }).textContent;
}

const next = () => fireEvent.click(screen.getByRole("button", { name: "Next" }));

describe("Welcome", () => {
  it("keeps the step in the URL and the answers when going back", async () => {
    open();
    expect(await screen.findByText("Step 1 of 7")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /I look for contracts/ }));
    await waitFor(() => expect(address()).toBe("/welcome?step=2"));
    expect(screen.getByText("Step 2 of 7")).toBeTruthy();
    next();
    await waitFor(() => expect(address()).toBe("/welcome?step=3"));
    const add = screen.getByRole("textbox", { name: "Add a job title" });
    fireEvent.change(add, { target: { value: "Data Engineer" } });
    fireEvent.keyDown(add, { key: "Enter" });
    next();
    await waitFor(() => expect(address()).toBe("/welcome?step=4"));

    fireEvent.click(screen.getByRole("button", { name: "Back" }));

    await waitFor(() => expect(address()).toBe("/welcome?step=3"));
    expect(screen.getByRole("button", { name: "Remove Data Engineer" })).toBeTruthy();
  });

  it("asks a contractor for tax terms and pay floors, a student only for job types", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: /I look for contracts/ }));
    next();
    next();
    next();
    expect(await screen.findByText("Step 5 of 7")).toBeTruthy();
    expect(screen.getByRole("textbox", { name: "C2C lowest pay" })).toBeTruthy();
    expect(screen.getByRole("group", { name: "Tax terms" })).toBeTruthy();

    for (let i = 0; i < 4; i++) fireEvent.click(screen.getByRole("button", { name: "Back" }));
    fireEvent.click(await screen.findByRole("button", { name: /I am a student or new grad/ }));
    next();
    next();
    next();
    expect(await screen.findByText("Step 5 of 7")).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: "C2C lowest pay" })).toBeNull();
    expect(screen.getByRole("button", { name: "Internship" })).toBeTruthy();
  });

  it("starts a contractor with Contract, Contract-to-hire, C2C and W2 ticked, still changeable", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: /I look for contracts/ }));
    next();
    next();
    next();
    await screen.findByText("Step 5 of 7");
    const on = (name: string) => screen.getByRole("button", { name }).getAttribute("aria-pressed");
    for (const name of ["Contract", "Contract-to-hire", "C2C", "W2"]) expect(on(name)).toBe("true");
    expect(on("Full-time")).toBe("false");
    fireEvent.click(screen.getByRole("button", { name: "W2" }));
    expect(on("W2")).toBe("false");
  });

  it("clears the contract starting ticks when the person changes to student", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: /I look for contracts/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Back" }));
    fireEvent.click(await screen.findByRole("button", { name: /I am a student/ }));
    next();
    next();
    next();
    await screen.findByText("Step 5 of 7");
    // A student is not shown contract types; none of them may be ticked behind the scenes.
    fireEvent.click(screen.getByRole("button", { name: "Internship" }));
    next();
    await screen.findByText("Step 6 of 7");
    fireEvent.click(screen.getByRole("button", { name: "Save and see my matches" }));
    await waitFor(() => expect(saved?.employment_types).toEqual(["internship"]));
    expect(saved?.tax_terms ?? []).toEqual([]);
  });

  it("saves the answers after step 6 and shows the first matches", async () => {
    open("/welcome?step=5");
    fireEvent.change(await screen.findByRole("textbox", { name: "C2C lowest pay" }), {
      target: { value: "65" },
    });
    next();
    expect(await screen.findByText("Step 6 of 7")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Resumes" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Save and see my matches" }));

    expect(await screen.findByText("Step 7 of 7")).toBeTruthy();
    expect(saved?.rate_floors).toEqual([
      { tax_term: "c2c", amount: "65", currency: "USD", period: "hour" },
    ]);
    const matches = await screen.findByRole("region", { name: "Your first matches" });
    expect(within(matches).getAllByRole("article")).toHaveLength(3);
  });

  it("says how long each step and the rest take, as estimates (CO-AUTO-11)", async () => {
    open();
    expect(
      await screen.findByText(
        "About 15 seconds for this step · about 5 minutes in all (an estimate)",
      ),
    ).toBeTruthy();
    open("/welcome?step=3");
    expect(
      await screen.findByText(
        "About 45 seconds for this step · about 3 minutes left (an estimate)",
      ),
    ).toBeTruthy();
  });

  it("says how long it really took, and nothing when it cannot know", async () => {
    const draft = toDraft(EMPTY_PREFERENCES);
    const started = Date.now() - 4 * 60_000 - 10_000;
    sessionStorage.setItem(ANSWERS, JSON.stringify({ draft, path: "contractor", started }));
    open("/welcome?step=6");
    fireEvent.click(await screen.findByRole("button", { name: "Save and see my matches" }));
    // It ends with one real action, or Skip: only then is it done (CO-AUTO-11).
    expect(await screen.findByText("Save or pass one job to finish.")).toBeTruthy();
    expect(screen.queryByText(/^Done in/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Skip" }));
    expect(await screen.findByText("Done in 4 minutes.")).toBeTruthy();
    cleanup();

    sessionStorage.setItem(ANSWERS, JSON.stringify({ draft, path: "contractor" }));
    open("/welcome?step=6");
    fireEvent.click(await screen.findByRole("button", { name: "Save and see my matches" }));
    await screen.findByText("Step 7 of 7");
    fireEvent.click(screen.getByRole("button", { name: "Skip" }));
    expect(await screen.findByText("Done.")).toBeTruthy();
    expect(screen.queryByText(/^Done in/)).toBeNull();
  });

  it("is done once the person saves one of the first matches", async () => {
    server.use(
      http.post("/api/v1/applications", () =>
        HttpResponse.json({ id: "app-1", stage: "saved" }, { status: 201 }),
      ),
    );
    open("/welcome?step=6");
    fireEvent.click(await screen.findByRole("button", { name: "Save and see my matches" }));
    const matches = await screen.findByRole("region", { name: "Your first matches" });
    const [first] = await within(matches).findAllByRole("article");
    if (!first) throw new Error("no first match");
    fireEvent.click(within(first).getByRole("button", { name: /^Save / }));
    expect(await screen.findByText(/^Done/)).toBeTruthy();
    expect(screen.queryByText("Save or pass one job to finish.")).toBeNull();
  });

  it("shows what Careful sets before turning it on, and Undo turns it back off", async () => {
    const autopilot = autopilotApi();
    server.use(...autopilot.handlers);
    open("/welcome?step=6");
    fireEvent.click(await screen.findByRole("button", { name: "Save and see my matches" }));

    const preset = await screen.findByRole("region", { name: "How much CareerOS does for you" });
    await within(preset).findByText(/prepares up to 5 jobs a day/);
    expect(preset.textContent).toContain("Nothing is sent without you.");
    // Balanced and Hands-off do not exist yet: never promised as if they will open on their own.
    expect(preset.textContent).toContain(
      "Planned, not built yet: Balanced (after your first 7 days) and Hands-off (task by task, once you have approved enough).",
    );
    expect(preset.textContent).not.toContain("opens after");
    fireEvent.click(within(preset).getByRole("button", { name: "Turn on Careful" }));
    expect(await within(preset).findByText("Careful is on.")).toBeTruthy();
    fireEvent.click(within(preset).getByRole("button", { name: "Undo" }));
    expect(await within(preset).findByRole("button", { name: "Turn on Careful" })).toBeTruthy();
    const modes = autopilot.sent
      .filter((s) => s.path === "/api/v1/autopilot/settings")
      .map((s) => (s.body as { mode: string }).mode);
    expect(modes).toEqual(["careful", "off"]);
  });

  it("shows a pay choice as a card: what it changes, the safe default, and Undo", async () => {
    open("/welcome?step=5");
    fireEvent.change(await screen.findByRole("textbox", { name: "C2C lowest pay" }), {
      target: { value: "65" },
    });
    next();
    fireEvent.click(await screen.findByRole("button", { name: "Save and see my matches" }));

    const choices = await screen.findByRole("region", { name: "Your choices" });
    const card = within(choices).getByRole("article", { name: "Lowest pay" });
    expect(card.textContent).toContain("C2C $65 an hour");
    expect(card.textContent).toContain("What it changes:");
    expect(card.textContent).toContain("Safe default:");
    fireEvent.click(within(card).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(saved?.rate_floors).toEqual([]));
    expect(await within(card).findByText("Undone: back to the safe default.")).toBeTruthy();
  });

  it("says Undo puts back what the person had before, when they had something", async () => {
    saved = {
      ...EMPTY_PREFERENCES,
      rate_floors: [{ tax_term: "c2c", amount: "50", currency: "USD", period: "hour" }],
    };
    server.use(http.get("/api/v1/profiles", () => HttpResponse.json([PROFILE])));
    open("/welcome?step=5");
    const c2c = await screen.findByRole("textbox", { name: "C2C lowest pay" });
    await waitFor(() => expect((c2c as HTMLInputElement).value).toBe("50"));
    fireEvent.change(c2c, { target: { value: "65" } });
    next();
    fireEvent.click(await screen.findByRole("button", { name: "Save and see my matches" }));

    const card = await screen.findByRole("article", { name: "Lowest pay" });
    fireEvent.click(within(card).getByRole("button", { name: "Undo" }));
    await waitFor(() =>
      expect(saved?.rate_floors).toEqual([
        { tax_term: "c2c", amount: "50", currency: "USD", period: "hour" },
      ]),
    );
    expect(await within(card).findByText("Undone: back to what you had before.")).toBeTruthy();
  });

  it("keeps the answers after a reload of the tab", async () => {
    const first = open();
    fireEvent.click(await screen.findByRole("button", { name: /I look for contracts/ }));
    next();
    const add = await screen.findByRole("textbox", { name: "Add a job title" });
    fireEvent.change(add, { target: { value: "Data Engineer" } });
    fireEvent.keyDown(add, { key: "Enter" });
    first.unmount();

    open("/welcome?step=3");

    expect(await screen.findByRole("button", { name: "Remove Data Engineer" })).toBeTruthy();
  });

  it("forgets the answers on Skip", async () => {
    sessionStorage.setItem(ANSWERS, "{}");
    open("/welcome?step=3");
    fireEvent.click(await screen.findByRole("link", { name: "Skip for now" }));
    await screen.findByRole("heading", { name: "Today" });
    expect(sessionStorage.getItem(ANSWERS)).toBeNull();
  });

  it("forgets the answers once they are saved", async () => {
    open("/welcome?step=6");
    const skills = await screen.findByRole("textbox", { name: "Add a skill" });
    fireEvent.change(skills, { target: { value: "Python" } });
    fireEvent.keyDown(skills, { key: "Enter" });
    expect(sessionStorage.getItem(ANSWERS)).toContain("Python");

    fireEvent.click(screen.getByRole("button", { name: "Save and see my matches" }));

    expect(await screen.findByText("Step 7 of 7")).toBeTruthy();
    expect(sessionStorage.getItem(ANSWERS)).toBeNull();
  });

  it("ignores stored answers it cannot read", async () => {
    sessionStorage.setItem(ANSWERS, '{"draft":{"titles":"oops"}}');
    open("/welcome?step=3");
    expect(await screen.findByRole("textbox", { name: "Add a job title" })).toBeTruthy();
  });

  it("stops at step 5 when a pay floor is not a number", async () => {
    open("/welcome?step=5");
    fireEvent.change(await screen.findByRole("textbox", { name: "W2 lowest pay" }), {
      target: { value: "lots" },
    });
    next();
    expect(await screen.findByText("Use a number like 65 or 65.50.")).toBeTruthy();
    expect(address()).toBe("/welcome?step=5");
  });

  it("Skip for now goes to Today", async () => {
    open("/welcome?step=3");
    fireEvent.click(await screen.findByRole("link", { name: "Skip for now" }));
    expect(await screen.findByRole("heading", { name: "Today" })).toBeTruthy();
  });

  it("treats a bad step in the URL as step 1", async () => {
    open("/welcome?step=99");
    expect(await screen.findByText("Step 1 of 7")).toBeTruthy();
  });
});

describe("Welcome work status", () => {
  it("asks for the work status as step 2 and saves it with the person's OK", async () => {
    open("/welcome?step=2");
    expect(await screen.findByText("Step 2 of 7")).toBeTruthy();
    expect(screen.getByText(/We never guess this/)).toBeTruthy();
    // CO-PRIV-06: the opt-in and why come first; the question only after a yes.
    expect(screen.queryByRole("combobox", { name: "Your work status" })).toBeNull();
    const consent = screen.getByRole("checkbox", { name: /may keep my work status/ });
    fireEvent.click(consent);
    fireEvent.change(screen.getByRole("combobox", { name: "Your work status" }), {
      target: { value: "opt" },
    });
    // Taking the yes back stops the step, so nothing is kept without it.
    fireEvent.click(consent);
    next();
    expect(await screen.findByText(/Tick this box to save your work status/)).toBeTruthy();
    expect(address()).toBe("/welcome?step=2");

    fireEvent.click(consent);
    next();
    await waitFor(() => expect(address()).toBe("/welcome?step=3"));

    next();
    next();
    next();
    fireEvent.click(await screen.findByRole("button", { name: "Save and see my matches" }));
    await screen.findByText("Step 7 of 7");
    expect(saved).toMatchObject({ work_status: "opt", work_status_consent: true });
  });

  it("lets the person skip it with Prefer not to say, and sends nothing", async () => {
    let sent = 0;
    server.use(
      http.put("/api/v1/me/status/:kind", () => {
        sent += 1;
        return HttpResponse.json({});
      }),
    );
    open("/welcome?step=2");
    await screen.findByText("Step 2 of 7");
    next();
    await waitFor(() => expect(address()).toBe("/welcome?step=3"));
    expect(saved).toBeUndefined();
    expect(sent).toBe(0);
  });

  it("has no Remove button, which would claim a deletion that has not happened", async () => {
    open("/welcome?step=2");
    fireEvent.click(await screen.findByRole("checkbox", { name: /may keep my work status/ }));
    fireEvent.change(screen.getByRole("combobox", { name: "Your work status" }), {
      target: { value: "opt" },
    });
    expect(screen.queryByRole("button", { name: "Remove my work status" })).toBeNull();
    expect(screen.queryByText(/deletes it now/)).toBeNull();
  });

  it("stops at Next when a date is typed but its box is not ticked", async () => {
    open("/welcome?step=2");
    fireEvent.click(await screen.findByRole("checkbox", { name: /may keep my work status/ }));
    fireEvent.change(screen.getByRole("combobox", { name: "Your work status" }), {
      target: { value: "opt" },
    });
    fireEvent.change(screen.getByLabelText(/OPT end date/), { target: { value: "2027-06-30" } });
    next();
    expect(await screen.findByText(/Date not saved: tick the box/)).toBeTruthy();
    expect(address()).toBe("/welcome?step=2");
  });

  it("stores the OPT end date with the person's OK after the profile is saved", async () => {
    let sent: { path: unknown; body: unknown } | undefined;
    server.use(
      http.put("/api/v1/me/status/:kind", async ({ request, params }) => {
        sent = { path: params.kind, body: await request.json() };
        return HttpResponse.json({});
      }),
    );
    open("/welcome?step=2");
    fireEvent.click(await screen.findByRole("checkbox", { name: /may keep my work status/ }));
    fireEvent.change(screen.getByRole("combobox", { name: "Your work status" }), {
      target: { value: "opt" },
    });
    fireEvent.change(screen.getByLabelText(/OPT end date/), { target: { value: "2027-06-30" } });
    fireEvent.click(screen.getByRole("checkbox", { name: /stores this date/ }));
    next();
    await waitFor(() => expect(address()).toBe("/welcome?step=3"));

    expect(sent).toBeUndefined();
    next();
    next();
    next();
    fireEvent.click(await screen.findByRole("button", { name: "Save and see my matches" }));
    await screen.findByText("Step 7 of 7");
    await waitFor(() =>
      expect(sent).toEqual({ path: "opt_end", body: { ends_on: "2027-06-30", consent: true } }),
    );
  });
});

describe("Welcome progress (CO-UX-02): stop and come back", () => {
  let asked = 0;
  function progress(done: string[] = []) {
    const sent: string[][] = [];
    asked = 0;
    server.use(
      http.get("/api/v1/onboarding", () => {
        asked += 1;
        return HttpResponse.json({ steps_done: done });
      }),
      http.patch("/api/v1/onboarding", async ({ request }) => {
        const body = (await request.json()) as { done: string[] };
        sent.push(body.done);
        return HttpResponse.json({ steps_done: [...done, ...body.done] });
      }),
    );
    return sent;
  }

  it("saves each step as done when the person moves on", async () => {
    const sent = progress();
    open();
    fireEvent.click(await screen.findByRole("button", { name: /I look for contracts/ }));
    await waitFor(() => expect(address()).toBe("/welcome?step=2"));
    await waitFor(() => expect(sent).toEqual([["path"]]));
    next();
    await waitFor(() => expect(sent).toEqual([["path"], ["work_status"]]));
  });

  it("opened again in the same tab, it goes on at the first step not done", async () => {
    progress(["path", "work_status"]);
    // This tab still holds the answers typed so far.
    sessionStorage.setItem(
      ANSWERS,
      JSON.stringify({ draft: toDraft(EMPTY_PREFERENCES), path: "contractor" }),
    );
    open();
    await waitFor(() => expect(address()).toBe("/welcome?step=3"));
    expect(await screen.findByText("Step 3 of 7")).toBeTruthy();
  });

  it("in a new tab without those answers, it starts again until the Save step was done", async () => {
    // Steps 1-4 were left in another tab; their answers were never saved.
    progress(["path", "work_status", "titles", "places"]);
    open();
    await waitFor(() => expect(asked).toBe(1));
    // Give the answer time to arrive and be used, then check it did not jump ahead.
    await new Promise((done) => setTimeout(done, 50));
    expect(address()).toBe("/welcome");
    expect(screen.getByText("Step 1 of 7")).toBeTruthy();
  });

  it("in a new tab after the Save step, it goes on at the matches", async () => {
    progress(["path", "work_status", "titles", "places", "jobs_and_pay", "skills"]);
    open();
    await waitFor(() => expect(address()).toBe("/welcome?step=7"));
  });

  it("a step in the address wins over the saved progress", async () => {
    progress(["path", "work_status", "titles"]);
    open("/welcome?step=2");
    expect(await screen.findByText("Step 2 of 7")).toBeTruthy();
    expect(address()).toBe("/welcome?step=2");
  });

  it("Skip on the matches step marks the last step done", async () => {
    const sent = progress(["path", "work_status", "titles", "places", "jobs_and_pay", "skills"]);
    open("/welcome?step=7");
    fireEvent.click(await screen.findByRole("button", { name: "Skip" }));
    await waitFor(() => expect(sent).toEqual([["matches"]]));
  });
});
