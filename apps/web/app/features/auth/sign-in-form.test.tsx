import { fireEvent, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";

import { SignInForm, safeNext } from "./sign-in-form";
import { renderRoutes, server } from "./test-setup";

const signedOut = http.get("/api/v1/me", () =>
  HttpResponse.json(
    { error: { code: "unauthenticated", message: "Sign in first." } },
    { status: 401 },
  ),
);

function submitEmail(email: string) {
  renderRoutes([{ path: "/sign-in", Component: SignInForm }], "/sign-in");
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: email } });
  fireEvent.click(screen.getByRole("button", { name: "Email me a sign-in link" }));
}

describe("SignInForm", () => {
  it("explains what CareerOS is and what signing in is used for", () => {
    server.use(signedOut);
    renderRoutes([{ path: "/sign-in", Component: SignInForm }], "/sign-in");

    expect(screen.getByText(/CareerOS helps you run a job search/)).toBeTruthy();
    expect(screen.getByText(/only to sign you in/)).toBeTruthy();
    expect(screen.getByText(/Nothing is sent or applied for you/)).toBeTruthy();
  });

  it("shows Check your email after start answers 202", async () => {
    let sent: unknown;
    server.use(
      signedOut,
      http.post("/auth/email/start", async ({ request }) => {
        sent = await request.json();
        return new HttpResponse(null, { status: 202 });
      }),
    );
    submitEmail("ravi@example.com");

    const heading = await screen.findByRole("heading", { name: "Check your email" });
    expect(sent).toEqual({ email: "ravi@example.com" });
    expect(screen.getByText(/We sent a link to ravi@example.com/)).toBeTruthy();
    expect(document.activeElement).toBe(heading);
  });

  it("shows the field error next to the email field on 422 and moves focus to it", async () => {
    server.use(
      signedOut,
      http.post("/auth/email/start", () =>
        HttpResponse.json(
          { error: { code: "validation_failed", message: "Some fields are not valid." } },
          { status: 422 },
        ),
      ),
    );
    submitEmail("ravi@example");

    const error = await screen.findByText("Enter an email address like ravi@example.com.");
    const field = screen.getByLabelText("Email");
    expect(field.getAttribute("aria-describedby")).toBe(error.id);
    expect(field.getAttribute("aria-invalid")).toBe("true");
    expect(document.activeElement).toBe(field);
  });

  it("shows Too many tries on 429 rate_limited", async () => {
    server.use(
      signedOut,
      http.post("/auth/email/start", () =>
        HttpResponse.json(
          { error: { code: "rate_limited", message: "Too many requests." } },
          { status: 429, headers: { "Retry-After": "60" } },
        ),
      ),
    );
    submitEmail("ravi@example.com");

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Too many tries. Wait a minute, then try again.",
    );
  });

  it("sends the user on only to a path inside this app", () => {
    expect(safeNext("/jobs?x=1")).toBe("/jobs?x=1");
    expect(safeNext("/")).toBe("/");
    for (const unsafe of [
      null,
      "",
      "jobs",
      "https://evil.example",
      "//evil.example",
      "/\\x",
      "/\\evil.example",
      "/\tx",
      "/\nx",
      "/x\u0000",
      "/x\u007f",
    ]) {
      expect([unsafe, safeNext(unsafe)]).toEqual([unsafe, "/"]);
    }
  });

  it("offers Google only when the server has it on, and keeps the wanted page", async () => {
    server.use(
      signedOut,
      http.get("/api/v1/auth/options", () => HttpResponse.json({ google: true })),
    );
    renderRoutes([{ path: "/sign-in", Component: SignInForm }], "/sign-in?next=%2Fjobs%3Fq%3Ddata");

    const google = await screen.findByRole("link", { name: "Sign in with Google" });
    expect(google.getAttribute("href")).toBe("/auth/google/start?next=%2Fjobs%3Fq%3Ddata");
    expect(screen.getByText("or")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Email me a sign-in link" })).toBeTruthy();
  });

  it("sends Google only a path inside this app", async () => {
    server.use(
      signedOut,
      http.get("/api/v1/auth/options", () => HttpResponse.json({ google: true })),
    );
    renderRoutes([{ path: "/sign-in", Component: SignInForm }], "/sign-in?next=%2F%2Fevil.example");

    const google = await screen.findByRole("link", { name: "Sign in with Google" });
    expect(google.getAttribute("href")).toBe("/auth/google/start?next=%2F");
  });

  it("shows no Google button when the server has it off", async () => {
    let asked = false;
    server.use(
      signedOut,
      http.get("/api/v1/auth/options", () => {
        asked = true;
        return HttpResponse.json({ google: false });
      }),
    );
    renderRoutes([{ path: "/sign-in", Component: SignInForm }], "/sign-in");

    await screen.findByRole("button", { name: "Email me a sign-in link" });
    await vi.waitFor(() => expect(asked).toBe(true));
    expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull();
    expect(screen.queryByText("or")).toBeNull();
  });

  it.each([
    ["not_allowed", "This Google account is not on the CareerOS invite list."],
    ["account_conflict", "This email is already linked to another Google account"],
    ["denied", "Google sign-in was cancelled."],
    ["<b>evil</b>", "Google sign-in did not work. Try again, or use your email."],
  ])("says what went wrong with Google (%s) in plain words", async (code, words) => {
    server.use(signedOut);
    renderRoutes(
      [{ path: "/sign-in", Component: SignInForm }],
      `/sign-in?error=${encodeURIComponent(code)}`,
    );

    const alert = await screen.findByText((text) => text.startsWith(words));
    expect(alert.closest("[role=alert]")).toBeTruthy();
    expect(document.body.textContent).not.toContain("evil");
  });
});
