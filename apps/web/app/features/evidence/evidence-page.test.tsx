import type { EvidenceListOut, EvidenceOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { EvidencePage } from "./evidence-page";

// Fictional stories for the tests only.
function item(over: Partial<EvidenceOut>): EvidenceOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000e1",
    origin: "typed",
    from_interview: false,
    verified: true,
    source_line: null,
    version: 1,
    created_at: "2026-12-09T12:00:00Z",
    updated_at: "2026-12-09T12:00:00Z",
    situation: null,
    action: "Rewrote the nightly joins in Spark.",
    built: null,
    tools: [],
    result: "Loads finish in 40 minutes.",
    metrics: [],
    collaboration: null,
    challenge: null,
    resolution: null,
    skills: ["Spark"],
    where: "Example Bank",
    ...over,
  };
}

const draft = item({
  id: "0193b0a0-0000-7000-8000-0000000000e2",
  origin: "resume",
  verified: false,
  source_line: 4,
  action: "Built pipelines for 40 teams.",
  result: null,
  skills: [],
});

type Sent = { what: string; body: unknown; ifMatch?: string | null };

function fake(items: EvidenceOut[], proof: EvidenceListOut["proof"]) {
  const sent: Sent[] = [];
  server.use(
    http.get("/api/v1/evidence", () =>
      HttpResponse.json<EvidenceListOut>({
        items,
        proof,
        drafts: items.filter((i) => !i.verified).length,
      }),
    ),
    http.post("/api/v1/evidence", async ({ request }) => {
      sent.push({ what: "create", body: await request.json() });
      return HttpResponse.json(item({ id: "0193b0a0-0000-7000-8000-0000000000e3" }), {
        status: 201,
      });
    }),
    http.patch("/api/v1/evidence/:id", async ({ request, params }) => {
      sent.push({
        what: `patch ${params.id}`,
        body: await request.json(),
        ifMatch: request.headers.get("If-Match"),
      });
      return HttpResponse.json(item({ verified: true }));
    }),
    http.delete("/api/v1/evidence/:id", ({ params }) => {
      sent.push({ what: `delete ${params.id}`, body: null });
      return new HttpResponse(null, { status: 204 });
    }),
    http.get("/api/v1/evidence/interview", () => HttpResponse.json({ skills: [], questions: [] })),
    http.post("/api/v1/evidence/import-resume", () => {
      sent.push({ what: "import", body: null });
      return HttpResponse.json({
        made: 2,
        message: "2 drafts made. Check them: none count until you confirm.",
      });
    }),
  );
  return sent;
}

function open() {
  return renderScreens({ "/evidence": EvidencePage }, "/evidence");
}

describe("Evidence bank", () => {
  it("shows the proof per skill, drafts waiting for an OK, and confirmed stories", async () => {
    fake(
      [item({}), draft],
      [
        { skill: "Spark", level: "proven" },
        { skill: "Kafka", level: "mentioned" },
      ],
    );
    open();
    expect(await screen.findByText("1 skill proven, 1 mentioned.")).toBeTruthy();
    const drafts = screen.getByRole("region", { name: "1 draft waits for your OK" });
    expect(within(drafts).getByText("Built pipelines for 40 teams.")).toBeTruthy();
    expect(within(drafts).getByText(/resume line 4/)).toBeTruthy();
    const stories = screen.getByRole("region", { name: "Your stories" });
    expect(within(stories).getByText("Rewrote the nightly joins in Spark.")).toBeTruthy();
  });

  it("confirms a draft with its version, and deletes only after a second click", async () => {
    const sent = fake([draft], []);
    open();
    const drafts = await screen.findByRole("region", { name: "1 draft waits for your OK" });
    fireEvent.click(within(drafts).getByRole("button", { name: "Confirm" }));
    await waitFor(() =>
      expect(sent).toEqual([
        { what: `patch ${draft.id}`, body: { verified: true }, ifMatch: '"1"' },
      ]),
    );
    fireEvent.click(within(drafts).getByRole("button", { name: "Delete" }));
    expect(sent).toHaveLength(1);
    fireEvent.click(within(drafts).getByRole("button", { name: "Yes, delete" }));
    await waitFor(() => expect(sent.at(-1)).toEqual({ what: `delete ${draft.id}`, body: null }));
  });

  it("adds a story, with skills from a comma list, and brings resume lines in as drafts", async () => {
    const sent = fake([], []);
    open();
    const form = await screen.findByRole("form", { name: "Add a story" });
    fireEvent.change(within(form).getByLabelText("What you did"), {
      target: { value: "Moved reports to Snowflake." },
    });
    fireEvent.change(within(form).getByLabelText("Skills used (comma between)"), {
      target: { value: "Snowflake, SQL" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Save story" }));
    await waitFor(() =>
      expect(sent[0]).toEqual({
        what: "create",
        body: { action: "Moved reports to Snowflake.", skills: ["Snowflake", "SQL"] },
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Bring in lines from my resume" }));
    expect(
      await screen.findByText("2 drafts made. Check them: none count until you confirm."),
    ).toBeTruthy();
  });

  it("says how many case studies use a story before it is deleted", async () => {
    fake([item({})], [{ skill: "Spark", level: "proven" }]);
    server.use(
      http.get("/api/v1/case-studies", () =>
        HttpResponse.json({
          items: [
            { id: "0193b0a0-0000-7000-8000-0000000000c1", evidence_ids: [item({}).id] },
            { id: "0193b0a0-0000-7000-8000-0000000000c2", evidence_ids: [item({}).id] },
          ],
        }),
      ),
    );
    open();
    const stories = await screen.findByRole("region", { name: "Your stories" });
    fireEvent.click(within(stories).getByRole("button", { name: "Delete" }));
    expect(
      await within(stories).findByText(
        "2 case studies use this story; it will say a source is gone.",
      ),
    ).toBeTruthy();
  });

  it("needs what you did before saving", async () => {
    const sent = fake([], []);
    open();
    const form = await screen.findByRole("form", { name: "Add a story" });
    fireEvent.click(within(form).getByRole("button", { name: "Save story" }));
    expect(await within(form).findByText("Say what you did.")).toBeTruthy();
    expect(sent).toEqual([]);
  });

  it("says when a Confirm fails because the story changed elsewhere", async () => {
    fake([draft], []);
    server.use(
      http.patch("/api/v1/evidence/:id", () =>
        HttpResponse.json({ error: { code: "conflict", message: "" } }, { status: 409 }),
      ),
    );
    open();
    const drafts = await screen.findByRole("region", { name: "1 draft waits for your OK" });
    fireEvent.click(within(drafts).getByRole("button", { name: "Confirm" }));
    expect((await within(drafts).findByRole("alert")).textContent).toContain(
      "This changed in another tab or device.",
    );
  });

  it("shows the server's reason when a story is refused", async () => {
    fake([], []);
    server.use(
      http.post("/api/v1/evidence", () =>
        HttpResponse.json(
          {
            error: {
              code: "validation_failed",
              message: "",
              details: {
                fields: [{ loc: ["body", "action"], msg: "Remove the Social Security number." }],
              },
            },
          },
          { status: 422 },
        ),
      ),
    );
    open();
    const form = await screen.findByRole("form", { name: "Add a story" });
    fireEvent.change(within(form).getByLabelText("What you did"), {
      target: { value: "x 123-45-6789" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Save story" }));
    expect(await within(form).findByText("Remove the Social Security number.")).toBeTruthy();
  });
});
