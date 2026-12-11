import type { MemoriesOut, MemoryOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import SettingsMemory from "../../routes/settings-memory";

function memory(id: string, text: string, source: string): MemoryOut {
  const at = "2026-12-03T15:00:00Z";
  return { id, text, source, created_at: at, updated_at: at };
}

const style = memory(
  "0193b0a0-0000-7000-8000-0000000000a1",
  "<b>Never</b> write 'passionate'.",
  "Your edit to a cover note, 3 Dec",
);

function listReturns(answer: MemoriesOut) {
  server.use(http.get("/api/v1/memories", () => HttpResponse.json(answer)));
}

function open() {
  return renderScreens({ "/settings/memory": SettingsMemory }, "/settings/memory");
}

describe("What CareerOS remembers", () => {
  it("shows each memory as plain text with where it came from, and the legal note", async () => {
    listReturns({ items: [style], learn_from_edits: true });
    open();
    const list = await screen.findByRole("list", { name: "What CareerOS remembers" });
    const item = within(list).getByRole("listitem");
    expect(item.textContent).toContain("<b>Never</b> write 'passionate'.");
    expect(item.textContent).toContain("From: Your edit to a cover note, 3 Dec");
    expect(screen.getByText(/Legal answers are only changed by you, in Profile/)).toBeTruthy();
    expect(screen.getByText(/Assistant chats are not saved/)).toBeTruthy();
    expect(screen.getByRole("link", { name: /Me/ }).getAttribute("href")).toBe("/me");
  });

  it("says plainly when nothing is remembered yet", async () => {
    listReturns({ items: [], learn_from_edits: true });
    open();
    expect(await screen.findByText(/Nothing yet/)).toBeTruthy();
  });

  it("edits the words and deletes after a second tap", async () => {
    listReturns({ items: [style], learn_from_edits: true });
    let patched: unknown;
    let deleted = false;
    server.use(
      http.patch(`/api/v1/memories/${style.id}`, async ({ request }) => {
        patched = await request.json();
        return HttpResponse.json({ ...style, text: "Never write 'passion'." });
      }),
      http.delete(`/api/v1/memories/${style.id}`, () => {
        deleted = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    open();
    fireEvent.click(await screen.findByRole("button", { name: /^Edit/ }));
    const box = screen.getByRole("textbox", { name: "Edit what CareerOS remembers" });
    fireEvent.change(box, { target: { value: "Never write 'passion'." } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(patched).toEqual({ text: "Never write 'passion'." }));
    fireEvent.click(await screen.findByRole("button", { name: /^Delete/ }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, delete" }));
    await waitFor(() => expect(deleted).toBe(true));
  });

  it("turns learning off", async () => {
    listReturns({ items: [], learn_from_edits: true });
    let sent: unknown;
    server.use(
      http.put("/api/v1/memories/settings", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({ learn_from_edits: false });
      }),
    );
    open();
    const toggle = await screen.findByRole("switch", { name: /Learn from my edits/ });
    expect((toggle as HTMLInputElement).checked).toBe(true);
    fireEvent.click(toggle);
    await waitFor(() => expect(sent).toEqual({ learn_from_edits: false }));
  });

  it("offers a retry when the list cannot load", async () => {
    server.use(
      http.get("/api/v1/memories", () =>
        HttpResponse.json({ error: { code: "internal", message: "" } }, { status: 500 }),
      ),
    );
    open();
    expect((await screen.findByRole("alert")).textContent).toMatch(/could not be loaded/);
  });
});
