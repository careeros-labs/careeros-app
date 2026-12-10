import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { applicationPage, makeApplication } from "../../mocks/applications";
import { makeRound, roundsApi } from "../../mocks/rounds";
import { renderScreens, server } from "../../mocks/test-server";
import { ApplicationsPage } from "./applications-page";

const application = makeApplication({ stage: "interview" });
const DAY = 86_400_000;
const inDays = (days: number) => new Date(Date.now() + days * DAY).toISOString();

function api(...rounds: ReturnType<typeof makeRound>[]) {
  server.use(
    http.get("/api/v1/applications", () => HttpResponse.json(applicationPage([application]))),
  );
  const fake = roundsApi((id) => (id === application.id ? application.job : undefined));
  fake.rounds.push(...rounds);
  server.use(...fake.handlers);
  return fake;
}

async function openRounds() {
  renderScreens({ "/applications": ApplicationsPage }, "/applications?view=table");
  fireEvent.click(await screen.findByRole("button", { name: "Rounds for Senior Data Engineer" }));
  return screen.findByRole("region", { name: "Rounds for Senior Data Engineer" });
}

describe("Interview-day checklist", () => {
  it("saves a tick at once, with the loaded version", async () => {
    const fake = api(makeRound({ starts_at: inDays(1), ends_at: null, version: 3 }));
    const sent: (string | null)[] = [];
    server.events.on("request:start", ({ request }) => {
      if (request.method === "PATCH") sent.push(request.headers.get("If-Match"));
    });
    const panel = await openRounds();

    fireEvent.click(await within(panel).findByText("Interview-day checklist (0 of 4)"));
    fireEvent.click(within(panel).getByLabelText("I use no AI during the interview"));

    await waitFor(() => expect(fake.rounds[0]?.checklist).toEqual(["no_ai"]));
    expect(sent).toEqual(['"3"']);
    expect(await within(panel).findByText("Interview-day checklist (1 of 4)")).toBeTruthy();
    expect(
      within(panel).getByLabelText<HTMLInputElement>("I use no AI during the interview").checked,
    ).toBe(true);
    server.events.removeAllListeners();
  });

  it("is gone once the round is over", async () => {
    api(makeRound({ starts_at: inDays(-2), ends_at: null }));
    const panel = await openRounds();
    expect((await within(panel).findAllByRole("listitem")).length).toBe(1);
    expect(within(panel).queryByText(/Interview-day checklist/)).toBeNull();
  });
});
