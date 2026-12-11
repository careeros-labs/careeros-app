import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it } from "vitest";

import { makeMail, CONNECTED } from "../../mocks/mail";
import { renderScreens, server } from "../../mocks/test-server";
import { makeTracked } from "../../mocks/track";
import { InboxPage } from "./inbox-page";

const vendor = makeMail({
  id: "m-vendor",
  from_address: "anita@nexora.example",
  subject: "Data Engineer, Dallas",
  category: "recruiter_outreach",
  kind: "vendor_requirement",
  application: null,
  understood: { tax_terms: { value: [] }, pay: null, end_client: { value: "Fenwick" } },
});

// The mail as the server holds it: Track links it, Undo unlinks it.
let linked = false;
function serve(trackStatus = 200, outcome: Parameters<typeof makeTracked>[1] = "tracked") {
  const now = () => {
    const tracked = makeTracked(vendor, outcome);
    return linked ? { ...vendor, application: tracked.application } : vendor;
  };
  server.use(
    http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)),
    http.get("/api/v1/mail/messages/:id", () => HttpResponse.json({ ...now(), body: "Hello" })),
    http.get("/api/v1/mail/messages", () =>
      HttpResponse.json({ items: [now()], next_cursor: null }),
    ),
    http.post("/api/v1/mail/messages/:id/track", () => {
      if (trackStatus !== 200) {
        const code = trackStatus === 422 ? "mail_has_no_job" : "internal";
        return HttpResponse.json({ error: { code, message: "x" } }, { status: trackStatus });
      }
      linked = true;
      return HttpResponse.json(makeTracked(vendor, outcome));
    }),
    http.delete("/api/v1/mail/messages/:id/track", () => {
      linked = false;
      return HttpResponse.json(now());
    }),
  );
}

describe("Track this job", () => {
  beforeEach(() => {
    localStorage.clear();
    linked = false;
  });

  it("one click shows what was read, with the mail's words, and Open application", async () => {
    serve();
    renderScreens({ "/inbox": InboxPage }, "/inbox?mail=m-vendor");
    const button = await screen.findByRole("button", { name: "Track this job" });
    expect(button.className).toContain("min-h-11");
    fireEvent.click(button);
    const done = await screen.findByRole("status", { name: "Tracked" });
    expect(within(done).getByText("Tracked")).toBeTruthy();
    expect(within(done).getByText(/Saved as Screening/)).toBeTruthy();
    const facts = within(done).getByLabelText("Job read from the mail");
    expect(within(facts).getByText("Fenwick")).toBeTruthy();
    expect(within(facts).getByText(/End client: Fenwick/)).toBeTruthy();
    expect(within(facts).getByText("From $65/hr")).toBeTruthy();
    // The mail did not state a place, a work mode or tax terms: those rows stay empty.
    expect(within(facts).getAllByText("Not stated in the mail")).toHaveLength(3);
    expect(within(done).getByRole("link", { name: "Open application" })).toBeTruthy();
    // The panel stays after the list refreshes with the mail now linked.
    await waitFor(() => expect(screen.getByRole("status", { name: "Tracked" })).toBeTruthy());
  });

  it("says when the job or opening was already tracked, so nothing was copied", async () => {
    serve(200, "same_opening");
    renderScreens({ "/inbox": InboxPage }, "/inbox?mail=m-vendor");
    fireEvent.click(await screen.findByRole("button", { name: "Track this job" }));
    expect(await screen.findByText(/no copy was made/)).toBeTruthy();
  });

  it("Undo takes it back and the button returns", async () => {
    serve();
    renderScreens({ "/inbox": InboxPage }, "/inbox?mail=m-vendor");
    fireEvent.click(await screen.findByRole("button", { name: "Track this job" }));
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    expect(await screen.findByRole("button", { name: "Track this job" })).toBeTruthy();
    expect(screen.queryByRole("status", { name: "Tracked" })).toBeNull();
    expect(linked).toBe(false);
  });

  it("a mail that is already linked shows only Open application", async () => {
    linked = true;
    serve();
    renderScreens({ "/inbox": InboxPage }, "/inbox?mail=m-vendor");
    expect(await screen.findByRole("link", { name: "Open application" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Track this job" })).toBeNull();
  });

  it("an error says so in plain words and the button stays", async () => {
    serve(500);
    renderScreens({ "/inbox": InboxPage }, "/inbox?mail=m-vendor");
    fireEvent.click(await screen.findByRole("button", { name: "Track this job" }));
    expect((await screen.findByRole("alert")).textContent).toContain("That did not work");
    expect(screen.getByRole("button", { name: "Track this job" })).toBeTruthy();
  });

  it("no job read from the mail points to pasting it", async () => {
    serve(422);
    renderScreens({ "/inbox": InboxPage }, "/inbox?mail=m-vendor");
    fireEvent.click(await screen.findByRole("button", { name: "Track this job" }));
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByRole("link", { name: "Paste the job instead" })).toBeTruthy();
  });
});
