import type { ChannelsOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { ChannelShares } from "./channel-shares";

const NOW = { direct_employer: 40, staffing_vendor: 25, vendor_mail: 15, referral: 15, other: 5 };
const SUGGESTED = { ...NOW, direct_employer: 14, staffing_vendor: 51 };

function rate(answers: number, of: number) {
  return {
    numerator: answers,
    denominator: of,
    rate: null,
    wilson_low: null,
    wilson_high: null,
    enough_data: false,
    maturity: "still_open" as const,
    text: `${answers} of ${of}`,
  };
}

const LABELS = {
  direct_employer: "Direct employer",
  staffing_vendor: "Staffing vendor",
  vendor_mail: "Vendor email",
  referral: "Referral",
  other: "Other",
} as const;

function answer(body: Partial<ChannelsOut> = {}) {
  const sent: unknown[] = [];
  server.use(
    http.get("/api/v1/insights/channels", () =>
      HttpResponse.json<ChannelsOut>({
        window_days: 56,
        rows: (Object.keys(LABELS) as (keyof typeof LABELS)[]).map((channel) => ({
          channel,
          label: LABELS[channel],
          applications: channel === "direct_employer" || channel === "staffing_vendor" ? 10 : 0,
          answers: channel === "staffing_vendor" ? 6 : channel === "direct_employer" ? 1 : 0,
          rate: rate(channel === "staffing_vendor" ? 6 : 1, 10),
        })),
        plan: { shares: NOW, approved_at: null },
        suggestion: SUGGESTED,
        why: ["Direct employer: 1 answer from 10 applications"],
        history: [],
        ...body,
      }),
    ),
    http.post("/api/v1/insights/channels/plan", async ({ request }) => {
      sent.push(await request.json());
      return HttpResponse.json(
        { shares: SUGGESTED, approved_at: "2026-12-09T12:00:00Z" },
        { status: 201 },
      );
    }),
  );
  return sent;
}

function open() {
  return renderScreens({ "/": ChannelShares }, "/");
}

describe("Channel shares", () => {
  it("shows the split now, the answers and the suggestion side by side", async () => {
    answer();
    open();
    const table = await screen.findByRole("table", { name: "Your effort by channel" });
    const staffing = within(table).getByRole("row", { name: /Staffing vendor/ });
    expect(staffing.textContent).toContain("25%");
    expect(staffing.textContent).toContain("6 of 10");
    expect(staffing.textContent).toContain("51%");
    expect(screen.getByText("Direct employer: 1 answer from 10 applications")).toBeTruthy();
  });

  it("saves the suggested split only when the person approves it", async () => {
    const sent = answer();
    open();
    const approve = await screen.findByRole("button", { name: "Approve this split" });
    expect(sent).toEqual([]);

    fireEvent.click(approve);

    await waitFor(() => expect(sent).toEqual([{ shares: SUGGESTED }]));
  });

  it("offers nothing to approve without a suggestion, and says why", async () => {
    answer({
      suggestion: null,
      why: ["Too few applications to compare channels (each needs 5 in the last 56 days)."],
    });
    open();
    expect(await screen.findByText(/Too few applications to compare channels/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve this split" })).toBeNull();
  });
});
