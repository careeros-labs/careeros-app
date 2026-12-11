import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { EeoPolicySection } from "./eeo-policy-section";

const PROFILE = "0193b0a0-0000-7000-8000-0000000000e1";

function Screen() {
  return <EeoPolicySection profileId={PROFILE} />;
}

describe("EEO answers (CO-ANS-05)", () => {
  it("co_ans_05_decline_is_chosen_by_default_and_a_choice_is_saved", async () => {
    const sent: unknown[] = [];
    let policy = "always_decline";
    server.use(
      http.get(`/api/v1/profiles/${PROFILE}/eeo-policy`, () =>
        HttpResponse.json({ share_policy: policy }),
      ),
      http.put(`/api/v1/profiles/${PROFILE}/eeo-policy`, async ({ request }) => {
        const body = (await request.json()) as { share_policy: string };
        sent.push(body);
        policy = body.share_policy;
        return HttpResponse.json(body);
      }),
    );
    renderScreens({ "/me": Screen }, "/me");

    const decline = await screen.findByRole("radio", { name: /Always decline/ });
    expect((decline as HTMLInputElement).checked).toBe(true);
    expect(screen.getByText(/never used to match, rank or write with AI/)).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: /Use my answers/ }));
    await waitFor(() => expect(sent).toEqual([{ share_policy: "use_my_answers" }]));
    await waitFor(() =>
      expect(
        (screen.getByRole("radio", { name: /Use my answers/ }) as HTMLInputElement).checked,
      ).toBe(true),
    );
  });
});
