import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { CONNECTED, makeMail } from "../../mocks/mail";
import { renderScreens, server } from "../../mocks/test-server";
import { InboxPage } from "./inbox-page";

const vendor = makeMail({
  category: "recruiter_outreach",
  kind: "vendor_requirement",
  subject: "Java Developer | Remote | C2C",
  application: null,
});

function opened(endClientUnknown: boolean) {
  server.use(
    http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)),
    http.get("/api/v1/mail/messages", () =>
      HttpResponse.json({ items: [vendor], next_cursor: null }),
    ),
    http.get("/api/v1/mail/messages/:id", () =>
      HttpResponse.json({
        ...vendor,
        body: "Role: Java Developer",
        end_client_unknown: endClientUnknown,
      }),
    ),
  );
  renderScreens({ "/inbox": InboxPage }, `/inbox?mail=${vendor.id}`);
}

describe("End client on vendor mail", () => {
  it("says to ask before any RTR when the requirement names no end client", async () => {
    opened(true);
    expect(await screen.findByText("End client not named; ask before any RTR.")).toBeTruthy();
  });

  it("says nothing when the requirement names its end client", async () => {
    opened(false);
    expect(await screen.findByLabelText("Mail text")).toBeTruthy();
    expect(screen.queryByText(/End client not named/)).toBeNull();
  });
});
