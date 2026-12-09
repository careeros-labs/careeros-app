import type { JournalEntryOut, JournalListOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { JournalPage } from "./journal-page";

function entry(id: string, text: string, day: number): JournalEntryOut {
  const at = `2026-12-${String(day).padStart(2, "0")}T15:00:00Z`;
  return { id, text, created_at: at, updated_at: at };
}

const older = entry("0193b0a0-0000-7000-8000-0000000000e1", "Two vendor calls. Tired.", 8);
const newer = entry("0193b0a0-0000-7000-8000-0000000000e2", "<b>Learned</b> to ask first.", 9);

function listReturns(...answers: (JournalListOut | number)[]) {
  let call = 0;
  server.use(
    http.get("/api/v1/journal", () => {
      const answer = answers[Math.min(call++, answers.length - 1)];
      return typeof answer === "number"
        ? HttpResponse.json({ error: { code: "internal", message: "" } }, { status: answer })
        : HttpResponse.json(answer);
    }),
  );
}

function open() {
  return renderScreens({ "/me/journal": JournalPage }, "/me/journal");
}

function crisisLine() {
  return screen.getByText(/call or text/i).closest("footer");
}

describe("Private journal", () => {
  it("shows the entries newest first as plain text, with the 988 line", async () => {
    listReturns({ items: [newer, older], next_cursor: null });
    open();

    const list = await screen.findByRole("list", { name: "Entries" });
    expect(
      within(list)
        .getAllByRole("listitem")
        .map((li) => li.querySelector("p")?.textContent),
    ).toEqual(["<b>Learned</b> to ask first.", "Two vendor calls. Tired."]);
    expect(list.querySelector("b")).toBeNull();
    expect(within(list).getAllByRole("listitem")[0]?.querySelector("time")?.dateTime).toBe(
      newer.created_at,
    );
    expect(crisisLine()?.querySelector('a[href="tel:988"]')).toBeTruthy();
  });

  it("says there are no entries yet, and keeps the 988 line", async () => {
    listReturns({ items: [], next_cursor: null });
    open();
    expect(await screen.findByText("No entries yet. Write the first one above.")).toBeTruthy();
    expect(crisisLine()).toBeTruthy();
  });

  it("says the journal could not load, tries again, and keeps the 988 line", async () => {
    listReturns(500, { items: [older], next_cursor: null });
    open();
    expect(await screen.findByText("Your journal could not be loaded.")).toBeTruthy();
    expect(crisisLine()).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Two vendor calls. Tired.")).toBeTruthy();
  });

  it("saves a new entry, asks for words first, and keeps the text when saving fails", async () => {
    listReturns({ items: [], next_cursor: null });
    const sent: unknown[] = [];
    let fail = true;
    server.use(
      http.post("/api/v1/journal", async ({ request }) => {
        sent.push(await request.json());
        if (fail)
          return HttpResponse.json({ error: { code: "internal", message: "" } }, { status: 500 });
        return HttpResponse.json(older, { status: 201 });
      }),
    );
    open();
    const box = await screen.findByRole("textbox", { name: "Today's entry" });

    fireEvent.click(screen.getByRole("button", { name: "Save entry" }));
    expect(await screen.findByText("Write something first.")).toBeTruthy();
    expect(sent).toEqual([]);

    fireEvent.change(box, { target: { value: "Two vendor calls. Tired." } });
    fireEvent.click(screen.getByRole("button", { name: "Save entry" }));
    expect(await screen.findByText("Could not save. Try again.")).toBeTruthy();
    expect((box as HTMLTextAreaElement).value).toBe("Two vendor calls. Tired.");

    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Save entry" }));
    await waitFor(() => expect((box as HTMLTextAreaElement).value).toBe(""));
    expect(sent).toEqual([
      { text: "Two vendor calls. Tired." },
      { text: "Two vendor calls. Tired." },
    ]);
  });

  it("edits an entry in place", async () => {
    listReturns({ items: [older], next_cursor: null });
    const sent: unknown[] = [];
    server.use(
      http.patch(`/api/v1/journal/${older.id}`, async ({ request }) => {
        sent.push(await request.json());
        return HttpResponse.json({ ...older, text: "Rested now." });
      }),
    );
    open();
    fireEvent.click(await screen.findByRole("button", { name: /^Edit the entry from/ }));
    const box = screen.getByRole("textbox", { name: "Edit the entry" });
    expect((box as HTMLTextAreaElement).value).toBe("Two vendor calls. Tired.");
    fireEvent.change(box, { target: { value: "Rested now." } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(sent).toEqual([{ text: "Rested now." }]));
  });

  it("deletes an entry only after a second, clear question", async () => {
    listReturns({ items: [older], next_cursor: null }, { items: [], next_cursor: null });
    let deleted = 0;
    server.use(
      http.delete(`/api/v1/journal/${older.id}`, () => {
        deleted += 1;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    open();
    fireEvent.click(await screen.findByRole("button", { name: /^Delete the entry from/ }));
    expect(screen.getByText("Delete this entry for good?")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Keep it" }));
    expect(deleted).toBe(0);

    fireEvent.click(screen.getByRole("button", { name: /^Delete the entry from/ }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, delete" }));
    expect(await screen.findByText("No entries yet. Write the first one above.")).toBeTruthy();
    expect(deleted).toBe(1);
  });
});
