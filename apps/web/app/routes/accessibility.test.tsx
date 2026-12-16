import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../mocks/test-server";
import Accessibility from "./accessibility";

function fill(text: string, page = "") {
  fireEvent.change(screen.getByLabelText("What did not work?"), { target: { value: text } });
  fireEvent.change(screen.getByLabelText("Which page? (optional)"), { target: { value: page } });
  fireEvent.click(screen.getByRole("button", { name: "Send report" }));
}

describe("Accessibility statement and barrier report (NFR-10b)", () => {
  it("signed out: says the target and the gaps, and sends a report without an account", async () => {
    let sent: unknown;
    server.use(
      http.get("/api/v1/me", () =>
        HttpResponse.json({ code: "not_signed_in", message: "Sign in" }, { status: 401 }),
      ),
      http.post("/api/v1/public/support/barrier", async ({ request }) => {
        sent = await request.json();
        return new HttpResponse(null, { status: 202 });
      }),
    );
    renderScreens({ "/accessibility": Accessibility }, "/accessibility");
    expect(screen.getByText(/WCAG 2.2 level AA/)).toBeTruthy();
    expect(screen.getByRole("heading", { name: "What we know is not done yet" })).toBeTruthy();
    const email = await screen.findByLabelText("Your email, if you want an answer (optional)");

    fill("", "jobs");
    expect(screen.getByRole("alert").textContent).toBe("Write what did not work.");
    fill("The menu traps the keyboard.", "jobs");
    expect(screen.getByRole("alert").textContent).toContain("like /jobs");

    fireEvent.change(email, { target: { value: "reader@example.com" } });
    fill("The menu traps the keyboard.", "/jobs");
    expect(await screen.findByText(/The team reads every report/)).toBeTruthy();
    expect(sent).toEqual({
      text: "The menu traps the keyboard.",
      page: "/jobs",
      contact_email: "reader@example.com",
    });
  });

  it("signed in: the report is a support ticket of kind accessibility_barrier", async () => {
    let sent: unknown;
    server.use(
      http.post("/api/v1/support/tickets", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({}, { status: 201 });
      }),
    );
    renderScreens({ "/accessibility": Accessibility }, "/accessibility");
    await screen.findByText(/WCAG 2.2/);
    // Signed in, nobody needs to type an email: the answer comes on the ticket.
    await waitFor(() => expect(screen.queryByLabelText(/Your email/)).toBeNull());
    fill("Zoom at 200% hides the Save button.");
    expect(await screen.findByText(/shows on your support ticket/)).toBeTruthy();
    expect(sent).toEqual({
      question: "Zoom at 200% hides the Save button.",
      page: null,
      kind: "accessibility_barrier",
    });
  });

  it("signed in: a failed report never asks to check an email nobody typed", async () => {
    server.use(
      http.post("/api/v1/support/tickets", () =>
        HttpResponse.json({ code: "internal", message: "x" }, { status: 500 }),
      ),
    );
    renderScreens({ "/accessibility": Accessibility }, "/accessibility");
    await waitFor(() => expect(screen.queryByLabelText(/Your email/)).toBeNull());
    fill("The chart has no text version.");
    expect((await screen.findByRole("alert")).textContent).toBe(
      "The report was not sent. Try again.",
    );
  });
});
