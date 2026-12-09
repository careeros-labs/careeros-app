import type { ContactDetails } from "@careeros/api-client";
import { fireEvent, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { CONTACT, PREFERENCES, PROFILE } from "../../mocks/profile";
import { renderScreens, server } from "../../mocks/test-server";
import { ProfilePage } from "./profile-page";

const PHONE_CONSENT = "Store my phone number so the extension can fill it.";
const FIX = "Some answers need a fix. See the notes below each one.";

/** A profile with saved contact details; returns what each Save sent. */
function savedContact(answer: { status: number; body?: unknown } = { status: 200 }) {
  const sent: ContactDetails[] = [];
  server.use(
    http.get("/api/v1/resumes", () => HttpResponse.json([])),
    http.get("/api/v1/profiles", () => HttpResponse.json([PROFILE])),
    http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () => HttpResponse.json(PREFERENCES)),
    http.get(`/api/v1/profiles/${PROFILE.id}/contact`, () => HttpResponse.json(CONTACT)),
    http.put(`/api/v1/profiles/${PROFILE.id}/contact`, async ({ request }) => {
      const body = (await request.json()) as ContactDetails;
      sent.push(body);
      return HttpResponse.json(answer.body ?? body, { status: answer.status });
    }),
  );
  renderScreens({ "/me": ProfilePage }, "/me");
  return sent;
}

function field(name: string) {
  return screen.getByRole<HTMLInputElement>("textbox", { name });
}

function type(name: string, value: string) {
  fireEvent.change(field(name), { target: { value } });
}

function save() {
  fireEvent.click(screen.getByRole("button", { name: "Save contact details" }));
}

function describedBy(input: HTMLElement) {
  return document.getElementById(input.getAttribute("aria-describedby") ?? "")?.textContent;
}

describe("Contact details", () => {
  it("explains what they are for and shows the saved values", async () => {
    savedContact();

    expect(
      await screen.findByText(
        "The browser extension uses these to fill job applications. Only fields you fill are used.",
      ),
    ).toBeTruthy();
    expect(
      (await screen.findByRole<HTMLInputElement>("textbox", { name: "First name" })).value,
    ).toBe("Ravi");
    expect(field("Years of experience").value).toBe("8");
    expect(field("Current company").value).toBe("Example Bank");
  });

  it("always sends the full set; an emptied field goes as null", async () => {
    const sent = savedContact();
    await screen.findByRole("textbox", { name: "First name" });

    type("City", "  ");
    type("Current title", "Senior Data Engineer");
    save();

    expect(
      await screen.findByText("Saved. The extension will use these on job forms."),
    ).toBeTruthy();
    expect(sent[0]).toEqual({
      ...CONTACT,
      city: null,
      current_title: "Senior Data Engineer",
    });
  });

  it("stores a phone only with its consent ticked in the same save", async () => {
    const sent = savedContact();
    await screen.findByRole("textbox", { name: "First name" });

    type("Phone", "+1 512 555 0100");
    save();

    const box = screen.getByRole("checkbox", { name: PHONE_CONSENT });
    await screen.findByText(FIX);
    expect(box.getAttribute("aria-invalid")).toBe("true");
    expect(describedBy(box)).toMatch(/Tick this box/);
    expect(sent).toHaveLength(0);

    fireEvent.click(box);
    save();

    await screen.findByText("Saved. The extension will use these on job forms.");
    expect(sent[0]).toMatchObject({ phone: "+1 512 555 0100", phone_consent: true });
  });

  it("shows the server's consent_required answer next to the phone box", async () => {
    savedContact({
      status: 422,
      body: {
        error: { code: "consent_required", message: "", details: { field: "phone_consent" } },
      },
    });
    await screen.findByRole("textbox", { name: "First name" });
    type("Phone", "512 555 0100");
    fireEvent.click(screen.getByRole("checkbox", { name: PHONE_CONSENT }));

    save();

    await screen.findByText(FIX);
    expect(describedBy(screen.getByRole("checkbox", { name: PHONE_CONSENT }))).toMatch(
      /Tick this box/,
    );
  });

  it("checks in the browser that LinkedIn and GitHub links are on their own sites", async () => {
    const sent = savedContact();
    await screen.findByRole("textbox", { name: "First name" });

    type("LinkedIn URL", "https://example.com/ravi");
    type("GitHub URL", "https://gitlab.com/ravi");
    type("Website", "ravi dot com");
    save();

    await screen.findByText(FIX);
    expect(describedBy(field("LinkedIn URL"))).toMatch(/linkedin\.com/);
    expect(describedBy(field("GitHub URL"))).toMatch(/github\.com/);
    expect(describedBy(field("Website"))).toMatch(/https:\/\//);
    expect(sent).toHaveLength(0);
  });

  it("shows the server's url_not_allowed answer next to that link", async () => {
    savedContact({
      status: 422,
      body: {
        error: {
          code: "url_not_allowed",
          message: "",
          details: { field: "website_url", reason: "not a public address" },
        },
      },
    });
    await screen.findByRole("textbox", { name: "First name" });
    type("Website", "https://192.168.1.10");

    save();

    await screen.findByText(FIX);
    expect(field("Website").getAttribute("aria-invalid")).toBe("true");
    expect(describedBy(field("Website"))).toMatch(/public web link/);
  });

  it("shows the server's field errors, like a bad phone shape, next to the field", async () => {
    savedContact({
      status: 422,
      body: {
        error: {
          code: "validation_failed",
          message: "",
          details: { fields: [{ loc: ["body", "phone"], msg: "Use digits, like 512 555 0100" }] },
        },
      },
    });
    await screen.findByRole("textbox", { name: "First name" });
    type("Phone", "12");
    fireEvent.click(screen.getByRole("checkbox", { name: PHONE_CONSENT }));

    save();

    await screen.findByText(FIX);
    expect(describedBy(field("Phone"))).toBe("Use digits, like 512 555 0100");
  });

  it("stops years of experience that are not a whole number from 0 to 60", async () => {
    const sent = savedContact();
    await screen.findByRole("textbox", { name: "First name" });

    type("Years of experience", "61");
    save();

    await screen.findByText(FIX);
    expect(describedBy(field("Years of experience"))).toMatch(/0 to 60/);
    expect(sent).toHaveLength(0);
  });

  it("asks to save the preferences first when there is no profile yet", async () => {
    server.use(http.get("/api/v1/resumes", () => HttpResponse.json([])));
    renderScreens({ "/me": ProfilePage }, "/me");

    expect(await screen.findByText(/Save what you are looking for first/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save contact details" })).toBeNull();
  });
});
