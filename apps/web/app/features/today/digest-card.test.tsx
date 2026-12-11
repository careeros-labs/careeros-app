import type { TodayDigestOut } from "@careeros/api-client";
import { screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { DigestCard } from "./digest-card";

const DIGEST: TodayDigestOut = {
  local_date: "2026-12-10",
  title: "4 decisions · about 3 min",
  decisions: 4,
  counts: {
    follow_ups_due: 2,
    new_matches: 1,
    saved_not_applied: 1,
    interviews_soon: 0,
    maybe_ghosted: 0,
    debriefs_due: 0,
    reviews_due: 0,
  },
  legal_due: false,
  made_at: "2026-12-10T14:30:00Z",
};

describe("Daily digest on Today", () => {
  it("shows the newest digest with its cost as an estimate", async () => {
    server.use(http.get("/api/v1/today/digest", () => HttpResponse.json(DIGEST)));
    renderScreens({ "/": DigestCard }, "/");
    const card = await screen.findByRole("region", { name: "Your daily digest" });
    expect(card.textContent).toContain("4 decisions · about 3 min (an estimate)");
    expect(card.textContent).toContain("Dec 10, 2026");
  });

  it("shows nothing before the first digest", async () => {
    let asked = false;
    server.use(
      http.get("/api/v1/today/digest", () => {
        asked = true;
        return HttpResponse.json(null);
      }),
    );
    renderScreens({ "/": DigestCard }, "/");
    await waitFor(() => expect(asked).toBe(true));
    expect(screen.queryByRole("region", { name: "Your daily digest" })).toBeNull();
  });
});
