import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it } from "vitest";

import { makeMail, CONNECTED } from "../../mocks/mail";
import { renderScreens, server } from "../../mocks/test-server";
import { InboxPage } from "./inbox-page";

const offer = makeMail({
  id: "m-offer",
  from_address: "marcus@pinecrest.example",
  subject: "Offer details",
  category: "offer",
});
const receipt = makeMail({
  id: "m-receipt",
  from_address: "hr@fenwick.example",
  subject: "Your profile was received",
  category: "confirmation",
  application: null,
});
const vendor = makeMail({
  id: "m-vendor",
  from_address: "anita@nexora.example",
  from_name: "Anita Rao",
  subject: "Data Engineer, Dallas",
  category: "recruiter_outreach",
  kind: "vendor_requirement",
  application: null,
  // Only the end client was read: no pay, no terms.
  understood: { tax_terms: { value: [] }, pay: null, end_client: { value: "Fenwick" } },
});

// What the screens asked the API to mark done or undo, like the server: done mail is left out.
let doneCalls: string[] = [];

function connected(detail: Record<string, unknown> = {}) {
  const done = new Set<string>();
  server.use(
    http.put("/api/v1/mail/messages/:id/done", ({ params }) => {
      doneCalls.push(`done ${String(params.id)}`);
      done.add(String(params.id));
      return HttpResponse.json({ ...offer, done_at: "2026-12-10T15:00:00Z" });
    }),
    http.delete("/api/v1/mail/messages/:id/done", ({ params }) => {
      doneCalls.push(`undo ${String(params.id)}`);
      done.delete(String(params.id));
      return HttpResponse.json(offer);
    }),
    http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)),
    http.get("/api/v1/mail/messages/:id", ({ params }) =>
      HttpResponse.json({
        ...[offer, receipt, vendor].find((m) => m.id === params.id),
        body: "Hello",
        ...detail,
      }),
    ),
    http.get("/api/v1/mail/messages", () =>
      HttpResponse.json({
        items: [offer, receipt, vendor].filter((m) => !done.has(m.id)),
        next_cursor: null,
      }),
    ),
  );
}

const pressE = () => fireEvent.keyDown(document.activeElement ?? document.body, { key: "e" });

