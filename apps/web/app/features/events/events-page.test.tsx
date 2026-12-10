import type { HiringEventOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { EventsPage } from "./events-page";

// Fictional events for the tests only.
function event(over: Partial<HiringEventOut>): HiringEventOut {
  return {
    id: null,
    title: "City tech job fair",
    on: "2027-01-14",
    place: null,
    online: false,
    url: null,
    source: "typed",
    source_text: "You added it",
    mail_id: null,
    job_id: null,
    ...over,
  };
}

const TYPED = event({
  id: "0193b0a0-0000-7000-8000-0000000000a1",
  place: "Convention center",
  url: "https://events.example.com/fair",
});
const FROM_JOB = event({
  title: "Hiring event: Data Engineer",
  on: "2027-01-20",
  source: "job",
  source_text: "Job post: Data Engineer",
  job_id: "0193b0a0-0000-7000-8000-0000000000b2",
});
const FROM_MAIL = event({
  title: "Job fair: dates to follow",
  on: null,
  online: true,
  source: "mail",
  source_text: "Mail from recruiting@example.com",
  mail_id: "0193b0a0-0000-7000-8000-0000000000c3",
});

function fake(items: HiringEventOut[]) {
  const sent: { what: string; body: unknown }[] = [];
  server.use(
    http.get("/api/v1/events", () => HttpResponse.json({ items })),
    http.post("/api/v1/events", async ({ request }) => {
      sent.push({ what: "add", body: await request.json() });
      return HttpResponse.json(TYPED, { status: 201 });
    }),
    http.delete("/api/v1/events/:id", ({ params }) => {
      sent.push({ what: `delete ${params.id}`, body: null });
      return new HttpResponse(null, { status: 204 });
    }),
  );
  return sent;
}

function open() {
  return renderScreens({ "/events": EventsPage }, "/events");
}

describe("Events radar", () => {
  it("lists events with their day, place and where they came from", async () => {
    fake([TYPED, FROM_JOB, FROM_MAIL]);
    open();
    const list = await screen.findByRole("list", { name: "Coming up" });
    const [typed, job, mail] = within(list).getAllByRole("listitem");
    expect(typed!.textContent).toContain("Thu, Jan 14, 2027 · Convention center");
    expect(
      within(typed!)
        .getByRole("link", { name: /Event page/ })
        .getAttribute("href"),
    ).toBe("https://events.example.com/fair");
    expect(
      within(job!).getByRole("link", { name: "Job post: Data Engineer" }).getAttribute("href"),
    ).toBe("/jobs/0193b0a0-0000-7000-8000-0000000000b2");
    expect(within(job!).queryByRole("button")).toBeNull();
    expect(mail!.textContent).toContain("Day not given: check the source · Online");
    expect(mail!.textContent).toContain("Mail from recruiting@example.com");
    expect(within(mail!).queryByRole("link")).toBeNull();
  });

  it("adds an event, and removes a typed one only after a second click", async () => {
    const sent = fake([TYPED]);
    open();
    const form = await screen.findByRole("form", { name: "Add an event" });
    fireEvent.click(within(form).getByRole("button", { name: "Add event" }));
    expect(await within(form).findByText("Write the event name and pick its day.")).toBeTruthy();
    fireEvent.change(within(form).getByLabelText("Name"), { target: { value: "Python meetup" } });
    fireEvent.change(within(form).getByLabelText("Day"), { target: { value: "2027-02-03" } });
    fireEvent.click(within(form).getByRole("checkbox", { name: "It is online" }));
    fireEvent.click(within(form).getByRole("button", { name: "Add event" }));
    await waitFor(() =>
      expect(sent).toEqual([
        { what: "add", body: { title: "Python meetup", on: "2027-02-03", online: true } },
      ]),
    );
    const list = screen.getByRole("list", { name: "Coming up" });
    fireEvent.click(within(list).getByRole("button", { name: "Remove" }));
    expect(sent).toHaveLength(1);
    fireEvent.click(within(list).getByRole("button", { name: "Yes, remove" }));
    await waitFor(() => expect(sent.at(-1)).toEqual({ what: `delete ${TYPED.id}`, body: null }));
  });

  it("says when nothing is coming up", async () => {
    fake([]);
    open();
    expect(await screen.findByText("No upcoming events yet. Add one below.")).toBeTruthy();
  });
});
