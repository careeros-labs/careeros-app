import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { makeApplication } from "../../mocks/applications";
import { CONNECTED, makeMail } from "../../mocks/mail";
import { renderScreens, server } from "../../mocks/test-server";
import { InboxPage } from "./inbox-page";

/** A mail that suggests moving its application to a stage (CO-TRK-07). */
function suggesting(
  id: string,
  version: number,
  stage: "rejected" | "interview",
  now: "applied" | "interview" = "applied",
) {
  const application = makeApplication({ id: `app-${id}`, stage: now, version });
  return makeMail({
    id: `mail-${id}`,
    suggestions: [{ id, kind: "stage", application, proposed_stage: stage, interview: null }],
  });
}

describe("Approve all (CO-TRK-07)", () => {
  it("confirms every waiting move with its own version and says which changed since", async () => {
    const sent: [string, string | null][] = [];
    server.use(
      http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)),
      http.get("/api/v1/mail/messages", () =>
        HttpResponse.json({
          items: [
            suggesting("s1", 4, "rejected"),
            suggesting("s2", 7, "interview"),
            // A rejection after an interview may hide a live job: never in Approve all (CO-TRK-07).
            suggesting("s3", 9, "rejected", "interview"),
          ],
          next_cursor: null,
        }),
      ),
      http.post("/api/v1/mail/suggestions/:id/confirm", ({ params, request }) => {
        sent.push([String(params.id), request.headers.get("If-Match")]);
        return params.id === "s2"
          ? HttpResponse.json({ error: { code: "conflict", message: "" } }, { status: 409 })
          : HttpResponse.json(makeMail({ id: "mail-s1" }));
      }),
    );
    renderScreens({ "/inbox": InboxPage }, "/inbox?needs=1");

    expect(await screen.findByText("1 rejection after an interview is left for you.")).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "Approve all 2 moves" }));

    await waitFor(() =>
      expect(sent).toEqual([
        ["s1", '"4"'],
        ["s2", '"7"'],
      ]),
    );
    expect(await screen.findByText("Moved 1. 1 changed since, so check it yourself.")).toBeTruthy();
  });

  it("leaves the moves of a scam-risk mail out until it is reported as fine", async () => {
    const sent: string[] = [];
    const scam = {
      ...suggesting("s3", 2, "interview"),
      triage: {
        verdict: "scam risk" as const,
        reasons: [{ code: "pay_to_work", text: "Asks you to pay.", quote: "pay the fee" }],
        overridden: false,
      },
    };
    server.use(
      http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)),
      http.get("/api/v1/mail/messages", () =>
        HttpResponse.json({
          items: [suggesting("s1", 4, "rejected"), suggesting("s2", 7, "interview"), scam],
          next_cursor: null,
        }),
      ),
      http.post("/api/v1/mail/suggestions/:id/confirm", ({ params }) => {
        sent.push(String(params.id));
        return HttpResponse.json(makeMail({ id: "mail-s1" }));
      }),
    );
    renderScreens({ "/inbox": InboxPage }, "/inbox?needs=1");

    fireEvent.click(await screen.findByRole("button", { name: "Approve all 2 moves" }));

    await waitFor(() => expect(sent).toEqual(["s1", "s2"]));
  });

  it("shows no Approve all for a single move", async () => {
    server.use(
      http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)),
      http.get("/api/v1/mail/messages", () =>
        HttpResponse.json({ items: [suggesting("s1", 4, "rejected")], next_cursor: null }),
      ),
    );
    renderScreens({ "/inbox": InboxPage }, "/inbox?needs=1");
    await screen.findAllByText(/Move/);
    expect(screen.queryByRole("button", { name: /Approve all/ })).toBeNull();
  });
});
