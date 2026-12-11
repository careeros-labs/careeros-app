import type { AnswerIn, AnswerOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { CONTACT, PREFERENCES, PROFILE } from "../../mocks/profile";
import { renderScreens, server } from "../../mocks/test-server";
import { skillKey } from "./answers";
import { ProfilePage } from "./profile-page";

const CONSENT = "I typed this answer myself. Store it so the extension can fill this question.";
const FIX = "Some answers need a fix. See the notes below each one.";

function saved(key: string, kind: AnswerOut["kind"], legal: boolean, answer: AnswerOut["answer"]) {
  return {
    key,
    kind,
    legal,
    answer,
    question_text_example: null,
    source: "user",
    version: 1,
    updated_at: "2026-12-09T09:00:00Z",
  } satisfies AnswerOut;
}

/** Ravi's profile with these saved answers; returns what each save and delete sent. */
function bank(items: AnswerOut[], reply: { status: number; body?: object } = { status: 200 }) {
  const answers = new Map(items.map((item) => [item.key, item]));
  const puts: { key: string; body: AnswerIn }[] = [];
  const deletes: string[] = [];
  const base = `/api/v1/profiles/${PROFILE.id}`;
  server.use(
    http.get("/api/v1/resumes", () => HttpResponse.json([])),
    http.get("/api/v1/profiles", () => HttpResponse.json([PROFILE])),
    http.get(`${base}/preferences`, () => HttpResponse.json(PREFERENCES)),
    http.get(`${base}/contact`, () => HttpResponse.json(CONTACT)),
    http.get(`${base}/answers`, () => HttpResponse.json({ items: [...answers.values()] })),
    http.put(`${base}/answers/:key`, async ({ params, request }) => {
      const key = String(params.key);
      const body = (await request.json()) as AnswerIn;
      puts.push({ key, body });
      if (reply.status !== 200) return HttpResponse.json(reply.body, { status: reply.status });
      const kind =
        typeof body.answer === "boolean"
          ? "yes_no"
          : typeof body.answer === "number"
            ? "number"
            : "text";
      const out = saved(key, kind, body.consent === true, body.answer);
      answers.set(key, out);
      return HttpResponse.json(out);
    }),
    http.delete(`${base}/answers/:key`, ({ params }) => {
      deletes.push(String(params.key));
      answers.delete(String(params.key));
      return new HttpResponse(null, { status: 204 });
    }),
  );
  renderScreens({ "/me": ProfilePage }, "/me");
  return { puts, deletes };
}

/** Waits until a saved-answer row reads like `text` (question, Legal mark and answer). */
async function hasRow(section: ReturnType<typeof within>, text: RegExp) {
  await waitFor(() =>
    expect(
      section
        .getAllByRole("listitem")
        .some((item: HTMLElement) => text.test(item.textContent ?? "")),
    ).toBe(true),
  );
}

async function answersSection() {
  return within(await screen.findByRole("region", { name: "Answers to form questions" }));
}

describe("Answer bank", () => {
  it("h7_lists saved answers by question with legal ones marked and the never-guessed note", async () => {
    bank([
      saved("authorized_to_work", "yes_no", true, true),
      saved("notice_period", "text", false, "Two weeks"),
      saved("years_with_python", "number", false, 6),
    ]);
    const section = await answersSection();

    const rows = await section.findAllByRole("listitem");
    expect(rows.map((row) => row.textContent)).toEqual([
      expect.stringMatching(/Are you authorized to work in the United States\?.*Legal.*Yes/),
      expect.stringMatching(/Notice period.*Two weeks/),
      expect.stringMatching(/Years with python.*6/),
    ]);
    expect(within(rows[1]!).queryByText("Legal")).toBeNull();
    expect(section.getByText(/Legal and work-status answers are never guessed/)).toBeTruthy();
    expect(section.getByText(/never filled automatically/)).toBeTruthy();
  });

  it("co_prof_10_shows a learned answer under the question it was typed for, with a passed-date warning", async () => {
    bank([
      {
        ...saved("q_0123456789abcdef", "text", false, "I can start in March 2020"),
        question_text_example: "When could you begin?",
      },
      {
        ...saved("q_fedcba9876543210", "text", false, "Two weeks"),
        question_text_example: "Notice?",
      },
    ]);
    const section = await answersSection();
    const rows = await section.findAllByRole("listitem");
    expect(rows[0]!.textContent).toMatch(/When could you begin\?.*I can start in March 2020/);
    expect(rows[0]!.textContent).toMatch(/names a date that has passed: March 2020/);
    expect(rows[0]!.textContent).not.toContain("q_0123");
    expect(rows[1]!.textContent).not.toMatch(/passed/);
  });

  it("h7_saves a legal answer only with the consent box ticked", async () => {
    const { puts } = bank([]);
    const section = await answersSection();

    fireEvent.change(await section.findByRole("combobox", { name: "Question" }), {
      target: { value: "us_citizen" },
    });
    fireEvent.click(section.getByRole("radio", { name: "No" }));
    fireEvent.click(section.getByRole("button", { name: "Save answer" }));

    expect(await section.findByText(FIX)).toBeTruthy();
    const box = section.getByRole("checkbox", { name: CONSENT });
    expect(box.getAttribute("aria-invalid")).toBe("true");
    expect(puts).toHaveLength(0);

    fireEvent.click(box);
    fireEvent.click(section.getByRole("button", { name: "Save answer" }));

    await hasRow(section, /Are you a US citizen\?.*Legal.*No/);
    expect(puts).toEqual([{ key: "us_citizen", body: { answer: false, consent: true } }]);
  });

  it("h7_shows the server's consent_required answer next to the box", async () => {
    bank([], {
      status: 422,
      body: { error: { code: "consent_required", message: "", details: { field: "consent" } } },
    });
    const section = await answersSection();
    fireEvent.change(await section.findByRole("combobox", { name: "Question" }), {
      target: { value: "over_18" },
    });
    fireEvent.click(section.getByRole("radio", { name: "Yes" }));
    fireEvent.click(section.getByRole("checkbox", { name: CONSENT }));

    fireEvent.click(section.getByRole("button", { name: "Save answer" }));

    expect(await section.findByText(FIX)).toBeTruthy();
    expect(section.getByText(/Tick this box to store a legal or work-status answer/)).toBeTruthy();
  });

  it("h7_saves years with a skill under the skill's key, as a number", async () => {
    const { puts } = bank([]);
    const section = await answersSection();

    fireEvent.change(await section.findByRole("combobox", { name: "Question" }), {
      target: { value: "years" },
    });
    fireEvent.change(section.getByRole("textbox", { name: "Skill" }), { target: { value: "C++" } });
    fireEvent.change(section.getByRole("textbox", { name: "Years with this skill" }), {
      target: { value: "61" },
    });
    fireEvent.click(section.getByRole("button", { name: "Save answer" }));
    expect(await section.findByText("Use a number from 0 to 60.")).toBeTruthy();

    fireEvent.change(section.getByRole("textbox", { name: "Years with this skill" }), {
      target: { value: "4" },
    });
    fireEvent.click(section.getByRole("button", { name: "Save answer" }));

    await hasRow(section, /Years with c plus plus.*4/);
    expect(puts).toEqual([{ key: "years_with_c_plus_plus", body: { answer: 4, consent: false } }]);
  });

  it("h7_edits a saved answer in place", async () => {
    const { puts } = bank([saved("notice_period", "text", false, "Two weeks")]);
    const section = await answersSection();

    fireEvent.click(await section.findByRole("button", { name: "Edit answer: Notice period" }));
    const field = section.getByRole<HTMLInputElement>("textbox", { name: "Notice period" });
    expect(field.value).toBe("Two weeks");
    fireEvent.change(field, { target: { value: "One month" } });
    fireEvent.click(section.getByRole("button", { name: "Save answer: Notice period" }));

    await hasRow(section, /Notice period.*One month/);
    expect(puts).toEqual([{ key: "notice_period", body: { answer: "One month", consent: false } }]);
  });

  it("h7_deletes an answer after the person confirms", async () => {
    const { deletes } = bank([saved("relocate", "yes_no", false, true)]);
    const asked: string[] = [];
    Object.assign(window, { confirm: (text: string) => asked.push(text) > 0 });
    const section = await answersSection();

    fireEvent.click(
      await section.findByRole("button", { name: "Delete answer: Are you willing to relocate?" }),
    );

    expect(await section.findByText("No saved answers yet.")).toBeTruthy();
    expect(deletes).toEqual(["relocate"]);
    expect(asked[0]).toMatch(/^Delete your answer to "Are you willing to relocate\?"/);
  });

  it("h7_makes skill keys like the API does", () => {
    expect(skillKey("C++")).toBe("c_plus_plus");
    expect(skillKey("C#")).toBe("c_sharp");
    expect(skillKey(" Node.js ")).toBe("node_js");
    expect(skillKey("!!")).toBe("");
  });
});
