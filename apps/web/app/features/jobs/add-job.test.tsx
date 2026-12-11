import type { JobCaptureIn } from "@careeros/api-client";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeJob, searchPage, toCard } from "../../mocks/jobs";
import { openJobs, searchReturns, server } from "./test-setup";

const LINK = "https://jobs.example.com/lakeside/42";
const TEXT = "Python Developer\nLakeside Talent Partners\n<script>alert(1)</script> C2C $70/hr";
const added = toCard(
  makeJob({ id: "0193b0a0-0000-7000-8000-00000000a0aa", title: "Python Developer" }),
);

async function openDialog() {
  searchReturns(searchPage([]));
  openJobs("/jobs");
  fireEvent.click(await screen.findByRole("button", { name: "Add a job" }));
  return screen.getByRole("dialog", { name: "Add a job" });
}

function fill(dialog: HTMLElement, link: string, text = "") {
  fireEvent.change(within(dialog).getByLabelText("Job link"), { target: { value: link } });
  fireEvent.change(within(dialog).getByLabelText(/Job text/), { target: { value: text } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Add job" }));
}

function captureAnswers(answer: () => Response | Promise<Response>) {
  const sent: JobCaptureIn[] = [];
  server.use(
    http.post("/api/v1/jobs/capture", async ({ request }) => {
      sent.push((await request.json()) as JobCaptureIn);
      return answer();
    }),
  );
  return sent;
}

describe("Add a job", () => {
  it("asks for a link first and sends nothing without one", async () => {
    const sent = captureAnswers(() => HttpResponse.json(added, { status: 201 }));
    const dialog = await openDialog();

    fill(dialog, "", TEXT);
    const link = within(dialog).getByLabelText("Job link");
    expect(within(dialog).getByText("Paste the job's link.")).toBeTruthy();
    expect(link.getAttribute("aria-invalid")).toBe("true");

    fill(dialog, "javascript:alert(1)", TEXT);
    expect(
      within(dialog).getByText("Use a link that starts with https:// or http://."),
    ).toBeTruthy();
    expect(sent).toEqual([]);
  });

  it("sends the link and the pasted text, shows Adding, then a link to the new job", async () => {
    let answer = () => {};
    const held = new Promise<void>((done) => (answer = done));
    const sent = captureAnswers(() => held.then(() => HttpResponse.json(added, { status: 201 })));
    const dialog = await openDialog();

    fill(dialog, LINK, TEXT);
    expect(await within(dialog).findByRole("button", { name: "Adding…" })).toHaveProperty(
      "disabled",
      true,
    );
    answer();

    const done = await within(dialog).findByRole("link", { name: "Open Python Developer" });
    expect(done.getAttribute("href")).toBe(`/jobs/${added.id}`);
    expect(sent).toEqual([{ url: LINK, text: TEXT }]);
    // The pasted text never becomes HTML.
    expect(dialog.querySelector("script")).toBeNull();
  });

  it("leaves out empty text, and says to paste the text when the page cannot be read", async () => {
    const sent = captureAnswers(() =>
      HttpResponse.json({ error: { code: "page_not_readable", message: "" } }, { status: 422 }),
    );
    const dialog = await openDialog();

    fill(dialog, LINK);
    expect(
      await within(dialog).findByText("We could not read that page. Paste the job text instead."),
    ).toBeTruthy();
    expect(sent).toEqual([{ url: LINK }]);
  });

  it("explains a link the server will not take, and a busy hour", async () => {
    let code = "url_not_allowed";
    captureAnswers(() => HttpResponse.json({ error: { code, message: "" } }, { status: 422 }));
    const dialog = await openDialog();

    fill(dialog, "http://10.0.0.1/job", TEXT);
    expect(
      await within(dialog).findByText("That link cannot be used. Use a public web address."),
    ).toBeTruthy();

    code = "rate_limited";
    fill(dialog, LINK, TEXT);
    expect(
      await within(dialog).findByText("You added many jobs this hour. Wait a bit, then try again."),
    ).toBeTruthy();
  });

  it("saves the added job to Applications", async () => {
    captureAnswers(() => HttpResponse.json(added, { status: 201 }));
    const saved: unknown[] = [];
    server.use(
      http.post("/api/v1/applications", async ({ request }) => {
        saved.push(await request.json());
        return HttpResponse.json({}, { status: 201 });
      }),
    );
    const dialog = await openDialog();

    fill(dialog, LINK, TEXT);
    fireEvent.click(await within(dialog).findByRole("button", { name: "Save Python Developer" }));
    expect(await within(dialog).findByText("Saved")).toBeTruthy();
    expect(saved).toEqual([{ job_id: added.id }]);
  });
});
