import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { FillSharingSection } from "./fill-sharing-section";

const DISCLOSURE =
  "Help others fill forms: share which saved-answer KEY fits a form question (never your answers; counted only when 10+ people agree)";

describe("Help others fill forms (CO-APP-14)", () => {
  it("co_app_14_shows_the_disclosure_word_for_word_and_turns_sharing_off", async () => {
    const sent: unknown[] = [];
    let share = true;
    server.use(
      http.get("/api/v1/fill/question-map/sharing", () =>
        HttpResponse.json({ share, disclosure: DISCLOSURE }),
      ),
      http.put("/api/v1/fill/question-map/sharing", async ({ request }) => {
        const body = (await request.json()) as { share: boolean };
        sent.push(body);
        share = body.share;
        return HttpResponse.json({ share, disclosure: DISCLOSURE });
      }),
    );
    renderScreens({ "/settings": FillSharingSection }, "/settings");

    const box = await screen.findByRole("checkbox", { name: "Help others fill forms" });
    expect((box as HTMLInputElement).checked).toBe(true);
    expect(screen.getByText(DISCLOSURE)).toBeTruthy();
    fireEvent.click(box);
    await waitFor(() => expect(sent).toEqual([{ share: false }]));
  });
});
