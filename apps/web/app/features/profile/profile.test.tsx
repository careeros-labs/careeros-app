import type { PreferencesInput } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { CONTACT, PREFERENCES, PROFILE } from "../../mocks/profile";
import { renderScreens, server } from "../../mocks/test-server";
import { ProfilePage } from "./profile-page";

function open() {
  server.use(
    http.get("/api/v1/resumes", () => HttpResponse.json([])),
    http.get(`/api/v1/profiles/${PROFILE.id}/contact`, () => HttpResponse.json(CONTACT)),
  );
  return renderScreens({ "/me": ProfilePage }, "/me");
}

/** A profile with saved preferences; returns what each Save sent. */
function savedProfile(answer: { status: number; body?: unknown } = { status: 200 }) {
  const sent: PreferencesInput[] = [];
  server.use(
    http.get("/api/v1/profiles", () => HttpResponse.json([PROFILE])),
    http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () => HttpResponse.json(PREFERENCES)),
    http.put(`/api/v1/profiles/${PROFILE.id}/preferences`, async ({ request }) => {
      const body = (await request.json()) as PreferencesInput;
      sent.push(body);
      return HttpResponse.json(answer.body ?? body, { status: answer.status });
    }),
  );
  return sent;
}

function save() {
  fireEvent.click(screen.getByRole("button", { name: "Save preferences" }));
}