describe("Inbox two panes (v4.1)", () => {
  beforeEach(() => {
    localStorage.clear();
    doneCalls = [];
  });

  it("shows the list and the open mail side by side, and marks the open row", async () => {
    connected();
    renderScreens({ "/inbox": InboxPage }, "/inbox?mail=m-offer");
    expect(await screen.findByRole("region", { name: "Open mail" })).toBeTruthy();
    const current = (await screen.findAllByRole("link", { name: "Offer details" })).find(
      (a) => a.getAttribute("aria-current") === "true",
    );
    expect(current).toBeTruthy();
  });

  it("on a phone the back link returns to the list (and is the only way back)", async () => {
    connected();
    renderScreens({ "/inbox": InboxPage }, "/inbox?mail=m-offer");
    const back = await screen.findByRole("link", { name: "Back to the list" });
    // The list column and the chips hide while reading on a phone; the back link is 44 px there.
    expect(back.className).toContain("min-h-11");
    expect(back.className).toContain("md:hidden");
    expect(screen.getByRole("group", { name: "Show" }).className).toContain("max-md:hidden");
    fireEvent.click(back);
    await waitFor(() => expect(screen.queryByRole("region", { name: "Open mail" })).toBeNull());
    expect(screen.getByRole("group", { name: "Show" }).className).not.toContain("max-md:hidden");
  });

  it("Needs you keeps only mail that waits for the person", async () => {
    connected();
    renderScreens({ "/inbox": InboxPage }, "/inbox");
    // The offer needs a decision; the receipt does not.
    fireEvent.click(await screen.findByRole("button", { name: "Needs you (1)" }));
    await waitFor(() => expect(screen.queryByText("Your profile was received")).toBeNull());
    expect(screen.getByText("Offer details")).toBeTruthy();
  });

  it("E marks the chosen mail done, with an Undo that brings it back", async () => {
    connected();
    renderScreens({ "/inbox": InboxPage }, "/inbox");
    const link = await screen.findByRole("link", { name: "Offer details" });
    link.focus();
    pressE();
    await waitFor(() => expect(screen.queryByText("Offer details")).toBeNull());
    // Kept by the API, so Done holds on every device; Gmail is not changed.
    await waitFor(() => expect(doneCalls).toEqual(["done m-offer"]));
    fireEvent.click(screen.getByRole("button", { name: /^Undo/ }));
    expect(await screen.findByText("Offer details")).toBeTruthy();
    expect(doneCalls).toEqual(["done m-offer", "undo m-offer"]);
  });

  it("J moves to the next mail's link, K back", async () => {
    connected();
    renderScreens({ "/inbox": InboxPage }, "/inbox");
    // "All" groups the mail: news first (offer, receipt), vendor mail first of all.
    await screen.findByText("Offer details");
    const links = screen.getAllByRole("link").filter((a) => a.closest("[data-list-item]"));
    links[0]!.focus();
    fireEvent.keyDown(document.activeElement!, { key: "j" });
    expect(document.activeElement).toBe(links[1]);
    fireEvent.keyDown(document.activeElement!, { key: "k" });
    expect(document.activeElement).toBe(links[0]);
  });

  it("Done on the open mail hides it and opens the next one", async () => {
    connected();
    renderScreens({ "/inbox": InboxPage }, "/inbox?mail=m-vendor");
    const pane = await screen.findByRole("region", { name: "Open mail" });
    fireEvent.click(await within(pane).findByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByText("Data Engineer, Dallas")).toBeNull());
    expect(await screen.findByRole("region", { name: "Open mail" })).toBeTruthy();
  });

  it("Deal facts lists only what the API read, each with its label, and no Reply draft without one", async () => {
    connected();
    renderScreens({ "/inbox": InboxPage }, "/inbox?mail=m-vendor");
    const facts = await screen.findByRole("region", { name: "Deal facts" });
    expect(within(facts).getByText("End client")).toBeTruthy();
    expect(within(facts).getByText("Fenwick")).toBeTruthy();
    expect(within(facts).getByText("Fairly sure")).toBeTruthy();
    expect(within(facts).queryByText("Rate")).toBeNull();
    expect(within(facts).queryByText("Tax terms")).toBeNull();
    expect(screen.getByText(/Nothing is sent/)).toBeTruthy();
  });

  it("shows the sender's own name with the address, and only the address when there is none", async () => {
    connected();
    renderScreens({ "/inbox": InboxPage }, "/inbox?mail=m-vendor");
    const pane = await screen.findByRole("region", { name: "Open mail" });
    expect(await within(pane).findByText("Anita Rao")).toBeTruthy();
    expect(pane.textContent).toContain("anita@nexora.example");
    expect((await screen.findAllByText("marcus@pinecrest.example")).length).toBeGreaterThan(0);
  });

  it("shows the address when the pointer rests on the name in the list", async () => {
    connected();
    renderScreens({ "/inbox": InboxPage }, "/inbox");
    const names = await screen.findAllByText("Anita Rao");
    expect(names.map((n) => n.getAttribute("title"))).toContain("anita@nexora.example");
  });

  it("Deal facts show each fact with how sure it is and the mail's own line", async () => {
    connected({
      deal_facts: [
        {
          name: "location",
          value: "Charlotte, NC",
          quote: "Location: Charlotte, NC",
          certainty: "fairly_sure",
        },
        { name: "start", value: "ASAP", quote: "Start Date: ASAP", certainty: "fairly_sure" },
      ],
    });
    renderScreens({ "/inbox": InboxPage }, "/inbox?mail=m-vendor");
    const facts = await screen.findByRole("region", { name: "Deal facts" });
    expect(within(facts).getByText("Location")).toBeTruthy();
    expect(within(facts).getByText("Charlotte, NC")).toBeTruthy();
    expect(within(facts).getByText("Start")).toBeTruthy();
    expect(facts.textContent).toContain("“Location: Charlotte, NC”");
    expect(within(facts).getAllByText("Fairly sure")).toHaveLength(2);
  });

  it("Track goes to the existing paste flow, or to Applications when already linked", async () => {
    connected();
    renderScreens({ "/inbox": InboxPage }, "/inbox?mail=m-vendor");
    const track = await screen.findByRole("link", { name: "Track" });
    expect(track.getAttribute("href")).toBe("/jobs/paste");
  });
});
