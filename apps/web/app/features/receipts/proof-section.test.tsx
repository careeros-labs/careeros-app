import type { AnswerPreparedOut, ReceiptMailOut, ReceiptOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { ProofSection } from "./proof-section";

const APP = "0193b0a0-0000-7000-8000-0000000000f1";
const BASE = `/api/v1/applications/${APP}/receipts`;

// Fictional receipts for the tests only.
const posting: ReceiptOut = {
  id: "0193b0a0-0000-7000-8000-0000000000a9",
  kind: "posting",
  content_type: "application/json",
  size_bytes: 900,
  automatic: true,
  happened_at: "2027-01-05T10:00:00Z",
  created_at: "2027-01-05T10:00:00Z",
};

const confirmed: ReceiptMailOut = {
  id: "0193b0a0-0000-7000-8000-0000000000c1",
  subject: "Thanks for applying to Example Bank",
  received_at: "2027-01-06T15:00:00Z",
};

type Sent = { what: string; body: unknown };

function fake(
  start: ReceiptOut[],
  mails: ReceiptMailOut[] = [],
  answers: AnswerPreparedOut[] = [],
) {
  let items = [...start];
  const sent: Sent[] = [];
  const add = (receipt: ReceiptOut) => {
    items = [receipt, ...items];
    return HttpResponse.json(receipt, { status: 201 });
  };
  server.use(
    http.get(BASE, () =>
      HttpResponse.json({ items, confirmation_mails: mails, answers_prepared: answers }),
    ),
    http.post(`${BASE}/posting`, () => {
      sent.push({ what: "posting", body: null });
      return add({ ...posting, id: "0193b0a0-0000-7000-8000-0000000000b1", automatic: false });
    }),
    http.post(`${BASE}/text`, async ({ request }) => {
      sent.push({ what: "text", body: await request.json() });
      return add({
        ...posting,
        id: "0193b0a0-0000-7000-8000-0000000000b2",
        kind: "confirmation_text",
        content_type: "text/plain",
        automatic: false,
      });
    }),
    http.post(`${BASE}/files`, async ({ request }) => {
      const form = await request.formData();
      sent.push({ what: "file", body: (form.get("file") as File).name });
      return add({
        ...posting,
        id: "0193b0a0-0000-7000-8000-0000000000b3",
        kind: "file",
        content_type: "image/png",
        automatic: false,
      });
    }),
    http.delete(`${BASE}/:id`, ({ params }) => {
      sent.push({ what: "delete", body: params.id });
      items = items.filter((r) => r.id !== params.id);
      return new HttpResponse(null, { status: 204 });
    }),
  );
  return sent;
}

function open() {
  return renderScreens({ "/": () => <ProofSection applicationId={APP} /> }, "/");
}

describe("Proof", () => {
  it("lists what is kept, with a download link for each", async () => {
    fake([posting]);
    open();

    const list = await screen.findByRole("list", { name: "Proof kept" });
    const item = within(list).getByRole("listitem");
    expect(item.textContent).toContain("The posting as it was when you applied");
    const link = within(item).getByRole("link", { name: "Download" });
    expect(link.getAttribute("href")).toBe(`${BASE}/${posting.id}/download`);
  });

  it("saves the posting now, a pasted confirmation, and a screenshot", async () => {
    const sent = fake([]);
    open();
    expect(await screen.findByText(/Nothing kept yet/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Save the posting now" }));
    fireEvent.change(screen.getByLabelText("Paste the confirmation"), {
      target: { value: "Thank you for applying." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save confirmation" }));
    const png = new File([new Uint8Array([137, 80, 78, 71])], "done.png", { type: "image/png" });
    fireEvent.change(screen.getByLabelText("Add a screenshot or PDF"), {
      target: { files: [png] },
    });

    // The three are sent at once; the fake reads their bodies at different speeds.
    await waitFor(() => expect(sent).toHaveLength(3));
    expect(sent).toEqual(
      expect.arrayContaining([
        { what: "posting", body: null },
        { what: "text", body: { text: "Thank you for applying." } },
        { what: "file", body: "done.png" },
      ]),
    );
  });

  it("deletes a receipt only after a second click", async () => {
    const sent = fake([posting]);
    open();
    const item = within(await screen.findByRole("list", { name: "Proof kept" })).getByRole(
      "listitem",
    );
    fireEvent.click(within(item).getByRole("button", { name: "Delete" }));
    expect(sent).toEqual([]);

    fireEvent.click(within(item).getByRole("button", { name: "Yes, delete" }));

    await waitFor(() => expect(sent).toEqual([{ what: "delete", body: posting.id }]));
  });

  it("shows a linked confirmation mail with a way to open it in the inbox", async () => {
    fake([posting], [confirmed]);
    open();

    const list = await screen.findByRole("list", { name: "Confirmation mail" });
    const item = within(list).getByRole("listitem");
    expect(item.textContent).toContain("Thanks for applying to Example Bank");
    expect(item.textContent).toContain("6 Jan 2027");
    expect(item.querySelector("bdi")?.textContent).toBe(confirmed.subject);
    // The subject is in the link's name, so two mails never read as "Open", "Open".
    const link = within(item).getByRole("link", { name: `Open: ${confirmed.subject}` });
    expect(link.getAttribute("href")).toBe(`/inbox?mail=${confirmed.id}`);
    expect(link.className).toContain("min-h-11");
  });

  it("shows no confirmation mail line when none is linked", async () => {
    fake([posting]);
    open();

    await screen.findByRole("list", { name: "Proof kept" });
    expect(screen.queryByRole("list", { name: "Confirmation mail" })).toBeNull();
    expect(screen.queryByText(/Confirmation mail/)).toBeNull();
  });

  it("lists the answers CareerOS prepared, question then answer, with a note about when they were saved", async () => {
    fake(
      [posting],
      [],
      [
        {
          question: "What is your desired hourly rate?",
          answer: "$80/hr C2C",
          legal: false,
          prepared_at: "2027-01-05T10:00:00Z",
          source: "review_queue",
        },
      ],
    );
    open();
    const list = await screen.findByRole("list", { name: "Answers CareerOS prepared" });
    expect(within(list).getByText("What is your desired hourly rate?")).toBeTruthy();
    expect(within(list).getByText("$80/hr C2C").tagName).toBe("BDI");
    expect(screen.getByText(/Saved when you marked it applied\. What you typed/)).toBeTruthy();
  });

  it("shows nothing about answers when none were saved", async () => {
    fake([posting]);
    open();
    await screen.findByText(/The posting as it was when you applied/);
    expect(screen.queryByRole("list", { name: "Answers CareerOS prepared" })).toBeNull();
    expect(screen.queryByText(/Saved when you marked it applied/)).toBeNull();
  });
});
