import type { CaseStudyOut, EvidenceOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { CaseStudies } from "./case-studies";

// Fictional data for the tests only.
const story = {
  id: "0193b0a0-0000-7000-8000-0000000000e1",
  origin: "typed",
  verified: true,
  source_line: null,
  version: 1,
  created_at: "2026-12-09T12:00:00Z",
  updated_at: "2026-12-09T12:00:00Z",
  situation: "Nightly loads took 6 hours.",
  action: "Rewrote the joins in Spark.",
  built: null,
  tools: [],
  result: "Loads finish in 40 minutes.",
  metrics: [],
  collaboration: null,
  challenge: null,
  resolution: null,
  skills: ["Spark"],
  where: "Example Bank",
} satisfies EvidenceOut;

const study: CaseStudyOut = {
  id: "0193b0a0-0000-7000-8000-0000000000c1",
  title: "Faster nightly loads",
  problem: "Nightly loads took 6 hours.",
  approach: null,
  built: "Rewrote the joins in Spark.",
  result: "Loads finish in 40 minutes.",
  learned: null,
  skills: ["Spark"],
  url: null,
  evidence_ids: [story.id],
  version: 1,
  created_at: "2026-12-09T12:00:00Z",
  updated_at: "2026-12-09T12:00:00Z",
};

function fake(studies: CaseStudyOut[]) {
  const sent: unknown[] = [];
  server.use(
    http.get("/api/v1/case-studies", () => HttpResponse.json({ items: studies })),
    http.post("/api/v1/case-studies", async ({ request }) => {
      sent.push(await request.json());
      return HttpResponse.json(study, { status: 201 });
    }),
    http.delete("/api/v1/case-studies/:id", ({ params }) => {
      sent.push(`delete ${params.id}`);
      return new HttpResponse(null, { status: 204 });
    }),
  );
  return sent;
}

function open() {
  return renderScreens({ "/": () => <CaseStudies stories={[story]} /> }, "/");
}

describe("Case studies", () => {
  it("lists each case study with its parts and offers a JSON download", async () => {
    fake([study]);
    open();
    const card = await screen.findByRole("article", { name: "Faster nightly loads" });
    expect(card.textContent).toContain("Problem: Nightly loads took 6 hours.");
    expect(card.textContent).toContain("Result: Loads finish in 40 minutes.");
    const link = screen.getByRole("link", { name: "Download case studies as JSON" });
    expect(link.getAttribute("download")).toBe("case-studies.json");
    const json = JSON.parse(
      decodeURIComponent((link.getAttribute("href") ?? "").split(",").slice(1).join(",")),
    );
    expect(json[0].title).toBe("Faster nightly loads");
  });

  it("makes a case study from the ticked confirmed stories", async () => {
    const sent = fake([]);
    open();
    const form = await screen.findByRole("form", { name: "Make a case study" });
    fireEvent.change(within(form).getByLabelText("Title"), {
      target: { value: "Faster nightly loads" },
    });
    fireEvent.click(within(form).getByRole("checkbox", { name: "Rewrote the joins in Spark." }));
    fireEvent.click(within(form).getByRole("button", { name: "Make case study" }));
    await waitFor(() =>
      expect(sent).toEqual([{ title: "Faster nightly loads", evidence_ids: [story.id] }]),
    );
  });

  it("needs a title and at least one story", async () => {
    const sent = fake([]);
    open();
    const form = await screen.findByRole("form", { name: "Make a case study" });
    fireEvent.click(within(form).getByRole("button", { name: "Make case study" }));
    expect(
      await within(form).findByText("Give it a title and tick at least one story."),
    ).toBeTruthy();
    expect(sent).toEqual([]);
  });

  it("says when a story it was built from is gone", async () => {
    fake([{ ...study, sources_missing: 1 }]);
    open();
    const card = await screen.findByRole("article", { name: "Faster nightly loads" });
    expect(card.textContent).toContain(
      "1 story it was built from was deleted or is no longer confirmed. Check this case study.",
    );
  });

  it("offers a 30-second, 1-minute and 2-minute version to copy", async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>(() => Promise.resolve());
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    fake([study]);
    open();
    const card = await screen.findByRole("article", { name: "Faster nightly loads" });
    const spoken = within(card).getByRole("list", { name: "Say it out loud" });
    expect(
      within(spoken)
        .getAllByRole("listitem")
        .map((li) => li.textContent?.split(":")[0]),
    ).toEqual(["30 seconds", "1 minute", "2 minutes"]);
    fireEvent.click(within(spoken).getAllByRole("button", { name: /Copy/ })[0]!);
    await waitFor(() =>
      expect(writeText).toHaveBeenCalledWith(
        "Nightly loads took 6 hours. Rewrote the joins in Spark. Loads finish in 40 minutes.",
      ),
    );
    expect(await within(spoken).findByText("Copied.")).toBeTruthy();
  });
});

afterEach(() => vi.unstubAllGlobals());
