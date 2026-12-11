import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { PastePage } from "./paste-page";

const JOB = "0193b0a0-0000-7000-8000-00000000a0b1";

function answer(status: number, body: object) {
  const sent: unknown[] = [];
  server.use(
    http.post("/api/v1/pasted-jobs", async ({ request }) => {
      sent.push(await request.json());
      return HttpResponse.json(body, { status });
    }),
  );
  return sent;
}

function paste(text: string, from = "telegram") {
  renderScreens({ "/jobs/paste": PastePage }, "/jobs/paste");
  fireEvent.change(screen.getByLabelText("The post, as you copied it"), {
    target: { value: text },
  });
  fireEvent.change(screen.getByLabelText("Copied from"), { target: { value: from } });
  fireEvent.click(screen.getByRole("button", { name: "Save as a private job" }));
}

describe("Paste a job post", () => {
  it("tells someone with a job email to paste it here", () => {
    renderScreens({ "/jobs/paste": PastePage }, "/jobs/paste");
    expect(screen.getByText(/job email/)).toBeTruthy();
  });

  it("saves the post as a private job and links to it", async () => {
    const sent = answer(201, { job_id: JOB, created: true, title: "Java Developer" });
    paste("Role: Java Developer\nRate: $65/hr C2C");
    const link = await screen.findByRole("link", { name: "Open Java Developer" });
    expect(link.getAttribute("href")).toBe(`/jobs/${JOB}`);
    expect(sent).toEqual([{ text: "Role: Java Developer\nRate: $65/hr C2C", from: "telegram" }]);
    expect(screen.getByText(/Saved as a private job/)).toBeTruthy();
  });

  it("says when the same post was saved before", async () => {
    answer(200, { job_id: JOB, created: false, title: "Java Developer" });
    paste("Role: Java Developer\nRate: $65/hr C2C", "whatsapp");
    expect(await screen.findByText(/You saved this post before/)).toBeTruthy();
  });

  it("explains when no job could be read", async () => {
    answer(422, { error: { code: "no_job_found", message: "x" } });
    paste("Good morning everyone!");
    expect(await screen.findByText(/No job could be read from that text/)).toBeTruthy();
  });

  it("does not send an empty box", async () => {
    const sent = answer(201, { job_id: JOB, created: true, title: "x" });
    paste("   ");
    expect(await screen.findByText("Paste the post first.")).toBeTruthy();
    await waitFor(() => expect(sent).toEqual([]));
  });

  describe("a link alone", () => {
    const LINK = "https://boards.greenhouse.io/acme/jobs/4242";
    const card = { id: JOB, title: "Platform Engineer" };

    function capture(status: number, body: object) {
      const sent: unknown[] = [];
      let release = () => {};
      const held = new Promise<void>((done) => (release = done));
      server.use(
        http.post("/api/v1/jobs/capture", async ({ request }) => {
          sent.push(await request.json());
          await held;
          return HttpResponse.json(body, { status });
        }),
      );
      return { sent, release };
    }

    it("reads the page: says Reading the page, then links to the job", async () => {
      const { sent, release } = capture(201, card);
      paste(`  ${LINK}  `);
      expect(await screen.findByText("Reading the page…")).toBeTruthy();
      release();
      const link = await screen.findByRole("link", { name: "Open Platform Engineer" });
      expect(link.getAttribute("href")).toBe(`/jobs/${JOB}`);
      expect(sent).toEqual([{ url: LINK }]);
    });

    it("says to paste the text when the page cannot be read", async () => {
      const { release } = capture(422, { error: { code: "page_not_readable", message: "x" } });
      paste(LINK);
      release();
      expect(
        await screen.findByText("We could not read that page. Paste the job text instead."),
      ).toBeTruthy();
    });
  });
});
