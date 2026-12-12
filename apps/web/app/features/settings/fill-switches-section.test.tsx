import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { FillSwitchesSection } from "./fill-switches-section";

describe("Form filling switches (CO-PROF-07)", () => {
  it("co_prof_07_shows_one_choice_per_field_in_the_extension_s_words_and_saves_a_change", async () => {
    const sent: unknown[] = [];
    let switches: Record<string, string> = { phone: "ask" };
    server.use(
      http.get("/api/v1/fill/question-map/switches", () => HttpResponse.json({ switches })),
      http.put("/api/v1/fill/question-map/switches", async ({ request }) => {
        const body = (await request.json()) as { switches: Record<string, string> };
        sent.push(body);
        switches = body.switches;
        return HttpResponse.json(body);
      }),
    );
    renderScreens({ "/settings": FillSwitchesSection }, "/settings");

    const phone = (await screen.findByLabelText("Phone")) as HTMLSelectElement;
    expect(phone.value).toBe("ask");
    expect((screen.getByLabelText("Email") as HTMLSelectElement).value).toBe("fill");
    expect(screen.getAllByRole("combobox")).toHaveLength(17);
    expect(screen.getAllByRole("option", { name: "Always ask me" })).toHaveLength(17);
    expect(screen.queryByLabelText("Password")).toBeNull();
    fireEvent.change(screen.getByLabelText("LinkedIn"), { target: { value: "never" } });
    await waitFor(() => expect(sent).toEqual([{ switches: { phone: "ask", linkedin: "never" } }]));
    await waitFor(() =>
      expect((screen.getByLabelText("LinkedIn") as HTMLSelectElement).value).toBe("never"),
    );
  });
});
