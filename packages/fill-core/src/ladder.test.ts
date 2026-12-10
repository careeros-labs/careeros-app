// @vitest-environment happy-dom
// CO-APP-14: the detector ladder (ATS template, then autocomplete, then label rules), one site note
// per ATS, and the shared question map, which holds answer keys and never answers.
import { describe, expect, it } from "vitest";

import { greenhouseLike, leverLike } from "./fixtures/forms";
import { ravi } from "./fixtures/profile";
import {
  SITE_NOTES,
  atsOf,
  detectField,
  planFill,
  questionParts,
  questionKey,
  readForm,
  type FormField,
} from "./index";

const fieldsOf = (html: string) => {
  document.body.innerHTML = html;
  return readForm(document).map((found) => found.field);
};

describe("the ATS template comes first", () => {
  it("co_app_14_a_template_field_wins_over_a_vague_label", () => {
    const field: FormField = { type: "text", label: "Name", name: "job_application[first_name]" };
    expect(detectField(field)).toMatchObject({ key: "fullName" }); // the label rule, no ATS known
    expect(detectField(field, { ats: "greenhouse" })).toEqual({
      kind: "profile",
      key: "firstName",
      confidence: "Sure",
    });
  });

  it("co_app_14_safety_still_comes_before_any_template", () => {
    const field: FormField = {
      type: "text",
      label: "Social Security Number",
      name: "job_application[first_name]",
    };
    expect(detectField(field, { ats: "greenhouse" }).kind).toBe("blocked");
  });

  it("co_app_14_each_site_note_names_fields_its_own_fixture_has", () => {
    for (const [ats, html] of [
      ["greenhouse", greenhouseLike],
      ["lever", leverLike],
    ] as const) {
      const names = fieldsOf(html).map((f) => f.name ?? "");
      for (const rule of SITE_NOTES[ats].fields) {
        expect(
          names.some((n) => rule.name.test(n)),
          `${ats} ${rule.name}`,
        ).toBe(true);
      }
    }
  });

  it("co_app_14_planFill_takes_the_page_ats_and_stays_the_same_without_it", () => {
    const fields = fieldsOf(leverLike);
    const plain = planFill(fields, ravi);
    const lever = planFill(fields, ravi, { ats: "lever" });
    const company = (steps: typeof plain) => steps.find((s) => s.field.name === "org");
    expect(company(lever)).toMatchObject({ key: "currentCompany", confidence: "Sure" });
    expect(plain.length).toBe(lever.length);
  });
});

describe("site notes", () => {
  it("co_app_14_knows_the_ats_from_the_page_address", () => {
    expect(atsOf("https://boards.greenhouse.io/acme/jobs/123")).toBe("greenhouse");
    expect(atsOf("https://job-boards.greenhouse.io/acme/jobs/123")).toBe("greenhouse");
    expect(atsOf("https://jobs.lever.co/acme/abc/apply")).toBe("lever");
    expect(atsOf("https://acme.wd5.myworkdayjobs.com/en-US/careers/job/x")).toBe("workday");
    expect(atsOf("https://greenhouse.io.example.com/apply")).toBeNull();
    expect(atsOf("not a url")).toBeNull();
  });

  it("co_app_14_says_what_is_not_checked_on_a_live_page_yet", () => {
    for (const note of Object.values(SITE_NOTES)) {
      expect(note.confirmation).toBeNull(); // never guessed
      expect(note.checked).toMatch(/fixtures/);
    }
  });
});

describe("the shared question map", () => {
  const question: FormField = { type: "text", label: "What should we call you?", name: "q_17" };

  it("co_app_14_a_confirmed_question_is_found_by_its_key", () => {
    expect(detectField(question, { ats: "lever" }).kind).toBe("unknown");
    const map = new Map([[questionKey("lever", question), "firstName" as const]]);
    expect(detectField(question, { ats: "lever", confirmed: map })).toEqual({
      kind: "profile",
      key: "firstName",
      confidence: "Sure",
    });
  });

  it("co_app_14_other_people_s_mapping_is_only_check_and_yours_wins", () => {
    // F3.1 rule 8: "Sure" only for the person's own data; a crowd guess must be checked.
    const people = new Map([[questionKey("lever", question), "lastName" as const]]);
    expect(detectField(question, { ats: "lever", shared: people })).toEqual({
      kind: "profile",
      key: "lastName",
      confidence: "Check",
    });
    const yours = new Map([[questionKey("lever", question), "firstName" as const]]);
    expect(detectField(question, { ats: "lever", confirmed: yours, shared: people })).toEqual({
      kind: "profile",
      key: "firstName",
      confidence: "Sure",
    });
  });

  it("co_app_14_the_page_s_own_markup_beats_other_people_s_mapping", () => {
    // Ten colluding confirmations must not steer a well-marked field.
    const email: FormField = { ...question, autocomplete: "email" };
    const people = new Map([[questionKey("lever", email), "phone" as const]]);
    expect(detectField(email, { ats: "lever", shared: people })).toEqual({
      kind: "profile",
      key: "email",
      confidence: "Sure",
    });
  });

  it("co_app_14_the_key_is_ats_path_and_a_hash_of_the_words_never_an_answer", () => {
    const key = questionKey("lever", question);
    expect(key).toMatch(/^lever\|q_17\|[0-9a-f]{8}$/);
    expect(key).toBe(questionKey("lever", { ...question, label: "What should we call  YOU?" }));
    expect(key).not.toBe(questionKey("lever", { ...question, label: "Your nickname?" }));
  });

  it("co_app_14_question_parts_are_what_the_key_is_made_of", () => {
    const { fieldPath, questionHash } = questionParts(question);
    expect(fieldPath).toBe("q_17");
    expect(questionKey("lever", question)).toBe(`lever|${fieldPath}|${questionHash}`);
  });

  it("co_app_14_a_map_never_unblocks_a_legal_question", () => {
    const legal: FormField = { type: "text", label: "Do you require visa sponsorship?" };
    const map = new Map([[questionKey("lever", legal), "firstName" as const]]);
    expect(detectField(legal, { ats: "lever", confirmed: map }).kind).toBe("blocked");
  });
});
