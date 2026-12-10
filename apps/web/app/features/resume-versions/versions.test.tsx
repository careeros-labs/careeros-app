import type { PinIn, VersionOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";

import { makeDocument } from "../../mocks/tailor";
import { renderScreens, server } from "../../mocks/test-server";
import { PrintPage } from "./print-page";
import { VersionsPage } from "./versions-page";

const ID = makeDocument().id;
const version: VersionOut = {
  document_id: ID,
  job_id: makeDocument().job_id,
  job_title: "Data Engineer",
  company: "Example Health",
  end_client: "Example Bank",
  status: "approved",
  approved_at: "2026-12-09T10:00:00Z",
  pinned_for: [],
};

/** The versions list with pin and unpin kept in memory, like the API. */
function versionsApi(start: VersionOut[]) {
  let items = start;
  const asked: string[] = [];
  server.use(
    http.get("/api/v1/resume-versions", () => HttpResponse.json({ items, next_cursor: null })),
    http.put("/api/v1/documents/:id/pin", async ({ request, params }) => {
      const { on } = (await request.json()) as PinIn;
      asked.push(`pin ${on}`);
      items = items.map((v) => (v.document_id === params.id ? { ...v, pinned_for: [on] } : v));
      return HttpResponse.json({ document_id: params.id, on, name: "Example Health" });
    }),
    http.delete("/api/v1/documents/:id/pin/:on", ({ params }) => {
      asked.push(`unpin ${String(params.on)}`);
      items = items.map((v) => ({ ...v, pinned_for: [] }));
      return new HttpResponse(null, { status: 204 });
    }),
  );
  return asked;
}

const open = () => renderScreens({ "/me/versions": VersionsPage }, "/me/versions");

describe("Resume versions", () => {
  it("co_tlr_09_each_version_offers_word_print_and_pins", async () => {
    versionsApi([version]);
    open();
    const row = (await screen.findByRole("heading", { name: "Data Engineer" })).closest("li")!;
    expect(row.textContent).toContain("Example Health · end client Example Bank · Approved Dec 9");
    expect(within(row).getByRole("link", { name: "Download Word" }).getAttribute("href")).toBe(
      `/api/v1/documents/${ID}/docx`,
    );
    expect(
      within(row).getByRole("link", { name: "Word (consultant layout)" }).getAttribute("href"),
    ).toBe(`/api/v1/documents/${ID}/docx?layout=consultant`);
    expect(within(row).getByRole("link", { name: "Print / PDF" }).getAttribute("href")).toBe(
      `/me/versions/${ID}/print`,
    );
    expect(within(row).getByRole("button", { name: "Pin for Example Bank" })).toBeTruthy();
  });

  it("co_tlr_14_pin_for_the_company_then_unpin", async () => {
    const asked = versionsApi([version]);
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Pin for Example Health" }));
    const unpin = await screen.findByRole("button", { name: "Unpin for Example Health" });
    expect(unpin.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText("Pinned for Example Health")).toBeTruthy();
    fireEvent.click(unpin);
    await screen.findByRole("button", { name: "Pin for Example Health" });
    expect(asked).toEqual(["pin company", "unpin company"]);
  });

  it("co_tlr_10_empty_list_says_how_to_get_one", async () => {
    versionsApi([]);
    open();
    expect(await screen.findByText(/None yet/)).toBeTruthy();
  });

  it("co_tlr_10_a_load_error_offers_a_retry", async () => {
    server.use(
      http.get("/api/v1/resume-versions", () =>
        HttpResponse.json({ error: { code: "internal", message: "" } }, { status: 500 }),
      ),
    );
    open();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Your resume versions could not be loaded.");
  });
});

describe("Print view", () => {
  it("co_tlr_09_shows_only_the_approved_lines_and_prints", async () => {
    const approved = makeDocument({ status: "approved", version: 2 });
    server.use(http.get(`/api/v1/documents/${ID}`, () => HttpResponse.json(approved)));
    const print = vi.fn<() => void>();
    vi.stubGlobal("print", print);
    renderScreens({ "/me/versions/:documentId/print": PrintPage }, `/me/versions/${ID}/print`);
    fireEvent.click(await screen.findByRole("button", { name: "Print / Save as PDF" }));
    await waitFor(() => expect(print).toHaveBeenCalledOnce());
    const shown = screen.getAllByText(/./, { selector: "main > p" }).map((p) => p.textContent);
    expect(shown).toEqual(approved.lines.map((line) => line.text));
    vi.unstubAllGlobals();
  });
});
