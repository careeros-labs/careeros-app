import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { setupServer } from "msw/node";
import { createRoutesStub, useLoaderData } from "react-router";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";

import { StopAlerts, readUnsubscribeToken } from "./stop-alerts";

const token = "a-fictional-unsubscribe-token";
const posts: { body: unknown; addressBar: string }[] = [];
const server = setupServer(
  http.post("/api/v1/notifications/unsubscribe", async ({ request }) => {
    posts.push({ body: await request.json(), addressBar: window.location.href });
    return new HttpResponse(null, { status: 204 });
  }),
);
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  cleanup();
  server.resetHandlers();
  posts.length = 0;
});
afterAll(() => server.close());

function Page() {
  return <StopAlerts token={useLoaderData<typeof readUnsubscribeToken>().token} />;
}

function openLink(hash: string) {
  window.history.replaceState(null, "", `/unsubscribe${hash}`);
  const Stub = createRoutesStub([
    { path: "/unsubscribe", Component: Page, loader: readUnsubscribeToken },
  ]);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Stub initialEntries={["/unsubscribe"]} />
    </QueryClientProvider>,
  );
}

describe("unsubscribe page", () => {
  it("removes the token from the address bar and sends nothing until the click", async () => {
    openLink(`#token=${token}`);

    const stop = await screen.findByRole("button", { name: "Stop all alert emails" });
    expect(screen.getByRole("heading", { name: "Stop all alert emails?" })).toBeTruthy();
    expect(window.location.href).not.toContain(token);
    expect(posts).toEqual([]);

    fireEvent.click(stop);

    expect((await screen.findByRole("status")).textContent).toBe(
      "Done. Alerts are off. You can turn them on again in Saved searches. " +
        "If you still get alerts, open Saved searches to turn them off.",
    );
    expect(posts).toEqual([{ body: { token }, addressBar: expect.not.stringContaining(token) }]);
    for (const link of screen.getAllByRole("link", { name: "Saved searches" })) {
      expect(link.getAttribute("href")).toBe("/saved-searches");
    }
  });

  it("says the link is incomplete when it has no token, and sends nothing", async () => {
    openLink("");

    expect(await screen.findByText(/This link is not complete/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Stop all alert emails" })).toBeNull();
    expect(posts).toEqual([]);
  });

  it("says when it did not work and lets the user try again", async () => {
    server.use(
      http.post("/api/v1/notifications/unsubscribe", () =>
        HttpResponse.json({ error: { code: "internal", message: "" } }, { status: 503 }),
      ),
    );
    openLink(`#token=${token}`);

    fireEvent.click(await screen.findByRole("button", { name: "Stop all alert emails" }));

    expect((await screen.findByRole("alert")).textContent).toContain("That did not work.");
    expect(screen.getByRole("button", { name: "Stop all alert emails" })).toBeTruthy();
  });
});
