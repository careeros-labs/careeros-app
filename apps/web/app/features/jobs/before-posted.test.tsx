import type { HiringSignalIn, HiringSignalOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { BeforePostedPage } from "./before-posted-page";

const award: HiringSignalOut = {
  id: "0193b0a0-0000-7000-8000-0000000007a1",
  kind: "award",
  company: "Example Systems",
  summary: "Cloud data platform support for the Department of Example",
  source_url: "https://www.usaspending.gov/award/CONT_AWD_EXAMPLE",
  happened_on: "2026-12-03",
  amount_usd: "4000000.00",
  created_at: "2026-12-04T06:00:00Z",
};
const noted: HiringSignalOut = {
  id: "0193b0a0-0000-7000-8000-0000000007b1",
  kind: "mine",
  company: "Lina Health",
  summary: "Opened a new data office in Austin",
  source_url: null,
  happened_on: null,
  amount_usd: null,
  created_at: "2026-12-05T06:00:00Z",
};

/** The signals API with the person's own list kept in memory. */
function signalsApi() {
  let mine = [noted];
  const added: HiringSignalIn[] = [];
  const deleted: string[] = [];
  server.use(
    http.get("/api/v1/signals", ({ request }) => {
      const kind = new URL(request.url).searchParams.get("kind");
      const items = kind === "award" ? [award] : mine;
      return HttpResponse.json({ items, next_cursor: null });
    }),
    http.post("/api/v1/signals", async ({ request }) => {
      const body = (await request.json()) as HiringSignalIn;
      added.push(body);
      const made: HiringSignalOut = {
        ...noted,
        id: "0193b0a0-0000-7000-8000-0000000007b2",
        company: body.company,
        summary: body.summary,
        source_url: body.source_url ?? null,
        happened_on: body.happened_on ?? null,
      };
      mine = [made, ...mine];
      return HttpResponse.json(made, { status: 201 });
    }),
    http.delete("/api/v1/signals/:id", ({ params }) => {
      deleted.push(String(params.id));
      mine = mine.filter((s) => s.id !== params.id);
      return new HttpResponse(null, { status: 204 });
    }),
  );
  renderScreens({ "/jobs/before": BeforePostedPage }, "/jobs/before");
  return { added, deleted };
}

describe("Before it is posted", () => {
  it("r_071_lists_public_awards_and_your_own_signals_apart_and_never_as_jobs", async () => {
    signalsApi();
    expect(
      await screen.findByText(
        "A signal, not a job. A company that wins a contract may need people for it; when, or whether, is not known.",
      ),
    ).toBeTruthy();
    const awards = await screen.findByRole("list", { name: "Public contract awards" });
    const item = within(awards).getByRole("listitem");
    expect(within(item).getByRole("heading", { name: "Example Systems" })).toBeTruthy();
    expect(item.textContent).toContain("Cloud data platform support for the Department of Example");
    expect(item.textContent).toContain("$4,000,000 · awarded Dec 3, 2026");
    expect(
      within(item)
        .getByRole("link", { name: /See it on usaspending\.gov/ })
        .getAttribute("href"),
    ).toBe(award.source_url);
    const mine = screen.getByRole("list", { name: "Signals you noted" });
    expect(within(mine).getByRole("heading", { name: "Lina Health" })).toBeTruthy();
    expect(within(awards).queryByText("Lina Health")).toBeNull();
  });

  it("r_070_adds_a_signal_you_noted", async () => {
    const { added } = signalsApi();
    const form = await screen.findByRole("form", { name: "Note a signal" });
    fireEvent.change(within(form).getByLabelText("Company"), { target: { value: "Meera Labs" } });
    fireEvent.change(within(form).getByLabelText("What happened"), {
      target: { value: "Raised a Series B to grow the data team" },
    });
    fireEvent.change(within(form).getByLabelText(/Link/), {
      target: { value: "https://news.example.com/meera-labs" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Save signal" }));
    const mine = await screen.findByRole("list", { name: "Signals you noted" });
    expect(await within(mine).findByRole("heading", { name: "Meera Labs" })).toBeTruthy();
    expect(added).toEqual([
      {
        company: "Meera Labs",
        summary: "Raised a Series B to grow the data team",
        source_url: "https://news.example.com/meera-labs",
      },
    ]);
  });

  it("r_070_deletes_your_signal_only_after_a_confirm", async () => {
    const { deleted } = signalsApi();
    const mine = await screen.findByRole("list", { name: "Signals you noted" });
    fireEvent.click(await within(mine).findByRole("button", { name: /Delete/ }));
    expect(deleted).toEqual([]);
    fireEvent.click(within(mine).getByRole("button", { name: "Yes, delete" }));
    await waitFor(() => expect(screen.queryByText("Lina Health")).toBeNull());
    expect(deleted).toEqual([noted.id]);
  });

  it("r_070_blames_the_link_only_when_the_link_was_refused", async () => {
    signalsApi();
    const refuse = (loc: string) =>
      server.use(
        http.post("/api/v1/signals", () =>
          HttpResponse.json(
            {
              error: {
                code: "validation_failed",
                message: "",
                details: { fields: [{ loc: ["body", loc], msg: "x" }] },
                request_id: "r",
              },
            },
            { status: 422 },
          ),
        ),
      );
    const form = await screen.findByRole("form", { name: "Note a signal" });
    fireEvent.change(within(form).getByLabelText("Company"), { target: { value: "Zq Labs" } });
    fireEvent.change(within(form).getByLabelText("What happened"), { target: { value: "News" } });
    refuse("source_url");
    fireEvent.click(within(form).getByRole("button", { name: "Save signal" }));
    expect(
      await within(form).findByText("Check the link: it must start with http:// or https://."),
    ).toBeTruthy();
    refuse("summary");
    fireEvent.click(within(form).getByRole("button", { name: "Save signal" }));
    expect(await within(form).findByText("Check what you typed and try again.")).toBeTruthy();
  });
});
