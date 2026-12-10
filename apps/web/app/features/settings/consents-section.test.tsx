import type { ConsentLogItem } from "@careeros/api-client";
import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { ConsentsSection } from "./consents-section";

function open(items: ConsentLogItem[]) {
  server.use(http.get("/api/v1/me/consents", () => HttpResponse.json({ items })));
  renderScreens({ "/settings": ConsentsSection }, "/settings");
  return screen.findByRole("region", { name: "Your consents" });
}

const TERMS: ConsentLogItem = {
  id: "0193b0a0-0000-7000-8000-0000000000c1",
  kind: "terms",
  label: "You accepted the terms of use",
  grantee: "careeros",
  version: "draft-2026-12",
  given_at: "2026-12-01T15:00:00Z",
  withdraw_path: null,
};
const SHARE: ConsentLogItem = {
  id: "0193b0a0-0000-7000-8000-0000000000c2",
  kind: "vendor_submission",
  label: "You shared your submit card",
  grantee: "Apex Staffing",
  version: null,
  given_at: "2026-12-03T15:00:00Z",
  withdraw_path: "/money?tab=card",
};

describe("Your consents", () => {
  it("lists each consent with who, version and date, and a withdraw link only where there is one", async () => {
    const section = await open([
      SHARE,
      TERMS,
      {
        ...TERMS,
        id: "0193b0a0-0000-7000-8000-0000000000c3",
        kind: "read_job_mail",
        label: "read_job_mail",
      },
    ]);
    const rows = await within(section).findAllByRole("listitem");
    expect(rows).toHaveLength(3);
    expect(rows[0]!.textContent).toContain("You shared your submit card");
    expect(rows[0]!.textContent).toContain("Apex Staffing");
    expect(rows[1]!.textContent).toContain("You accepted the terms of use");
    expect(rows[1]!.textContent).toContain("CareerOS");
    expect(rows[1]!.textContent).toContain("draft-2026-12");
    expect(rows[2]!.textContent).toContain("read_job_mail");
    const links = within(section).getAllByRole("link", { name: /How to withdraw/ });
    expect(links).toHaveLength(1);
    expect(links[0]!.getAttribute("href")).toBe("/money?tab=card");
  });

  it("says so when there is nothing yet", async () => {
    const section = await open([]);
    expect(await within(section).findByText("No consents recorded yet.")).toBeTruthy();
    expect(within(section).queryByRole("list")).toBeNull();
  });
});
