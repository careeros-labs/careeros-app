import type { McpTokenIn, McpTokenOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { AiAssistantsSection } from "./ai-assistants-section";

const URL = "https://api.example.com/mcp";

function fakeTokens() {
  const live: McpTokenOut[] = [];
  const sent: McpTokenIn[] = [];
  server.use(
    http.get("/api/v1/mcp/tokens", () => HttpResponse.json({ items: live, mcp_url: URL })),
    http.post("/api/v1/mcp/tokens", async ({ request }) => {
      const body = (await request.json()) as McpTokenIn;
      sent.push(body);
      const made = {
        id: `0193b0a0-0000-7000-8000-00000000010${live.length}`,
        scopes: body.scopes,
        may_propose: body.may_propose ?? false,
        created_at: "2026-12-10T10:00:00Z",
        expires_at: "2027-01-09T10:00:00Z",
      };
      live.push(made);
      return HttpResponse.json(
        { ...made, token: "fake-token-for-ravi", mcp_url: URL },
        { status: 201 },
      );
    }),
    http.delete("/api/v1/mcp/tokens/:id", ({ params }) => {
      live.splice(
        live.findIndex((t) => t.id === params.id),
        1,
      );
      return new HttpResponse(null, { status: 204 });
    }),
  );
  return { live, sent };
}

describe("AI assistants", () => {
  it("shows the MCP address, makes a token with the ticked read scopes, then ends it", async () => {
    const { live, sent } = fakeTokens();
    renderScreens({ "/settings": AiAssistantsSection }, "/settings");
    const section = await screen.findByRole("region", { name: "AI assistants" });
    expect(await within(section).findByText(URL)).toBeTruthy();
    expect(within(section).getByText(/cannot apply, send or change anything/)).toBeTruthy();

    fireEvent.click(within(section).getByRole("checkbox", { name: /Today list/ }));
    fireEvent.click(within(section).getByRole("button", { name: "Make a token" }));

    expect(await within(section).findByText("fake-token-for-ravi")).toBeTruthy();
    expect(sent).toEqual([
      { scopes: ["jobs:read", "applications:read", "interviews:read"], may_propose: false },
    ]);
    const end = await within(section).findByRole("button", { name: "End this token" });
    fireEvent.click(end);
    await waitFor(() => expect(live).toHaveLength(0));
    await waitFor(() =>
      expect(within(section).queryByRole("button", { name: "End this token" })).toBeNull(),
    );
  });

  it("lets the assistant suggest changes only when ticked (off by default)", async () => {
    const { sent } = fakeTokens();
    renderScreens({ "/settings": AiAssistantsSection }, "/settings");
    const section = await screen.findByRole("region", { name: "AI assistants" });
    const suggest = within(section).getByRole<HTMLInputElement>("checkbox", {
      name: "Let the assistant suggest changes for you to approve",
    });
    expect(suggest.checked).toBe(false);
    fireEvent.click(suggest);
    fireEvent.click(within(section).getByRole("button", { name: "Make a token" }));

    expect(await within(section).findByText("fake-token-for-ravi")).toBeTruthy();
    expect(sent[0]?.may_propose).toBe(true);
    expect(await within(section).findByText(/may suggest changes/)).toBeTruthy();
  });

  it("cannot make a token with nothing ticked", async () => {
    fakeTokens();
    renderScreens({ "/settings": AiAssistantsSection }, "/settings");
    const section = await screen.findByRole("region", { name: "AI assistants" });
    for (const box of within(section).getAllByRole<HTMLInputElement>("checkbox")) {
      if (box.checked) fireEvent.click(box);
    }
    expect(
      within(section).getByRole<HTMLButtonElement>("button", { name: "Make a token" }).disabled,
    ).toBe(true);
  });
});
