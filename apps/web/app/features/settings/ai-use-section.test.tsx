import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { AiUseSection } from "./ai-use-section";

describe("AiUseSection", () => {
  it("says the month count once here; today's count lives in Usage left today", async () => {
    server.use(
      http.get("/api/v1/usage", () =>
        HttpResponse.json({
          ai_paused: false,
          ai_label: "Claude",
          ai_reachable: null,
          items: [
            { period: "day", used: 1, limit: 5, resets_at: "2026-12-12T00:00:00Z" },
            { period: "month", used: 12, limit: 100, resets_at: "2027-01-01T00:00:00Z" },
          ],
        }),
      ),
    );
    renderScreens({ "/settings": AiUseSection }, "/settings");
    const card = screen.getByRole("region", { name: "AI use" });
    expect((await screen.findByText(/AI runs this month/)).textContent).toContain("12 of 100");
    expect(card.textContent).not.toContain("today");
    expect(card.textContent).not.toContain("free service");
  });
});
