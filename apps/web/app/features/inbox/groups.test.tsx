import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeApplication } from "../../mocks/applications";
import { CONNECTED, makeMail } from "../../mocks/mail";
import { renderScreens, server } from "../../mocks/test-server";
import { InboxPage } from "./inbox-page";

const vendor = makeMail({
  id: "0193b0a0-0000-7000-8000-0000000000a1",
  from_address: "priya@apex-staffing.example",
  subject: "C2C Data Engineer, Charlotte",
  category: "recruiter_outreach",
  kind: "vendor_requirement",
  reason: "Lists a requirement with a rate and a client.",
  application: null,
  understood: {
    tax_terms: { value: ["c2c"], quote: "Rate: $70-75/hr C2C" },
    pay: {
      min: { amount: "70", currency: "USD", period: "hour" },
      max: { amount: "75", currency: "USD", period: "hour" },
      quote: "Rate: $70-75/hr C2C",
    },
    end_client: { value: "Example Bank", quote: "Client: Example Bank" },
  },
});
const recruiter = makeMail({
  id: "0193b0a0-0000-7000-8000-0000000000a2",
  from_address: "lee@example-bank.example",
  subject: "Re: your application",
  category: "recruiter_outreach",
  kind: null,
  reason: "A person at the company writes back.",
  application: null,
});
const interview = makeMail({
  id: "0193b0a0-0000-7000-8000-0000000000a3",
  category: "interview",
  subject: "Interview on Tuesday",
  application: makeApplication({
    stage: "interview",
    job: { id: "j1", title: "Platform Engineer", company_name: "Example Bank", workplace: null },
  }),
});
const code = makeMail({
  id: "0193b0a0-0000-7000-8000-0000000000a4",
  category: "otp",
  subject: "Your sign-in code",
  application: null,
});

function connected(mails = [code, interview, recruiter, vendor]) {
  server.use(
    http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)),
    http.get("/api/v1/mail/messages", ({ request }) => {
      const category = new URL(request.url).searchParams.get("category");
      const items = mails.filter((m) => !category || m.category === category);
      return HttpResponse.json({ items, next_cursor: null });
    }),
  );
}

describe("Inbox in calm groups (F3.1)", () => {
  it("groups all mail: vendor requirements, recruiter replies, application news, then the rest", async () => {
    connected();
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    const groups = await screen.findAllByRole("region", { name: /./ });
    expect(groups.map((g) => g.getAttribute("aria-label"))).toEqual([
      "Vendor requirements",
      "Recruiter replies",
      "Application news",
      "Other job mail",
    ]);
    expect(within(groups[0]!).getByText("C2C Data Engineer, Charlotte")).toBeTruthy();
    expect(within(groups[1]!).getByText("Re: your application")).toBeTruthy();
    expect(within(groups[2]!).getByText("Interview on Tuesday")).toBeTruthy();
    expect(within(groups[3]!).getByText("Your sign-in code")).toBeTruthy();
  });

  it("says what CareerOS understood, how sure, and who sent it", async () => {
    connected();
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    const vendorGroup = await screen.findByRole("region", { name: "Vendor requirements" });
    const card = within(vendorGroup).getByRole("listitem");
    // The reader's own facts; each quote is the mail's words, shown once, as plain text.
    expect(
      within(card).getByText("Understood: a C2C requirement, $70–$75/hr, for Example Bank"),
    ).toBeTruthy();
    expect(within(card).getByText(/^Read from this requirement:/).textContent).toBe(
      "Read from this requirement: “Rate: $70-75/hr C2C” · “Client: Example Bank”",
    );
    expect(within(card).getByText("Fairly sure").getAttribute("data-truth")).toBe("fact");
    expect(card.textContent).toContain("From priya@apex-staffing.example");
    const reply = screen.getByRole("region", { name: "Recruiter replies" });
    expect(within(reply).queryByText(/^Read from this requirement:/)).toBeNull();
    const news = screen.getByRole("region", { name: "Application news" });
    expect(
      within(news).getByText("Understood: interview news about Platform Engineer at Example Bank"),
    ).toBeTruthy();
  });

  it("shows one kind as a plain list, with 44 px chips", async () => {
    const offer = makeMail({ id: "0193b0a0-0000-7000-8000-0000000000a5", category: "offer" });
    connected([code, interview, recruiter, vendor, offer]);
    renderScreens({ "/inbox": InboxPage }, "/inbox");

    const kind = await screen.findByRole("combobox", { name: "Kind" });
    for (const c of within(screen.getByRole("group", { name: "Show" })).getAllByRole("button")) {
      expect(c.className).toContain("min-h-11");
    }
    fireEvent.change(kind, { target: { value: "offer" } });
    expect(await screen.findByRole("list", { name: "Job mail" })).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Vendor requirements" })).toBeNull();
  });
});
