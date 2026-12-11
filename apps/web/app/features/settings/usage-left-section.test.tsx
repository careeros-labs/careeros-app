import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { UsageLeftSection } from "./usage-left-section";

describe("UsageLeftSection", () => {
  it("test_co_ux_06_lists_every_limit_with_what_is_left", async () => {
    server.use(
      http.get("/api/v1/usage/today", () =>
        HttpResponse.json({
          items: [
            {
              key: "tailorings",
              label: "Tailorings",
              used: 2,
              limit: 5,
              resets_at: "2026-12-12T00:00:00Z",
            },
            {
              key: "auto_applies",
              label: "Auto-applies",
              used: 10,
              limit: 10,
              resets_at: "2026-12-12T00:00:00Z",
            },
          ],
        }),
      ),
    );
    renderScreens({ "/settings": UsageLeftSection }, "/settings");
    await screen.findByText("Tailorings: 3 of 5 left");
    const card = screen.getByRole("region", { name: "Usage left today" });
    expect(card.textContent).toContain("Tailorings: 3 of 5 left");
    expect(card.textContent).toContain("Auto-applies: 0 of 10 left");
  });
});
