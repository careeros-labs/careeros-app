import type { DeletionOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { DeleteAccount } from "./delete-account";

const PENDING: DeletionOut = {
  requested_at: "2026-12-09T10:00:00Z",
  due_at: "2027-01-08T10:00:00Z",
};
const fail = (status: number, code: string) =>
  HttpResponse.json({ error: { code, message: "" } }, { status });

function open() {
  renderScreens({ "/settings": DeleteAccount, "/sign-in": () => <h1>Sign in</h1> }, "/settings");
}

async function confirmDialog() {
  fireEvent.click(await screen.findByRole("button", { name: "Delete my account…" }));
  return screen.getByRole("dialog", { name: "Delete your account?" });
}

describe("Delete my account", () => {
  it("says what is deleted and when, and deletes only after the confirm button", async () => {
    let deleted = 0;
    server.use(
      http.get("/api/v1/me/deletion", () => HttpResponse.json(null)),
      http.get("/api/v1/me/data-counts", () =>
        HttpResponse.json({
          items: [
            { key: "applications", label: "applications", count: 41 },
            { key: "resumes", label: "resumes", count: 3 },
          ],
        }),
      ),
      http.delete("/api/v1/me", () => {
        deleted += 1;
        return HttpResponse.json(PENDING, { status: 202 });
      }),
    );
    open();
    const dialog = await confirmDialog();
    expect(dialog.textContent).toMatch(/resumes, applications/);
    // CO-UX-11: the person's own counts, before anything is deleted.
    expect(
      await within(dialog).findByText(/That includes 41 applications and 3 resumes\./),
    ).toBeTruthy();
    expect(dialog.textContent).toMatch(/30 days to change your mind/);
    expect(dialog.textContent).toMatch(/browser extension is signed out now/);

    fireEvent.click(within(dialog).getByRole("button", { name: "Keep my account" }));
    expect(deleted).toBe(0);

    fireEvent.click(await screen.findByRole("button", { name: "Delete my account…" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete my account" }));
    expect(await screen.findByText(/Your account will be deleted on January 8, 2027/)).toBeTruthy();
    expect(deleted).toBe(1);
    expect(screen.getByRole("button", { name: "Cancel deletion" })).toBeTruthy();
  });

  it("shows a waiting deletion and cancels it", async () => {
    let waiting: DeletionOut | null = PENDING;
    server.use(
      http.get("/api/v1/me/deletion", () => HttpResponse.json(waiting)),
      http.delete("/api/v1/me/deletion", () => {
        waiting = null;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    open();
    expect(await screen.findByText(/Your account will be deleted on January 8, 2027/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel deletion" }));

    expect(await screen.findByText("Deletion cancelled. Your account stays.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Delete my account…" })).toBeTruthy();
    expect(waiting).toBeNull();
  });

  it("asks for a fresh sign-in when the last one is too old", async () => {
    let signedOut = false;
    server.use(
      http.get("/api/v1/me/deletion", () => HttpResponse.json(null)),
      http.delete("/api/v1/me", () => fail(403, "reauth_required")),
      http.post("/auth/logout", () => {
        signedOut = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    open();
    const dialog = await confirmDialog();
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete my account" }));
    expect(await within(dialog).findByText(/needs a fresh sign-in/)).toBeTruthy();

    fireEvent.click(within(dialog).getByRole("button", { name: "Sign in again" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeTruthy();
    await waitFor(() => expect(signedOut).toBe(true));
  });

  it("says so when the delete fails", async () => {
    server.use(
      http.get("/api/v1/me/deletion", () => HttpResponse.json(null)),
      http.delete("/api/v1/me", () => fail(500, "internal_error")),
    );
    open();
    const dialog = await confirmDialog();
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete my account" }));
    expect(
      await within(dialog).findByText("Could not delete your account. Try again."),
    ).toBeTruthy();
  });

  it("says when it cannot check for a waiting deletion, with Try again", async () => {
    server.use(http.get("/api/v1/me/deletion", () => fail(500, "internal_error")));
    open();
    expect(await screen.findByText(/Could not check your account/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});
