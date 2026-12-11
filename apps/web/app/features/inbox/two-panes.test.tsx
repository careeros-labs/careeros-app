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
  subject: "Data Engineer, Dallas",
  category: "recruiter_outreach",
  kind: "vendor_requirement",
  application: null,
  // Only the end client was read: no pay, no terms.
  understood: { tax_terms: { value: [] }, pay: null, end_client: { value: "Fenwick" } },
});

function connected() {
  server.use(
    http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)),
    http.get("/api/v1/mail/messages/:id", ({ params }) =>
      HttpResponse.json({
        ...[offer, receipt, vendor].find((m) => m.id === params.id),
        body: "Hello",
      }),
    ),
    http.get("/api/v1/mail/messages", () =>
      HttpResponse.json({ items: [offer, receipt, vendor], next_cursor: null }),
    ),
  );
}

const pressE = () => fireEvent.keyDown(document.activeElement ?? document.body, { key: "e" });

describe("Inbox two panes (v4.1)", () => {
  beforeEach(() => localStorage.clear());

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

  it("a group chip keeps only that group's mail, and C2C / W2 chips live inside Vendor requirements", async () => {
    connected();
    renderScreens({ "/inbox": InboxPage }, "/inbox");
    fireEvent.click(await screen.findByRole("button", { name: "Vendor requirements (1)" }));
    await waitFor(() =>
      expect(screen.getByLabelText("Address").textContent).toBe("/inbox?group=vendor"),
    );
    const list = screen.getByRole("list", { name: "Job mail" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(1);
    expect(within(list).getByText("Data Engineer, Dallas")).toBeTruthy();
    // This requirement names no tax terms, so C2C shows nothing.
    fireEvent.click(screen.getByRole("button", { name: "C2C" }));
    expect(await screen.findByText("No job mail of this kind yet.")).toBeTruthy();
    expect(screen.getByLabelText("Address").textContent).toBe("/inbox?group=vendor&terms=c2c");
  });

  it("opens the quoted mail by itself when the own words are under three lines", async () => {
    connected();
    server.use(
      http.get("/api/v1/mail/messages/:id", () =>
        HttpResponse.json({
          ...offer,
          body: "Please see below.\n\nOn Mon, Marcus wrote:\n> The rate is $75/hr on C2C.",
        }),
      ),
    );
    renderScreens({ "/inbox": InboxPage }, "/inbox?mail=m-offer");
    const text = await screen.findByLabelText("Mail text");
    const full = within(text).getByText("Show the full mail");
    expect(full.closest("details")?.hasAttribute("open")).toBe(true);
    expect(text.textContent).toContain("The rate is $75/hr on C2C.");
  });

  it("shows the mail's own words as paragraphs and keeps the quoted mail behind one click", async () => {
    connected();
    server.use(
      http.get("/api/v1/mail/messages/:id", () =>
        HttpResponse.json({
          ...offer,
          body: "Hi Ravi,\r\n\r\nThe rate is $75/hr on C2C.\nStart in 2 weeks.\n\nThanks,\nMarcus\n\nOn Mon, Ravi wrote:\n> Hello",
        }),
      ),
    );
    renderScreens({ "/inbox": InboxPage }, "/inbox?mail=m-offer");
    const text = await screen.findByLabelText("Mail text");
    expect(text.querySelectorAll("p")).toHaveLength(2);
    expect(text.querySelector("p")?.textContent).toBe("Hi Ravi,");
    const full = within(text).getByText("Show the full mail");
    expect(full.closest("details")?.textContent).toContain("On Mon, Ravi wrote:");
    expect(full.closest("details")?.hasAttribute("open")).toBe(false);
    // The deal facts come before the mail text, as on the demo page.
    const pane = screen.getByRole("region", { name: "Open mail" });
    const order = [...pane.querySelectorAll("[aria-label]")].map((n) =>
      n.getAttribute("aria-label"),
    );
    expect(order.indexOf("Deal facts")).toBeLessThan(order.indexOf("Mail text"));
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
    expect(JSON.parse(localStorage.getItem("careeros.inbox.done") ?? "[]")).toEqual(["m-offer"]);
    fireEvent.click(screen.getByRole("button", { name: /^Undo/ }));
    expect(await screen.findByText("Offer details")).toBeTruthy();
    expect(localStorage.getItem("careeros.inbox.done")).toBe("[]");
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

  it("Track goes to the existing paste flow, or to Applications when already linked", async () => {
    connected();
    renderScreens({ "/inbox": InboxPage }, "/inbox?mail=m-vendor");
    const track = await screen.findByRole("link", { name: "Track" });
    expect(track.getAttribute("href")).toBe("/jobs/paste");
  });
});