describe("Preferences", () => {
  it("shows the saved preferences: chips, the workplace radio, pressed pills and rate rows", async () => {
    savedProfile();
    open();

    const titles = await screen.findByRole("group", { name: "Job titles" });
    expect(within(titles).getByRole("button", { name: "Remove Data Engineer" })).toBeTruthy();
    expect(screen.getByRole<HTMLInputElement>("radio", { name: "Remote preferred" }).checked).toBe(
      true,
    );
    const tax = screen.getByRole("group", { name: "Tax terms" });
    expect(within(tax).getByRole("button", { name: "C2C" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
    expect(screen.getByRole<HTMLInputElement>("textbox", { name: "C2C lowest pay" }).value).toBe(
      "65",
    );
    expect(screen.getByRole<HTMLSelectElement>("combobox", { name: "C2C pay per" }).value).toBe(
      "hour",
    );
  });

  it("adds and removes chips, presses pills, and saves money as decimal text", async () => {
    const sent = savedProfile();
    open();
    const add = await screen.findByRole("textbox", { name: "Add a job title" });

    fireEvent.change(add, { target: { value: "Analytics Engineer" } });
    fireEvent.keyDown(add, { key: "Enter" });
    fireEvent.click(screen.getByRole("button", { name: "Remove Data Engineer" }));
    fireEvent.click(screen.getByRole("radio", { name: "Remote only" }));
    fireEvent.click(
      within(screen.getByRole("group", { name: "Tax terms" })).getByRole("button", { name: "W2" }),
    );
    fireEvent.change(screen.getByRole("textbox", { name: "W2 lowest pay" }), {
      target: { value: "58.50" },
    });
    save();

    expect(await screen.findByText("Saved. Jobs now show how well they fit you.")).toBeTruthy();
    expect(sent[0]).toMatchObject({
      titles: ["Analytics Engineer"],
      workplace: "remote_only",
      tax_terms: ["c2c", "w2"],
      rate_floors: [
        { tax_term: "c2c", amount: "65", currency: "USD", period: "hour" },
        { tax_term: "w2", amount: "58.50", currency: "USD", period: "hour" },
      ],
    });
  });

  it("stops a bad amount in the browser and shows the error next to its row", async () => {
    const sent = savedProfile();
    open();
    const amount = await screen.findByRole("textbox", { name: "1099 lowest pay" });

    fireEvent.change(amount, { target: { value: "sixty" } });
    save();

    expect(await screen.findByText("Use a number like 65 or 65.50.")).toBeTruthy();
    expect(amount.getAttribute("aria-invalid")).toBe("true");
    expect(amount.getAttribute("aria-describedby")).toBeTruthy();
    expect(sent).toHaveLength(0);
  });

  it("shows the server's 422 errors next to the fields they belong to", async () => {
    savedProfile({
      status: 422,
      body: {
        error: {
          code: "validation_failed",
          message: "",
          details: { fields: [{ loc: ["body", "skills", 0], msg: "Too long" }] },
        },
      },
    });
    open();
    await screen.findByRole("group", { name: "Skills" });

    save();

    const skills = screen.getByRole("group", { name: "Skills" });
    expect(await within(skills).findByText("Too long")).toBeTruthy();
  });

  it("makes a first profile when there is none, then saves into it", async () => {
    const created: unknown[] = [];
    let saved: PreferencesInput | undefined;
    server.use(
      // Like the real API: the profile is listed once it was made.
      http.get("/api/v1/profiles", () => HttpResponse.json(created.length ? [PROFILE] : [])),
      http.post("/api/v1/profiles", async ({ request }) => {
        created.push(await request.json());
        return HttpResponse.json(PROFILE, { status: 201 });
      }),
      http.put(`/api/v1/profiles/${PROFILE.id}/preferences`, async ({ request }) => {
        saved = (await request.json()) as PreferencesInput;
        return HttpResponse.json(saved);
      }),
      http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () => HttpResponse.json(PREFERENCES)),
    );
    open();

    fireEvent.change(await screen.findByRole("textbox", { name: "C2C lowest pay" }), {
      target: { value: "65" },
    });
    save();

    expect(await screen.findByText("Saved. Jobs now show how well they fit you.")).toBeTruthy();
    expect(saved?.rate_floors).toHaveLength(1);
    expect(created).toEqual([{ name: "My profile" }]);
  });

  it("makes the first profile only once, even when its first save fails and the user saves again", async () => {
    let created = 0;
    const puts: number[] = [];
    server.use(
      http.get("/api/v1/profiles", () => HttpResponse.json(created ? [PROFILE] : [])),
      http.post("/api/v1/profiles", () => {
        created += 1;
        return HttpResponse.json(PROFILE, { status: 201 });
      }),
      http.put(`/api/v1/profiles/${PROFILE.id}/preferences`, async ({ request }) => {
        const body = (await request.json()) as PreferencesInput;
        puts.push(puts.length);
        return puts.length === 1
          ? HttpResponse.json(
              {
                error: {
                  code: "validation_failed",
                  message: "",
                  details: { fields: [{ loc: ["body", "skills", 0], msg: "Too long" }] },
                },
              },
              { status: 422 },
            )
          : HttpResponse.json(body);
      }),
      http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () =>
        HttpResponse.json({ ...PREFERENCES, rate_floors: [] }),
      ),
    );
    open();
    const pay = await screen.findByRole<HTMLInputElement>("textbox", { name: "C2C lowest pay" });
    fireEvent.change(pay, { target: { value: "65" } });

    save();
    expect(
      await screen.findByText("Some answers need a fix. See the notes below each one."),
    ).toBeTruthy();
    // The form keeps what the user typed.
    expect(screen.getByRole<HTMLInputElement>("textbox", { name: "C2C lowest pay" }).value).toBe(
      "65",
    );
    save();

    expect(await screen.findByText("Saved. Jobs now show how well they fit you.")).toBeTruthy();
    expect(created).toBe(1);
    expect(puts).toHaveLength(2);
  });
});

/** The error text an input points at with aria-describedby. */
function describedBy(input: HTMLElement) {
  return document.getElementById(input.getAttribute("aria-describedby") ?? "")?.textContent;
}

const CONSENT =
  "Yes, CareerOS may keep my work status to answer forms truthfully and to show only jobs I can legally take.";

describe("JSON Resume", () => {
  it("offers the profile as a JSON Resume download under Contact", async () => {
    savedProfile();
    open();
    const link = await screen.findByRole("link", { name: "Download as JSON Resume" });
    expect(link.getAttribute("download")).toBe("resume.json");
  });

  it("hides the download while the skills could not be loaded, so no file misses them", async () => {
    savedProfile();
    server.use(
      http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () =>
        HttpResponse.json({ error: { code: "internal_error", message: "" } }, { status: 500 }),
      ),
    );
    open();
    expect(await screen.findByText("Your profile could not be loaded.")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Download as JSON Resume" })).toBeNull();
  });
});

describe("Work status", () => {
  it("links to the permit dates page", async () => {
    savedProfile();
    open();

    const link = await screen.findByRole("link", { name: "Your permit dates and days left →" });
    expect(link.getAttribute("href")).toBe("/me/status");
  });

  it("sends the status with its consent in the same save", async () => {
    const sent = savedProfile();
    open();

    fireEvent.click(await screen.findByRole("checkbox", { name: CONSENT }));
    fireEvent.change(screen.getByRole("combobox", { name: "Your work status" }), {
      target: { value: "green_card" },
    });
    save();

    expect(await screen.findByText("Saved. Jobs now show how well they fit you.")).toBeTruthy();
    expect(sent[0]).toMatchObject({ work_status: "green_card", work_status_consent: true });
    expect(sent[0]?.titles).toEqual(["Data Engineer"]);
  });

  it("asks for the last day of work only for H-1B, and sends it with the status", async () => {
    const sent = savedProfile();
    open();

    fireEvent.click(await screen.findByRole("checkbox", { name: CONSENT }));
    const status = screen.getByRole("combobox", { name: "Your work status" });
    expect(screen.queryByLabelText("Your last day of work")).toBeNull();
    fireEvent.change(status, { target: { value: "h1b" } });
    fireEvent.change(screen.getByLabelText("Your last day of work"), {
      target: { value: "2026-12-01" },
    });
    save();

    expect(await screen.findByText("Saved. Jobs now show how well they fit you.")).toBeTruthy();
    expect(sent[0]).toMatchObject({ work_status: "h1b", h1b_last_work_day: "2026-12-01" });
  });

  it("asks TN or E-3 only under Other, and sends it with the last day of work", async () => {
    const sent = savedProfile();
    open();

    fireEvent.click(await screen.findByRole("checkbox", { name: CONSENT }));
    const status = screen.getByRole("combobox", { name: "Your work status" });
    expect(screen.queryByLabelText("Is it a TN or E-3 visa? (optional)")).toBeNull();
    fireEvent.change(status, { target: { value: "other" } });
    expect(screen.queryByLabelText("Your last day of work")).toBeNull();
    fireEvent.change(screen.getByLabelText("Is it a TN or E-3 visa? (optional)"), {
      target: { value: "tn" },
    });
    fireEvent.change(screen.getByLabelText("Your last day of work"), {
      target: { value: "2026-12-01" },
    });
    save();

    expect(await screen.findByText("Saved. Jobs now show how well they fit you.")).toBeTruthy();
    expect(sent[0]).toMatchObject({
      work_status: "other",
      work_status_detail: "tn",
      h1b_last_work_day: "2026-12-01",
    });
  });

  it("asks why first: the status question comes only after the opt-in (CO-PRIV-06)", async () => {
    savedProfile();
    open();
    const consent = await screen.findByRole("checkbox", { name: CONSENT });
    expect(screen.queryByRole("combobox", { name: "Your work status" })).toBeNull();
    expect(screen.getByText(/never sent to an AI/)).toBeTruthy();
    expect(screen.getByText(/asks you each time a form needs it/)).toBeTruthy();
    fireEvent.click(consent);
    expect(screen.getByRole("combobox", { name: "Your work status" })).toBeTruthy();
  });

  it("asks for the consent in the browser before sending a status", async () => {
    const sent = savedProfile();
    open();

    fireEvent.click(await screen.findByRole("checkbox", { name: CONSENT }));
    fireEvent.change(screen.getByRole("combobox", { name: "Your work status" }), {
      target: { value: "h1b" },
    });
    // Taking the yes back after choosing keeps the status from being sent.
    fireEvent.click(screen.getByRole("checkbox", { name: CONSENT }));
    save();

    const box = await screen.findByRole("checkbox", { name: CONSENT });
    await screen.findByText("Some answers need a fix. See the notes below each one.");
    expect(box.getAttribute("aria-invalid")).toBe("true");
    expect(describedBy(box)).toMatch(/Tick this box/);
    expect(sent).toHaveLength(0);
  });

  it("shows the server's consent_required answer next to the consent box", async () => {
    savedProfile({
      status: 422,
      body: {
        error: {
          code: "consent_required",
          message: "",
          details: { field: "work_status_consent" },
        },
      },
    });
    open();
    fireEvent.click(await screen.findByRole("checkbox", { name: CONSENT }));
    fireEvent.change(screen.getByRole("combobox", { name: "Your work status" }), {
      target: { value: "opt" },
    });

    save();

    await screen.findByText("Some answers need a fix. See the notes below each one.");
    expect(describedBy(screen.getByRole("checkbox", { name: CONSENT }))).toMatch(/Tick this box/);
  });

  it("removes a saved status: sends null and says its history is deleted", async () => {
    const sent: PreferencesInput[] = [];
    server.use(
      http.get("/api/v1/profiles", () => HttpResponse.json([PROFILE])),
      http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () =>
        HttpResponse.json({ ...PREFERENCES, work_status: "stem_opt", work_status_consent: true }),
      ),
      http.put(`/api/v1/profiles/${PROFILE.id}/preferences`, async ({ request }) => {
        const body = (await request.json()) as PreferencesInput;
        sent.push(body);
        return HttpResponse.json(body);
      }),
    );
    open();
    const status = await screen.findByRole<HTMLSelectElement>("combobox", {
      name: "Your work status",
    });
    expect(status.value).toBe("stem_opt");

    fireEvent.click(screen.getByRole("button", { name: "Remove my work status" }));

    expect(await screen.findByText(/history is deleted/)).toBeTruthy();
    expect(sent[0]).toMatchObject({ work_status: null, work_status_consent: false });
    // Back to the start: the opt-in is asked again before any new status.
    expect(screen.queryByRole("combobox", { name: "Your work status" })).toBeNull();
    expect((screen.getByRole("checkbox", { name: CONSENT }) as HTMLInputElement).checked).toBe(
      false,
    );
  });
});

describe("On this page", () => {
  it("lists the sections on the page and every link points at a heading that exists", async () => {
    savedProfile();
    open();
    await screen.findByRole("heading", { name: "Pay" });
    const nav = screen.getByRole("navigation", { name: "On this page" });
    const links = within(nav).getAllByRole("link");
    expect(links.map((a) => a.textContent)).toEqual([
      "What you are looking for",
      "Pay",
      "Money clock",
      "Contact",
      "Answers",
      "Resumes",
      "Background check",
    ]);
    for (const a of links) {
      const id = a.getAttribute("href")!.slice(1);
      expect(document.getElementById(id)?.id).toBe(id);
    }
  });
});
